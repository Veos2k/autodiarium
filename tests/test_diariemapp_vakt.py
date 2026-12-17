"""Vakt-skriptet deploy/diariemapp/nextcloud-vakt.sh mot påhittade occ och curl (granskningen 2026-12-17 M2, M3)."""
import os
import subprocess
import time

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "deploy", "diariemapp", "nextcloud-vakt.sh")


def _skriv(path, text):
    path.write_text(text)
    path.chmod(0o755)
    return path


def korn(tmp_path, gflist='[{"id": 7, "mount_point": "Diarium"}]', body="", code="200", state=None):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    occ = _skriv(bin_dir / "fake-occ", """#!/bin/bash
echo "$*" >> "$FAKE_OCC_LOG"
case "$1" in
  status) echo '{"installed":true}'; exit 0 ;;
  groupfolders:list) printf '%s' "$FAKE_GFLIST"; exit 0 ;;
  groupfolders:group) exit 0 ;;
  group:list) printf '%s' '{"diarium": ["rita"]}'; exit 0 ;;
  notification:generate) exit 0 ;;
esac
exit 0
""")
    _skriv(bin_dir / "curl", """#!/bin/bash
printf '%s\n%s' "$FAKE_CURL_BODY" "$FAKE_CURL_CODE"
""")
    _skriv(bin_dir / "logger", """#!/bin/bash
echo "$*" >> "$FAKE_LOGGER_LOG"
""")
    st = tmp_path / "state"
    st.mkdir(exist_ok=True)
    for k, v in (state or {}).items():
        (st / k).write_text(str(v))
    occ_log = tmp_path / "occ.log"
    logger_log = tmp_path / "logger.log"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "URL": "https://diarium.test/diariemapp/vakt",
           "MAPP": "Diarium", "GRUPP": "diarium", "STATE": str(st), "OCC": str(occ),
           "FAKE_GFLIST": gflist, "FAKE_CURL_BODY": body, "FAKE_CURL_CODE": code,
           "FAKE_OCC_LOG": str(occ_log), "FAKE_LOGGER_LOG": str(logger_log)}
    r = subprocess.run(["bash", SCRIPT], env=env, capture_output=True, text=True)
    occ_rader = occ_log.read_text().splitlines() if occ_log.exists() else []
    logger_rader = logger_log.read_text().splitlines() if logger_log.exists() else []
    return r, st, occ_rader, logger_rader


def test_vakten_hittar_mappen_i_bada_json_formerna(tmp_path):
    for i, gflist in enumerate(('[{"id": 7, "mount_point": "Diarium"}]',
                                '{"7": {"mountPoint": "Diarium"}}',
                                '{"folders": [{"id": 7, "mountPoint": "Diarium"}]}')):
        d = tmp_path / str(i)
        d.mkdir()
        r, st, occ, _ = korn(d, gflist=gflist, body='{"status": "ok", "minuter": 240}', state={"lage": "lasa"})
        assert r.returncode == 0, r.stderr
        assert any("groupfolders:group 7 diarium read" in rad for rad in occ), occ
        assert (st / "senast").exists() and (st / "minuter").read_text().strip() == "240"


def test_vakten_avslutar_med_fel_nar_mappen_saknas_eller_json_ar_trasig(tmp_path):
    for i, gflist in enumerate(('[{"id": 7, "mount_point": "Annat"}]', "inte json")):
        d = tmp_path / str(i)
        d.mkdir()
        r, _, occ, logg = korn(d, gflist=gflist, body='{"status": "ok", "minuter": 240}')
        assert r.returncode != 0
        assert any("kan inte hitta mappen Diarium" in rad for rad in logg), logg
        assert not [rad for rad in occ if rad.startswith("groupfolders:group")]


def test_vakten_oppnar_skrivratt_efter_utettiden_fran_senast(tmp_path):
    nu = int(time.time())
    d = tmp_path / "gammal"
    d.mkdir()
    r, st, occ, logg = korn(d, body="", code="503", state={"minuter": 60, "senast": nu - 3700, "lage": "lasa"})
    assert r.returncode == 0, r.stderr
    assert any("groupfolders:group 7 diarium read write delete" in rad for rad in occ), occ
    assert (st / "lage").read_text().strip() == "skriva"
    assert any("skriva" in rad for rad in logg)
    d2 = tmp_path / "nyligen"
    d2.mkdir()
    r, st2, occ2, _ = korn(d2, body="", code="503", state={"minuter": 60, "senast": nu - 60, "lage": "lasa"})
    assert r.returncode == 0 and not [rad for rad in occ2 if rad.startswith("groupfolders:group")]
    assert (st2 / "lage").read_text().strip() == "lasa"
    # Utan sparad tid (förlorad state) gäller gränsen direkt
    d3 = tmp_path / "utan"
    d3.mkdir()
    r, st3, occ3, _ = korn(d3, body="", code="503", state={"minuter": 60, "lage": "lasa"})
    assert any("groupfolders:group 7 diarium read write delete" in rad for rad in occ3)


def test_vakten_later_inte_status_fel_nolla_utettiden(tmp_path):
    nu = int(time.time())
    d = tmp_path / "fel"
    d.mkdir()
    r, st, occ, _ = korn(d, body='{"status": "fel", "minuter": 60}', code="200",
                         state={"minuter": 60, "senast": nu - 100, "lage": "lasa"})
    assert r.returncode == 0
    assert int((st / "senast").read_text()) == nu - 100  # fel rör inte senast
    assert not [rad for rad in occ if rad.startswith("groupfolders:group")]
    # Sedan Autodiarium slutar svara räknas tiden från det senaste giltiga svaret
    r, st, occ, _ = korn(d, body="", code="503", state={"minuter": 60, "senast": nu - 3700, "lage": "lasa"})
    r, st, occ, _ = korn(d, body='{"status": "fel", "minuter": 60}', code="200",
                         state={"minuter": 60, "senast": nu - 3700, "lage": "lasa"})
    assert int((st / "senast").read_text()) == nu - 3700
    r, st, occ, _ = korn(d, body="", code="503", state={"minuter": 60, "senast": nu - 3700, "lage": "lasa"})
    assert any("groupfolders:group 7 diarium read write delete" in rad for rad in occ)

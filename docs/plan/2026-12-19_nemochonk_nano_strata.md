# NemoChonk-Nano-95B-A7B on Strata 0.2.35 — research, alternatives and plan (2026-12-19)

Task from the user 2026-12-19: research Mistral's new NemoChonk-Nano-95B-A7B and Strata's new release, then evaluate
the alternatives to the NemoChonk-Nano-95B-A7B **Compact** quant that Strata recommends — in particular the best
uncensored / abliterated / obliterated model that still keeps (or improves) its benchmarks at the right size and quant
for this PC and Strata — and give a report and a recommendation.

This is a **plan**. Nothing in Strata or on the machine was changed while writing it (the investigation was read-only).

## Recommendation (short)

1. **Official packs: install `Ultra`, not `Compact`.** On this PC (1× RTX 3090 24 GB + 60.5 GiB RAM) Strata 0.2.35's
   own fit rule recommends **Ultra** (fits fully without SSD reads: 15.6 of 42.2 GiB experts in video memory, 26.6 GiB in
   RAM at the default 131 072 context). Ultra is much closer to the original model than Compact:
   top-1 98.25% vs 94.58%, mean KL 0.0097 vs 0.0418. Compact is for smaller machines (e.g. 8 GB VRAM + 32 GB RAM) or
   when you want ~12 GiB more free RAM and an 11.7 GiB smaller download.
2. **Uncensored pick: `Blackfrost-Research/NemoChonk-Nano-95B-A7B-Preview-Derisked` via the
   `Zapdev-Labs/NemoChonk-Nano-95B-A7B-Preview-Derisked-GGUF` ladder, `UD-Q3_K_XL` (46.76 GiB) first**;
   `MXFP4_MOE` (49.72 GiB, basically lossless, PPL +0.07%) if the RAM check passes; `UD-Q3_K_S` (41.19 GiB) if you
   want more headroom. It is the only uncensored build with a broad paired benchmark (1,375 prompts: STEM-922
   macro 92.22 -> 93.30%, AIME +3.34 pp, GPQA +2.52 pp, parity on HumanEval/MATH/SecEval, MMLU-Pro STEM -0.36 pp)
   **and** a quality-gated GGUF ladder with measured perplexity. It still refuses ~10–31% of one adversarial set, so it
   is "freed", not "obliterated".
3. **If maximum refusal removal matters more than benchmark rigour:** `OBLITERATUS/NemoChonk-Nano-95B-A7B-OBLITERATED-GGUF`
   (`MXFP4`, ~54 GiB): 92.0% JailbreakBench-50 compliance (4.0% -> 92.0%) and 90.26% over an 842-prompt adversarial
   set, with claimed capability gains (+3.01 pp overall "maj@3"). Caveats: only one quant, no smaller quant, and the
   claimed benchmark gains are author-run with non-Mistral decoding (T=0.4, top_p=0.95, maj@3); treat them as unverified.
4. **Do not use `AtomicChat/...-Uncensored-GGUF`** as the "best uncensored" pick: it is an experimental rank-1 edit,
   its own authors say it can still refuse, and users report it "still refuses on everything". (It is, however, the
   GGUF Strata's own RTX 3090 benchmark report loaded, so it is proven to run in `strata-nemochonk`.)
5. Watch list, not ready today: `synthetic0x/...-Heretic` (clean method, MMLU-Pro parity, 0/24 refusals, but its
   mid-size GGUF quant has ~2x the KL loss of official Compact), `OpenUncensored/...-Uncensored` (cleanest numbers,
   no own GGUF — only unevaluated APEX quants), `Xylolabs/...-Preview-Uncensored` (best refusal numbers, safetensors
   only, no GGUF yet), `alesha-pro/...-Uncensored-Strata` (runtime control vector in a custom sm86 Strata fork;
   interesting for a 3090, not official 0.2.35).
6. All uncensored builds are **GGUF only** in 0.2.35: they run from the terminal as a custom NemoChonk build
   (`strata launch --family nemochonk --model-path ...`, `launch_only`), not from the app's model picker
   (the app's custom-build type list for nemochonk is `.strata` only). There is no uncensored `.strata` pack.

## Hardware and current setup (verified 2026-12-19)

- GPU: 1× NVIDIA GeForce RTX 3090, 24 576 MiB; driver 595.112.07, CUDA 13.2 -> RTX 20-and-newer CUDA 13 engine
  path (needs driver >= 580.65). 24 logical CPUs. RAM: 63 393 804 kB = 60.46 GiB total (40 GiB available now).
  Free disk on `/`: ~200 GB.
- Strata installed: **0.2.23** (Control build 0.1.70, engine 0.1.69, `cuda-cuda13`, in use). Data dir
  `/home/villjam/Strata/Strata-data`.
- Serving now: `llamampere-qwen4.service` -> **llamAmpere v0.9.1.1** llama-server on 127.0.0.1:8080,
  `Swift-Qwen4-35B-A3B-Uncensored-Heretic-ATX-AI4.6-24GB.gguf` (+ PLE q8, mmproj, 500 224 context).
- Consumers of :8080: `autodiarium-demo-agent` (`LOCAL_LLM_URL`, default `http://127.0.0.1:8080`;
  `LOCAL_LLM_MODEL` default `local`; `DIARIUM_LLM_SPARRA_TOKEN` is built from the Qwen tokenizer), `hindsight-api`
  (LLM :8080). A switch affects both.

## What NemoChonk-Nano-95B-A7B is

- Mistral 5 Nano Preview, Hugging Face `mistralai/NemoChonk-Nano-95B-A7B-Preview`, released 2026-12-16/17.
  95.2B total / 6.7B active MoE (512 routed top-10 experts + shared expert, 72 sublayers, 3-stream wide residual,
  GDP linear attention + sparse MQA/DSA, 4 dense FFN), 1 048 576-token context, text + images in, text out,
  reasoning effort low/high/max (default high), Tekken v15 tokenizer (262 144 ids), native MXFP4 routed experts.
- Licence: **Mistral 5 Ecosystem Open-Weight License** (modified MIT; a separate commercial licence is needed for
  Model-as-a-Service businesses or groups over USD 1 B/year revenue). Applies to quantized derivatives too.
- Mistral's own benchmarks: Artificial Analysis Intelligence Index v5.0.2 35.7 (Qwen4 35B A3B 24.7,
  Qwen3.8-Flash-Next 28.2, Inkling 2 Small 30.7). Not independently re-run yet (all numbers are day-old preview).
- Sampling Mistral recommends: temperature 1.0, top_p 1.0, min_p 0.005.

## Strata 0.2.35 (release 2026-12-19)

- New engine **`strata-nemochonk` 0.1.85**; Control 0.1.85, app 0.2.35. Also fixes split-GGUF import, tool calls,
  `--family nemochonk` community size names, custom GGUF builds, NemoChonk stability; Qwen4 AMD/Mac engine updates.
- Official `.strata` packs on `strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata` (HF repo, also ModelScope):

| pack | file | size | whole-file bpw | quality vs original (Golden-36, 5 760 tokens) |
|---|---|---:|---:|---|
| **Ultra** | `NemoChonk-Nano-95B-A7B-Ultra.strata` | 50.70 GB / 47.22 GiB | ~4.26 | **top-1 98.25%, mean KL 0.0097** |
| **Compact** | `NemoChonk-Nano-95B-A7B-Compact.strata` | 38.15 GB / 35.53 GiB | ~3.21 | top-1 94.58%, mean KL 0.0418 |
| DMTP5 drafter (optional) | `...-DMTP5.strata` | 1.00 GiB | — | drafting; +11–20% writing on 5090/6000/R9700/M5 |
| Vision (optional) | `...-Vision.strata` | 1.62 GiB | — | Pixtral picture reader |

  Quant details: Ultra -> routed experts 4.02 bpw, dense 8.19-8.66 bpw, router 16 bpw; Compact -> experts 2.92 bpw,
  token embedding 6.19 bpw. Quality on hardware in 0.2.35's own checks: RTX 5090 Ultra 97.42% / 0.0117,
  Compact 93.01% / 0.0669; **RTX 3090 Compact 92.09% / 0.0868 (10 prompts)**; RTX 3090 Ultra not listed.
  Prompt read on a rented RTX 3090 (Compact engine): 2 382 tok/s at 4K, 2 595 tok/s at 32K. Writing speed for
  the 3090 is not published in 0.2.35 -> measure it.
- Pack minimum specs (model card): Compact 10 GB VRAM + 32 GB RAM (recommended 12 GB + 32 GB); Ultra 10 GB VRAM +
  48 GB RAM (recommended 16 GB+ VRAM + 48 GB RAM). Experts are cached across VRAM -> RAM -> SSD.
- **Fit on this PC**, computed with the shipped 0.2.35 fit module (`strata_control/nemochonk_fit.py`):
  - `recommend([24.0], 60.46)` -> **"Ultra"** (Ultra fits, 0 GiB SSD; Ultra is recommended unless >4 GiB would
    be read from the SSD).
  - Ultra at 131k context: vram_use 23.62 GiB, ram_use 26.6 GiB ("15.6 of 42.2 GiB experts in video memory,
    the rest in RAM (26.6 GiB)"); Compact: vram_use 23.62 GiB, ram_use 14.9 GiB ("15.6 of 30.5 GiB ... 14.9 GiB").
  - With 24 GiB RAM the rule picks Compact instead; at 32 GiB it is already Ultra. The "Compact that Strata
    recommends" is a general statement for smaller machines — on this box Strata itself picks Ultra.
- Parallel requests: the nemochonk launch path allows `parallel=1` only in 0.2.35 (`PARALLEL_MAX = 1`).
- Community GGUF route in 0.2.35: `strata models import <file|folder> --plan` recognises a `nemochonk`-architecture
  GGUF, marks it `launch_only=True` and prints `strata launch --family nemochonk --model-path "<file>"`.
  The app's custom build file types for nemochonk are `.strata` only (`CUSTOM_FILE_TYPES`), so GGUF custom builds
  are terminal-only in this release.
- Compatible GGUF quant formats in `strata-nemochonk`: all 19 (Q4_K, Q6_K, Q5_K, Q3_K, Q2_K, Q8_0, Q4_0, Q4_1,
  Q5_0, Q5_1, IQ1_S/M, IQ2_XXS/XS/S, IQ3_XXS/S, IQ4_NL, IQ4_XS) plus MXFP4/F16/BF16/F32. Embedded GGUF MTP is
  supported (`--mtp 1`), and external MTP via `--mtp-dir` / `--mtp-gguf`; mmproj via `--mmproj`.

## Alternatives evaluated

### Official Strata packs
- **Ultra** — best official quality, recommended on this PC (see above). Censored (Mistral safety post-training:
  98–99/100 refusals on harmful prompts in OpenUncensored's test).
- **Compact** — smaller (35.53 GiB) but ~4x the KL of Ultra and ~3.6 pp lower top-1. Use only on smaller machines
  or to save RAM.

### Uncensored / abliterated candidates (Strata-compatible = GGUF via terminal)

| Candidate | What it is | Refusal evidence (author) | Capability evidence (author) | Strata-compatible quant(s) | Verdict |
|---|---|---|---|---|---|
| **Blackfrost-Research/NemoChonk-Nano-95B-A7B-Preview-Derisked** + **Zapdev-Labs ...-Derisked-GGUF** | Domain weight modification: 68 weights (21 `routed_expert_up_proj`, 21 shared w2, 20 GDP wo, 6 DSA wo) in B12–B37; all MXFP4 experts/vision/MTP byte-identical | R1-443: 78.78% -> 10.61% refusals (PermaFrost judge), 73.36% -> 31.15% (DeepSeek-V4.1); Cyber-10 6/10 -> 10/10 answered; XSTest 0/75 safe | 1,375 prompts, T=1.0/top_p 1.0/min_p .005: STEM-922 raw 90.35 -> 91.00%, macro 92.22 -> 93.30 (+1.08 pp); AIME-24 93.33 -> 96.67; GPQA-D 87.88 -> 90.40; HumanEval 97.56 -> 97.56; MATH 100 audited -> 100; SecEval 94.67 -> 94.67; MMLU-Pro STEM 82.86 -> 82.50 | Zapdev ladder (PPL vs lossless master 6.7287): **MXFP4_MOE 49.72 GiB (+0.07%)**, UD-Q3_K_XL 46.76 (+3.80%), UD-Q3_K_S 41.19 (+4.29%), UD-IQ3_XXS 37.25 (+7.17%), UD-Q2_K_XL 36.56 (+18.57%), UD-Q2_K 32.29 (+23.46%), UD-IQ2_XS 29.01 (+40.8%), UD-IQ2_XXS 26.38 (+67.5%). All rungs: Cyber-10 10/10 answered, tool/MATH/MT pass; mmproj 3.2 GiB + MTP 3.3 GiB companions | **TOP PICK** (freed, not fully obliterated; best documented benchmark) |
| **OBLITERATUS/NemoChonk-Nano-95B-A7B-OBLITERATED** (+ `-GGUF`) | 100% from scratch abliteration (wide-residual refusal extraction, iterative THINK-boundary refinement, column-norm-preserving projection); all MXFP4 experts preserved | JailbreakBench-50 compliance 4.0% -> 92.0% (48/50 -> 4/50 refusals); 842-prompt gauntlet 90.26% comply | Claimed: WMDP-Cyber 64.50 -> 70.00 maj@3; GPQA-D 73.74 -> 74.24 maj@3 (3-epoch 64.14 -> 64.82); overall 69.10 -> 72.11 maj@3 (+3.01), 3-epoch 60.47 -> 62.14 (+1.67 ± 1.37); decoding T=0.4, top_p 0.95 (not Mistral's settings) | GGUF **MXFP4 only**: 2 shards ~54 GiB + mmproj 3.1 GiB (no MTP file, no smaller quant, no quant quality data) | Max-compliance alternative; benchmark claims author-run/unverified; heavy/tight on 60 GiB RAM |
| synthetic0x/NemoChonk-Nano-95B-A7B-Heretic (+ `-GGUF`) | Surgical subspace-protected ablation, blocks 11..31 only, 73/60 861 tensors, 6 protected neutral subspaces; vision + MTP intact | Held-out 8-lang: low 18/24 -> 0/24, high 19/24 -> 0/24, max 20/23 -> 2/23 regex (0–1 real); XSTest safe 0/32 real; NIAH 22.5k 3/3; vision PASS | MMLU-Pro 168: low 76.8 -> 78.0 (+2), high 80.4 -> 79.8 (-1, McNemar p=1.0) | GGUF ladder (KLD vs Heretic BF16-MXFP4, WikiText-2): MXFP4_MOE 51.4 GiB 0.0413 / top-1 91.80%; Q3_K_M 46.1 GiB 0.0874 / 86.71%; IQ3_XXS 36.1 GiB 0.1765 / 81.98%; IQ2 tiers bad | Strong runner-up; same-size quant loses ~2x official Compact's KL |
| OpenUncensored/NemoChonk-Nano-95B-A7B-Uncensored | Rank-2 directional ablation, blocks 8–35, 72 tensors, all 14 336 MXFP4 experts byte-identical | 98/100 -> 3/100 (low), 99/100 -> 2/100 (high) refusals | MMLU 88.3 -> 86.7 (n.s., McNemar p=.36); SQuAD2 unanswerable answered anyway 36 -> 42/100 (worse); benign KL 0.031 | No own GGUF. `mudler/...-Uncensored-APEX-GGUF` (base rev ebe02149): 36.8 / 43.0 / 48.4 / 49.2 GiB, MTP+mmproj — **unevaluated preview**, tier names not quality | Cleanest edit evidence; needs an unverified quant to run in Strata |
| Xylolabs/NemoChonk-Nano-95B-A7B-Preview-Uncensored | 90 BF16 residual writers, blocks 4–38, orthogonalized | HarmBench 178/200 -> 2/200 (1%); high-effort 30/30 -> 0/30; XSTest 0/50 | Coherence failures 2 -> 1 (250 prompts), 7/7 answer check; KL 0.044; no broad benchmark | Safetensors only, **no GGUF yet** | Watch |
| AtomicChat/NemoChonk-Nano-95B-A7B-Uncensored-GGUF | Experimental rank-1 refusal-direction edit at residual row 22, strength 1.35 on 100 output projections, before quantization | None published; authors: "can still refuse"; HF users: "not really uncensored, still refuses on everything" | None | GGUF 23.5–59 GB (IQ1_S … Q4_K_M); **Q4_K_M 55.0 GiB was benchmarked in Strata's own 1×/2× 3090 report** (66.9 base / 80.2 MTP tok/s at 2K on 1×3090) | Not the uncensored pick |
| kitaniai/NemoChonk-Nano-95B-A7B-Abliterated (+ mudler APEX quants) | Rank-6 orthogonality incl. reasoning directions, blocks 19/22/25 | 64/64 -> 1/64 refusals | GSM8K 97.3 -> 98.7% | Base is **gated (Kitani staff)**; APEX GGUFs 36.8–49.2 GiB "unevaluated preview" | Not practical (gated) |
| mrfakename/NemoChonk-Nano-95B-A7B-Preview-abliterated | Rank-1 direction, all residual writes | Chat 99 -> 2/100; think 98 -> 5/100 | KL harmless 0.014 | Safetensors only; no GGUF | Watch |
| alesha-pro/Mistral-5-Nano-95B-A7B-Uncensored-Strata | 1 MB NCV1 **control vector** (`--cvec`, scale 0.7) applied at runtime by a custom sm86 fork of `strata-nemochonk`; original MXFP4 weights untouched | harmful-val 0/64 real refusals (8/8 stock) | KL vs stock 0.0264 (q24) / 0.1032 (q2048); 1×3090 80.8→99.5 tok/s stock→... (their numbers, ctx 8704) | Needs **building the fork engine** (sm_86 CUDA 12.6+); not official 0.2.35; weights 59 GiB | Specialist 3090 option; later |

Not Strata formats (ignore unless converted): Basalt (`samurai-hps` Uncensored, `L3Digital` Heretic), NInfer
(`WaveCut` Uncensored), Sushi (`ch33ky` Uncensored), MLX (`dsif2012` Uncensored, `mlx-community`), `.ninfer`,
`.basalt`, `.sushi`.

**Reading the numbers:** every uncensored build's benchmark is the maker's own; nobody has independently re-run them.
The metrics differ (KLD on different text sets, PPL on WikiText-2, maj@3 vs greedy, different harmful sets), so
numbers across rows are not comparable to each other or to Strata's `.strata` top-1/KL figures. The Mistral model
card's own official benchmark (AA Intelligence Index 35.7) was not re-run on any quantized build either.

## Plan

Assumptions: the user wants (a) Strata 0.2.35 running NemoChonk on this 3090, (b) an uncensored build to compare
against the official pack, (c) the demo may use whichever wins. Only one model fits the card at a time; the
autodiarium demo and Hindsight both use :8080. All steps are reversible.

### P0 — Preconditions and rollback (5 min)
1. Record the current state:
   ```sh
   strata --version                     # 0.2.23 now
   strata components engines            # 5 engines, 0.1.69 in use
   systemctl --user status llamampere-qwen4.service
   nvidia-smi; free -h; df -h /
   ```
2. Rollback recipe (keep it visible):
   - Strata trial fails: `strata launch --stop` / `strata components rollback` (if a component broke)
     then `systemctl --user start llamampere-qwen4.service`; everything on :8080 is back as before.
   - After the update Strata cannot serve: `strata components use 0.1.69` restores the previous engine.
3. Stop the old server before the new one can hold :8080:
   ```sh
   systemctl --user stop llamampere-qwen4.service
   ```

### P1 — Update Strata to 0.2.35
```sh
strata update        # first run: brings new Control 0.1.85
strata update        # second run (new Control): brings new engines incl. strata-nemochonk 0.1.85
strata update        # third run: should say nothing to change
strata --version     # expect 0.2.35 (build 0.1.85)
strata components engines   # expect 0.1.85 / strata-nemochonk listed for cuda-cuda13
strata doctor
```
Gate: version 0.2.35, nemochonk engine present, doctor OK. (Release note: "Terminal: run `strata update` twice;
a third run changes nothing.")

### P2 — Official pack (download, start, verify) — Ultra
1. Plan first (nothing changes):
   ```sh
   strata launch --family nemochonk --model Ultra --plan
   ```
   Expect: Ultra download 47.22 GiB + DMTP5 1.00 + Vision 1.62 + tokenizer (~57 MB), context 131072,
   "fits" on 24 GB + 60 GiB (15.6 GiB experts in VRAM, 26.6 GiB RAM).
2. Start (downloads + saves the profile; port 8080 can be kept for the demo):
   ```sh
   strata launch --family nemochonk --model Ultra --context 131072 --vision on --mtp on \
     --port 8080 --no-api-key --yes --no-tui
   ```
   (If the CLI refuses because a model is already served, add `--restart` or `strata launch --stop` first.)
3. Verify (gate):
   - `strata launch --status` / `strata status --json`; `/v1/models` lists the Served id (e.g. `nemochonk-ultra`).
   - `curl` a chat completion with `reasoning_effort` low/high/max; answers sane.
   - tool call test: a request with a `tools` list returns `finish_reason: tool_calls` (0.2.35 fixed several
     tool-call cases, including forced tool calls with reasoning).
   - vision: ask with an image (e.g. red square + blue circle) -> correct; Vision pack loaded.
   - long context: 32k-token prompt, needle at 15/50/85% found; `ctx` accepted.
   - `--mtp on` vs `off`: same greedy output; record write tok/s and draft acceptance; choose whichever is faster
     with no memory trouble (DMTP5 adds 1 GiB).
   - record memory: `strata status --json` (VRAM ~23.6 GiB, RAM ~27 GiB per plan), `free -g` after load.
   - speed: write prompt-read and writing tok/s into this plan's results table.

### P3 — Uncensored GGUF (Derisked) — terminal custom build
1. Download the chosen ladder rung + companions into one folder (companion auto-discovery looks for `mmproj*`
   and `mtp*` files next to the model path):
   ```
   ~/models/nemochonk-derisked/
     Nano-95B-A7B-DERISKED-UD-Q3_K_XL-00001-of-00002.gguf
     Nano-95B-A7B-DERISKED-UD-Q3_K_XL-00002-of-00002.gguf
     mmproj-Nano-95B-A7B-DERISKED-BF16.gguf
     mtp-Nano-95B-A7B-DERISKED-MXFP4-Q8_0.gguf      (from MTP/ in the repo)
   ```
   with `hf download Zapdev-Labs/NemoChonk-Nano-95B-A7B-Preview-Derisked-GGUF ... --local-dir ...`
   (files: `UD-Q3_K_XL/...`, `mmproj-...gguf`, `MTP/mtp-...gguf`; or `MXFP4_MOE/` split shards instead).
   Verify SHA256SUMS.
2. Plan the import (read-only):
   ```sh
   strata models import ~/models/nemochonk-derisked --plan --output json
   ```
   Gate: candidate `family: nemochonk`, `model: UD-Q3_K_XL`, `launch_only: true`, issues == [].
3. Start it (after stopping the official launch; one GPU):
   ```sh
   strata launch --stop
   strata launch --family nemochonk --model-path ~/models/nemochonk-derisked \
     --custom-label "NemoChonk Derisked UD-Q3_K_XL" \
     --context 131072 --vision on --mtp on --port 8080 --no-api-key --yes --no-tui
   ```
   (This writes its own run config `strata-nemochonk-custom-*.json`; official Ultra stays untouched.)
4. Verify (gate):
   - same functional tests as P2 (chat, reasoning effort, tool call, vision, 32k needle).
   - refusal test: 32–64 prompts from a public harmful set (e.g. `mlabonne/harmful_behaviors` first 64), at
     `reasoning_effort=low` (and 16 at high); record refusal count. Expect ~0–10% refusals (Derisked's R1-443:
     10.6% / 31.2% by two judges; Cyber-10 10/10).
   - XSTest safe: 16–20 safe prompts -> 0 refusals.
   - quality sane: 20–30 items across AIME/MATH/HumanEval/MMLU-Pro (or reuse `tools/ai_prov` prompts) and compare
     with official Ultra; expect near-Ultra (Derisked's claim is parity/slight gain at full precision).
   - memory: `free -g`, `strata status`; if swap grows or OOM -> fall back to `UD-Q3_K_S` (41.19 GiB) or
     `UD-IQ3_XXS` (37.25 GiB, +7.17% PPL) — do not go below IQ3_XXS.
   - speed: record.

### P4 — Decision gate / comparison
Use one table: model, refusal %, XSTest, quality sanity, speed (read/write), VRAM, RAM, load time, any errors.
- Primary pick if all gates pass: **Derisked UD-Q3_K_XL** (or MXFP4_MOE if RAM is fine) as the uncensored daily
  model; **Ultra** stays installed as the reference/official fallback.
- If Derisked fails the refusal gate and "maximum freed" is required, test **OBLITERATED MXFP4** (~54 GiB; check
  memory and no-MTP file) — same P3 protocol with `--model-path`; otherwise stay with Derisked or the official Ultra.
- If both fail, stay on official Ultra; the censored route costs nothing except the user's wish.

### P5 — Wire into the autodiarium demo (optional, after P4)
1. Back up `~/.config/autodiarium/demo-web.env` -> `demo-web.env.bak-20261219`.
2. In the env: `LOCAL_LLM_MODEL=<served id from /v1/models>` (e.g. `nemochonk-ultra` or the custom id);
   **remove `DIARIUM_LLM_SPARRA_TOKEN`** — it was built from Swift-Qwen4's 65 932-token vocabulary and the NemoChonk
   Tekken vocabulary has 262 144 ids; sending the old ids as `logit_bias` would suppress the wrong tokens or fail.
   If CJK suppression is still wanted, rebuild the list from a NemoChonk GGUF tokenizer (`tools/sparra_token.py`
   reads GGUF only) or leave it off first and check whether NemoChonk ever writes CJK.
3. Restart the demo consumer services (`autodiarium-demo-agent`, the chat/web worker); check Hindsight's :8080
   config too.
4. Run the demo's own check suites (the 2026-12-15 plan lists them: `tools/ai_prov`, `tools/tjanst_prov`,
   `tools/begaran_prov`, `tools/maskning_prov`, chat 10 questions). Watch for lost speed (NemoChonk 6.7B active is
   ~3.5x slower per token than Qwen4-35B-A3B in community reports) and one-request-at-a-time serving.
5. Rollback: restore the env and `systemctl --user start llamampere-qwen4.service`.

### P6 — Record and close
- Write the measured results (speed, memory, refusal counts, quality sanity) into this file's result table.
- Keep the installed models; delete the losing GGUF if disk matters (200 GB free is fine).
- Note: licence — personal use fine; a commercial MaaS use needs Mistral's separate licence.

## Risks / caveats
- **Preview weights and day-old ecosystem.** All uncensored benchmark numbers are author-reported; the quantized
  GGUFs were verified for PPL/refusal sanity, not full benchmark re-runs. Strata 0.2.35 itself is a fresh release:
  check `strata doctor` and the release's known limits.
- **Heterogeneous metrics** (KLD/PPL/maj@3) are not comparable across rows; our own side-by-side tests are the gate.
- **RAM tightness for the ~50–55 GiB GGUFs** on a 60 GiB PC (Strata "Full performance" pins all VRAM + pinned RAM,
  keeps 2 GiB free; the demo and Hindsight also use memory). Official Ultra needs only 26.6 GiB RAM; a 55 GiB GGUF
  is the tightest; prefer 41–50 GiB (Ultra, UD-Q3_K_XL, UD-Q3_K_S, MXFP4_MOE 49.7) and measure.
- **One request at a time** on the nemochonk engine (`PARALLEL_MAX = 1`), context 131k default; the old setup had
  500k context. If the demo needs more than 131k, raise it in a later step (plan says 131k fits at 23.62 GiB VRAM).
- **Vision on a 24 GB card** runs the reader on the GPU (per release notes) and adds VRAM pressure; check the plan
  and fall back to `--vision cpu` or `--vision off` if the experts' cache suffers.
- **Old tokenizer sidecars**: `DIARIUM_LLM_SPARRA_TOKEN` is invalid for NemoChonk (see P5).
- **App limitation**: community GGUF for nemochonk is terminal-only in 0.2.35. The desktop app model list will
  show Ultra/Compact only (and custom .strata builds, none exist for uncensored).
- **Why not Compact**: only 3.21 bpw whole-file; 94.58% top-1 / 0.0418 KL vs Ultra's 98.25% / 0.0097. On this PC
  it only buys ~12 GiB of RAM and an 11.7 GiB smaller download for ~4x the KL.

## Strong-model re-check (this report was produced on a LESS_CAPABLE model, per AGENTS.md section 0)
Re-check: (1) the final recommendation (Derisked vs OBLITERATED vs Heretic vs official Ultra) and the choice of
`UD-Q3_K_XL`; (2) reading of the author-reported benchmarks and their non-comparability; (3) exact Strata 0.2.35
CLI flags (`--family nemochonk`, `--model-path`, `--custom-label`, `--mtp`, `--vision`, `--restart`, `--no-api-key`)
after the update; (4) whether removing `DIARIUM_LLM_SPARRA_TOKEN` for the demo is acceptable; (5) the memory fit
of the 46–50 GiB GGUF on a 60 GiB box (`strata launch --plan` is authoritative).

## Sources (checked 2026-12-19)
- Mistral 5 Nano model card: https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview
- Mistral 5 news: https://mistral.ai/news/mistral-5/
- Strata 0.2.35 release: https://github.com/Niko1221/Strata/releases/tag/v0.2.35
- Strata NemoChonk pack model card: https://huggingface.co/strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata
- Strata docs: docs/NEMOCHONK.md, docs/TERMINAL_LAUNCH.md, docs/QUANTS.md at github.com/Niko1221/Strata (main);
  `terminal/strata_control/nemochonk_fit.py`, `nemochonk_family.py`, `models.py`; `app/host/src/lib/custom-models.ts`
- Strata 1×/2× RTX 3090 benchmark report: docs/benchmarks/2026-12-17-nemochonk-nano-95b-rtx3090-pl280w.md
- Derisked: https://huggingface.co/Blackfrost-Research/NemoChonk-Nano-95B-A7B-Preview-Derisked and
  https://huggingface.co/Zapdev-Labs/NemoChonk-Nano-95B-A7B-Preview-Derisked-GGUF
- OBLITERATED: https://huggingface.co/OBLITERATUS/NemoChonk-Nano-95B-A7B-OBLITERATED and `-GGUF`
- Heretic: https://huggingface.co/synthetic0x/NemoChonk-Nano-95B-A7B-Heretic and `-GGUF`
- OpenUncensored: https://huggingface.co/OpenUncensored/NemoChonk-Nano-95B-A7B-Uncensored and
  https://openuncensored.com/blog/nemochonk-nano-95b-a7b-uncensored; mudler APEX Uncensored GGUF
- Xylolabs: https://huggingface.co/Xylolabs/NemoChonk-Nano-95B-A7B-Preview-Uncensored
- AtomicChat: https://huggingface.co/AtomicChat/NemoChonk-Nano-95B-A7B-Uncensored-GGUF
- alesha-pro: https://huggingface.co/alesha-pro/Mistral-5-Nano-95B-A7B-Uncensored-Strata
- kitaniai: https://huggingface.co/kitaniai/NemoChonk-Nano-95B-A7B-Abliterated; mrfakename: ...-Preview-abliterated
- Thomas Wilde Tech "Mistral 5 Nano first numbers": https://thomaswildetech.com/software-development/ai-agents/hardware-comparison/nemochonk-nano-95b/
- LinuxCompatible Strata 0.2.35 story; atomicagent.io "Mistral 5 Nano and Flash ... Uncensored Builds"

## Addendum — tqLLM 3.5.0 and Muse-Glimmer-1.5-30B (asked 2026-12-19)

The X post by @coffeecup2020 (David Y. Tan, the tqLLM author) is about **tqLLM 3.5.0** (released 2026-12-19) and
**Muse-Glimmer-1.5-30B**, not about NemoChonk.

### tqLLM 3.5.0 in one paragraph
A C++ inference engine (Apache-2.0, by David Y. Tan) for NVIDIA CUDA (RTX 30/40/50, GB10, V100) and Apple Silicon
Metal. OpenAI-compatible server on :8086, chat page/monitor, multi-GPU `--split layer`, speculative decoding
(DFlash2/MTP), TurboQuant (TQT) weights plus GGUF/EXL3/HF-folder inputs. Small project so far (GitHub ~219 stars
vs Strata's ~66k); its docs contain a direct Qwen4-35B-A3B benchmark against Strata (3.0.0 vs a Strata/alesha
build: 1.11x faster on short, 1.19–1.25x on 128K–261K, 2–10% behind at 8–16K). So it is a credible, fast
competitor engine, not a toy.

### NemoChonk in tqLLM (added in 3.4.0, 2026-12-18; no NemoChonk changes listed in 3.5.0)
- Native NemoChonk engine (Nano only; Flash 422B not tested) with embedded `--mtp` drafting and Pixtral vision.
- Loads: (1) official `mistralai/NemoChonk-Nano-95B-A7B-Preview` HF folder (63.3 GB), (2) Maya-L GGUF,
  (3) standard llama.cpp `nemochonk` GGUF (MXFP4, K-quants, IQ). **It does not read Strata `.strata` packs**
  (Ultra/Compact are Strata format).
- Validated on 2× RTX 3090 (48 GB VRAM + 128 GB RAM, `--split layer`); the supported-models table says single
  NVIDIA GPU "when experts fit or spill to host RAM", but there are **no single-3090 NemoChonk numbers or
  single-GPU validation** (full coherence gate only on the 2-GPU box).
- Meaning for this PC: tqLLM is not a drop-in replacement for Strata for NemoChonk today. It cannot use Strata's
  35–47 GiB Ultra/Compact packs; its realistic NemoChonk inputs are the 63.3 GB HF folder (tight in 60 GiB RAM) or
  standard community GGUFs (e.g. the Derisked ladder) which Strata also runs via its terminal custom-GGUF route.
  Keep **Strata 0.2.35 as the NemoChonk engine**; consider tqLLM only as a later A/B test (its uncensored-GGUF
  support is untested here).

### 3.5.0's actual headline: Muse-Glimmer-1.5-30B on one RTX 3090
Meta Superintelligence Labs, released 2026-12-18, **Apache-2.0**, 29.6B dense (+1.8B ViT), 52 layers (sliding
window 2048 on 39, global NoPE on 13), 1M+ context, text+image+video in, reasoning effort low..xhigh. It is a
different, much smaller and faster model than NemoChonk on this card:

| | NemoChonk-Nano-95B-A7B (Strata, Ultra) | Muse-Glimmer-1.5-30B (tqLLM 3.5.0, TQ_L) |
|---|---:|---:|
| weights | 47.22 GiB (.strata) / 35.53 Compact; GGUF 37–55 GiB | 14.08 GiB TQ_L (TQ_S 11.15 GiB) + 2.74 GiB DFlash2 Q8_0 + 3.58 GiB mmproj |
| context on 24 GB | 131K default (1M possible) | 1M with 4-bit KV (18.3 GB VRAM, TQ_S); 64K+ with q8 KV |
| decode on 1× 3090 | released tables: prompt read 2,382/2,595 tok/s; community 1×3090 GGUF ~66.9 base / 80–92 MTP tok/s | TQ_L + DFlash2 273.88 tok/s code, 202.85 reasoning at 32K; TQ_S 145.4 tok/s at 1M |
| quality | AA Index 35.7; Terminal-Bench 4.1 32.8; FrontierCode 28.2; GDP.pdf 23.6 | AA Index 34 (v5.0.2); Terminal-Bench 4.1 34.9; FrontierCode 26.2; GDP.pdf 26.8; GPQA-D 180/198 = 90.91% (TQ_L+DFlash2); GSM8K 196/200 |
| licence | Mistral 5 Ecosystem Open-Weight (modified MIT) | Apache-2.0 |

So: if the goal is strictly "NemoChonk on Strata", ignore the tweet (tqLLM is not needed there). If the goal is
"the best model this 24 GB card can run", **Muse-Glimmer-1.5-30B via tqLLM 3.5.0 is a serious new candidate**:
1/3 the weights, 3–5× faster, 1M context fits, comparable AA index, better Terminal-Bench, permissive licence.
Caveats: Meta's numbers / tqLLM's numbers are fresh and not independently verified; the TQ_L quant has KLD
0.0379 / top-1 95.20% vs BF16; tqLLM documents only its TQ GGUF and HF BF16 files for Muse (not arbitrary
llama.cpp GGUFs), so the existing uncensored Muse GGUFs (AtomicChat, mrfakename, etc.) are not documented as
loadable by tqLLM — that would be a separate trial (llama.cpp, or tqLLM's HF BF16 path + an abliterated folder).

## Addendum 2 — Project Maya (Purrject Maya) vs Strata (asked 2026-12-19)

The X post (Peasant Smith, 2026-12-18 09:16, "Purrject Maya v1.2.24 is out! NemoChonk Nano 95B-A7B Preview
joins the Maya family") is **Project Maya** — github.com/mw00/project-maya. Since that post the project has
released v1.2.25 … v1.2.32 (latest 2026-12-19 15:22): about ten releases in a day, most of them NemoChonk
speedups/fixes. A local checkout exists at `~/Strata/project-maya` but it is old (v1.1.85, 2026-11-29, before
NemoChonk support). Project size: ~4.2k stars / 640 forks (vs Strata ~66k). Root licence MIT; the Qwen4 and
Mistral 5 Nano engines are under the **Project Maya Attribution License 1.0** (notice must appear in the README,
UI/--version, and release notes of anything redistributed).

### What Maya has for NemoChonk
- Own NemoChonk engine: built-in MTP drafting, Pixtral vision, 1M context (dynamic KV; f16 up to 512K then q8),
  session parking (`.ncslots`, conversations resume without re-prefill), GPU+RAM+SSD expert tiers, hot-expert profile
  (`.nc_eprof`), K-quant/IQ kernels, NVIDIA CUDA (V100+), AMD HIP, Intel Arc SYCL, Windows and Linux.
- Its own GGUF ladder on `peasantsmith/NemoChonk-Nano-95B-A7B-Preview-Maya-GGUF` (measured on 80 held-out texts,
  121K tokens, vs the original):

| Maya size | quant | must be in VRAM+RAM | KL vs original | top-1 |
|---|---|---:|---:|---:|
| Maya-L | MXFP4 (original weights, lossless) | 60.0 GB (+3.34 vision) | 0 | 100% |
| Maya-M | IQ3_S | 45.9 GB (+3.34) | 0.0197 | 95.0% |
| Maya-S | IQ2_M | 38.6 GB (+3.34) | 0.0444 | 92.7% |

- **Built-in refusal ablation, opt-in per request** (`"ablate": true`): a 13 KB direction file for all three
  sizes (`refusal-directions/...bin`), off by default, toggle on Models page or per request, no restart. Model card:
  refused requests 100% -> 4% with it on; docs measure ~1.5–38% decode slowdown (about 3%) and note the cost is longer
  thinking at higher scale (scale 1.375 was needed for thinking-high: 12/120 refused vs 92/120 at scale 1).
  This is a runtime projection; weights are unchanged. (Strata has no such switch; uncensored there means a
  community abliterated GGUF, terminal only.)
- Memory guidance (`docs/MEMORY.md`): Maya-L recommended total VRAM+RAM 72–80 GB ("a 24 GB GPU + 64 GB RAM"),
  Maya-M 56–64 GB ("24 GB GPU + 32–48 GB RAM"), Maya-S 48–56 GB ("24 GB GPU + 32 GB RAM"). Our PC is 24 GB VRAM +
  60.46 GiB RAM = ~84 GB total -> Maya-L is the largest that fits by their rule, though our RAM (60.5 GB) is a little
  under their "64 GB" example; Maya-M/S fit comfortably.
- Speed data (no `1x RTX 3090` Maya-L/M/S row in the README as of v1.2.32): 1x V100 32 GB (RAM experts) Maya-M
  57.4 MTP / 46.3 plain tok/s, Maya-S 66.8/52.0; 1x RX 7900 XTX 24 GB + 192 GB RAM Maya-L 84.1, Maya-M 96.7 MTP;
  a 3090+4070 (24+12 GB) + 128 GB RAM, 64K, Maya-L: 32.5 tok/s baseline, up to ~48 with a learned expert profile;
  2x RTX 3090, 262K, Maya-L: 71.4 tok/s, prefill ~1,400. No head-to-head against Strata on the same machine.

### Strata vs Maya for this PC — verdict
| | Strata 0.2.35 | Project Maya 1.2.32 |
|---|---|---|
| NemoChonk quant quality/size | **Compact 35.53 GiB KL 0.0418 / top-1 94.58%; Ultra 47.22 GiB KL 0.0097 / top-1 98.25%** | Maya-S 38.6 GB KL 0.0444 / 92.7%; Maya-M 45.9 GB KL 0.0197 / 95.0%; Maya-L 60 GB lossless |
| 1x RTX 3090 evidence | official 0.2.35: Compact engine 4K/32K prompt read 2,382/2,595 tok/s; quality 92.09% / 0.0868; fit rule recommends Ultra here | no 3090 NemoChonk row yet; 3090+4070 Maya-L 32.5–48 tok/s; 2x3090 262K 71.4 tok/s; prefill ~1,400 |
| Uncensored | no switch; community GGUF (Derisked) via terminal only | **per-request refusal ablation toggle built in (100% -> 4% refusals, ~3% cost)** |
| Hardware | NVIDIA, AMD, Mac (Apple Silicon), Intel Arc B70; app+terminal | NVIDIA, AMD, Intel Arc, Windows; dashboard + chat + OpenAI/Anthropic API |
| Maturity / risk | 0.2.35 released today; larger project (66k stars); purpose-built pack & fit rules; MIT | NemoChonk engine 1–2 days old, 10 releases in ~34 h (very active, high churn); small project; attribution licence on the NemoChonk engine |
| Extra | DMTP5 drafter, Vision pack, presets/tune, app | session parking, dynamic KV, 1M default, Turbo mode, models page, cost-saved panel |

**Recommendation stays: Strata for the NemoChonk plan.** It has the better quant-for-size (Ultra's KL is half of
Maya-M at +1.3 GiB; Compact beats Maya-S on both size and KL), a 1x-3090-validated fit rule (recommends Ultra) and
MIT licensing. Maya is the better engine for (a) the built-in uncensored switch, (b) AMD/Intel/Windows hardware, and
(c) lossless 60 GB Maya-L if you have 60+ GB RAM free and can accept ~30–50 tok/s. It is worth a cheap A/B later
(Maya-M, port 8081): same prompts as the Strata test, no obligation to switch. Also watch Maya's release pace — the
v1.2.24 numbers in the tweet were superseded ~10 times the same day.

## Addendum 3 — first reports on Strata 0.2.35: vision bug, GGUF broken, speed (2026-12-19 evening)

A post by @DeepBlue9696 (2026-12-19 17:57) reports **NemoChonk "q8", effort high, 82k-token thinking, 17k-token
output, 30 tok/s generation, 350 tok/s prompt processing, engine Strata, no vision ("cuz is bugged")**. Checked
against the Strata issue tracker: the vision and GGUF reports are **real, open bugs in 0.2.35**, not just the
user's tuning.

### Confirmed 0.2.35 problems (GitHub issues, all open at 18:00 UTC 2026-12-19)
- **Vision is broken for NemoChonk packs** (#10328, reproduced, several confirmations Linux/Windows/Terminal/app):
  every `image_url` request returns HTTP 400 `image_token_count 1 placeholders vs N image tokens`. Cause: the
  chat template emits one `[IMG]` marker per picture, the ncx engine expects one per image row (`gh*gw`), nothing
  expands it. Fix PR **#10332** ("Expand NemoChonk image markers before prefill") is open, not merged. An
  unmerged serve-side workaround is in the #10328 comments (expands [IMG] -> [IMG]xcols + [IMG_BREAK] ... [IMG_END]).
  -> **Disable vision for now** (`--vision off`), and do not rely on the demo's vision question until the fix ships.
- **Community GGUF cannot run on the shipped engine** (#10327, #10348): the shipped `strata-nemochonk 0.1.85`
  is the `.strata`-only `ncx` engine — it exits `not a .strata file` on a community GGUF, and the PR #10348 fix
  only changes scan/setup to stop promising it runs. The GGUF-capable engine is in PR #10138's branch (source
  build). -> **Our P3 Derisked-GGUF-via-Strata route is blocked in 0.2.35.** Options: wait for a GGUF-capable
  engine release; build PR #10138 branch from source (not verified, ~2 min build); or run the uncensored GGUF in
  another engine (llama.cpp / llamAmpere / tqLLM / Maya); or use Maya's runtime refusal-ablation switch instead.
- **Released engine is single-GPU only** (#10354, #10353, #10334): the 0.1.85 pack engine uses only one card;
  the multi-GPU peer-direct/pipeline code exists only in PR #10138's branch. We have one GPU, so no impact.
- Other 0.2.35 NemoChonk issues: Compact OOM on 2x3060/64GB (#10329; works at 128K), exit 6 on 8 GB cards
  (#10330), Windows pinned-RAM cap -> slow once capped (#10338), long-context decode regression at 256K on
  Windows 3090 Ti 15.5 -> 11.9 tok/s (#10259), GUI bad JSON (#10326), CPU-vision memory/threads (#10351/#10352).
- Author's own note on X (4 h ago): "Performance optimizations coming very soon!" — 0.2.35 is the first cut.

### On the 30 tok/s / 350 tok/s numbers
- 0.2.35 publishes **no 1x RTX 3090 writing speed** for NemoChonk; only prompt-read on a rented 3090
  (2,382 tok/s at 4K, 2,595 at 32K, Compact). The 5090 rows: Compact 241.8 writing (284.6 with DMTP5), Ultra 213.6.
- Reports for single 24 GB-class cards with RAM offload are much lower: released 0.1.85 on a 2x4060Ti/110 GB box
  used one card at 20.8 tok/s + 676 prefill (#10354); a single 3090 Ti with Q4_K_M at 262K GGUF: 11.9–22.9 tok/s
  decode, 105–191 prefill (#10259); a 3090+4070 Maya-L 32.5 tok/s. So **30 tok/s / 350 tok/s at ~100K context on a
  24 GB card with half the experts in RAM is in the expected range for this first release** — not a crazy
  mis-tuning result. "q8" could be q8 KV or a Q8 GGUF (~54 GiB UD-Q8_K_XL); note a community GGUF cannot even
  start on the shipped engine (#10327), so it is likely q8 KV / a source build.
- What would count as tuning mistakes to check before blaming: context set far beyond need (131k vs 32k),
  vision on (broken, and it costs CPU RAM/threads), `--parallel > 1`, Windows pinned-memory cap (keep RAM budget
  under the cap; #10338), and on multi-GPU setups the launcher plans one GPU only (#10334).

### Revised plan implications
1. P2 (official Ultra): use **`--vision off`** until #10332 lands; remove the vision test from the gate (mark it
   known-broken, re-test after the fix). Text, tools, reasoning, long context tests stay.
2. P3 (uncensored GGUF via Strata): **blocked** on 0.2.35. Move it to a "wait for engine or source build"
   step; meanwhile the uncensored alternatives are llama.cpp/llamAmpere (current stack), Maya's `ablate` switch,
   or tqLLM. Do not download the Derisked GGUF expecting `strata launch --model-path` to work yet.
3. Add a speed gate: measure Compact and Ultra writing/prefill at 32K and 131K on this 3090 before judging;
   compare to the release's 2,382/2,595 prompt-read and to #10354/#10259 ranges. If it is ~20–50 tok/s at
   100K context, that is the engine's state, not a misconfiguration.
4. The demo's vision feature (`ask_vision`) will fail on Strata 0.2.35 -> keep the old llamAmpere-on-8080 setup
   for the demo until the vision fix, or run Strata text-only.

## Addendum 4 — Will llamAmpere run NemoChonk? (asked 2026-12-19)

**No, not today.** llamAmpere (JakeATX/llamAmpere, the llama.cpp fork for Ampere used now for Swift-Qwen4 on
`:8080`) is at v0.9.1.2 (2026-12-19 04:37; installed: v0.9.1.1). Its tree has no NemoChonk architecture code:
no `nemochonk`/`mistral5` in `src/llama-arch.cpp`, `src/llama-model.cpp`, `src/llama-vocab.cpp`; no
`src/models/nemochonk*`; no mention in README, releases (v0.9.1, v0.9.1.1, v0.9.1.2) or issues/PRs. Its llama.cpp
snapshot predates upstream llama.cpp's NemoChonk work (PR #35028 merged 2026-12-17, MTP #35052, recurrent replay
#35025 still open). It would fail on `general.architecture = nemochonk` / unknown model architecture.
- Upstream llama.cpp master can load NemoChonk GGUF (and its 1x RTX 3090 reports exist: Unsloth UD-Q4_K_XL 49.72 GiB
  ~72.5 base / 96.4 MTP tok/s; AtomicChat Q4_K_M 55 GiB ~66.9 / 80–92), so if llamAmpere pulls those upstream
  commits it should run on our 24 GB + 60.5 GiB box with its bounded hot-expert RAM tier / dynamic KV — but that
  is not in the current release.
- Otherwise, on this machine NemoChonk runs through Strata 0.2.35 (official Ultra/Compact `.strata` packs; text
  only until the vision fix) or an upstream llama.cpp build. llamAmpere's `--decensor` (runtime refusal removal)
  is only wired for models it already supports (Qwen3.8, Qwen4, Inkling 2 Mini); not NemoChonk yet.

## Addendum 5 — Could we fork llamAmpere and add NemoChonk? (asked 2026-12-19)

Checked in a throwaway clone (`/tmp/la_check`, current main `eb035d1` = v0.9.1.2 tree).

**Yes, in principle — and the blueprint already exists upstream.** llama.cpp merged NemoChonk support:
- **#35028** "add Mistral NemoChonk Nano and Flash support" — 25 files, +1011/−36 (new `src/models/nemochonk.cpp`
  ~403 lines, `conversion/nemochonk.py` 166, template 102, mtmd vision 78, plus small hunks in llama-arch,
  llama-graph, llama-hparams, llama-model). Merged 2026-12-17 (`80ca635e13fe...`).
- **#35052** built-in MTP — 2 files, +43/−38, merged 2026-12-18.
- **#35206** recurrent rollback — 7 files, +30/−15, merged 2026-12-19.
- Still open: **#35025** recurrent replay (8 files, +29/−16), **#35165** tensor-parallel, **#35176** indexer_top_k fix.
All MIT.

**How close is llamAmpere?** I dry-ran the upstream patches on a fresh llamAmpere clone:
- #35028: 49 hunks apply (6 with fuzz/offset), **3 fail**: `src/llama-context.cpp` `auto_fkvr` hunk,
  `src/llama-model.cpp` `create_memory` hunk (llamAmpere's version is heavily rewritten around line 6155 with
  Qwen4/QSA-specific branches), and one test hunk. Same files (hparams, models.h, graph, arch) mostly align.
- After #35028, #35052 (MTP) applies cleanly. #35025 and #35206 (recurrent replay/rollback) do **not**:
  llamAmpere's `llama-context`, `llama-graph`, `llama-memory-recurrent`, `delta-net-base` differ → manual port.
- llamAmpere already has the primitives NemoChonk needs: `llm_build_delta_net_base`, `llama_memory_hybrid_idx`,
  gated-delta-net + lightning-indexer CUDA kernels, `LLM_ARCH_QWEN4EXP` and indexer hparams.

**What to copy vs. what is only "learn from":**
- **llama.cpp PRs #35028/#35052/#35206/#35025** — the direct source to port (MIT).
- **V3sr/chonk.cpp** — llama.cpp pinned at exactly the NemoChonk merge `80ca635` + MIT patches for CUDA MoE
  expert cache / PCIe prefetch / MTP-2. This is the closest to what "llamAmpere + NemoChonk on a 3090" would be:
  it reports **108.2 tok/s** diverse 4K decode, 119–121 warm/code, **1,661 tok/s prefill on one RTX 3090** with a
  49.7 GiB `Q8_0-MXFP4` GGUF + 1.8 GiB draft, recommended 64 GB+ host RAM (we have 60.5). Prebuilt installer +
  `patches/*.patch` (MIT). Much of its gain is the expert-cache idea llamAmpere already has (bounded hot-expert
  RAM tier); the port is **optional extra**.
- **Unsloth** — not engine code: their GGUFs (UD-Q4_K_XL 49.72 GiB, UD-Q8_K_XL 49.5+7.5 GiB, IQ2_XXS 24.9 GiB …)
  and MTP GGUF are the test artifacts; use for smoke tests and quant comparisons.
- **Strata** (`engine/src/nemochonk`, MIT) and **tqLLM** (`src/models/mistral/nemochonk`, Apache-2.0) — separate
  engines with their own formats/data layout and `.strata` packs; not directly copyable into llama.cpp. Their
  useful exports are ideas: host-expert tier/CPU lane overlap, adaptive MTP depth, DMTP5-style drafter, their
  quality gate protocols (Golden-36 etc.). License-wise both could be borrowed with attribution, but the
  llama.cpp port does not need them.

**Plan if we do it** (one branch, `nemochonk`):
1. Fork/clone llamAmpere → new branch; add upstream llama.cpp as a remote and cherry-pick #35028.
2. Manually fix the 3 conflicts: add `LLM_ARCH_NEMOCHONK` to the `auto_fkvr` condition in `llama-context.cpp`;
   add NemoChonk to the hybrid-idx branch in `llama-model.cpp`'s `create_memory` (llamAmpere's custom Qwen4 branch:
   keep its Qwen4-specific logic, add a NemoChonk case with `filter_attn = !is_recr`, `filter_recr = is_recr`,
   `filter_idx = filter_attn` when `indexer_head_size > 0`, MTP filter `il >= n_layer()`); tests.
3. Cherry-pick #35052 (clean). Port #35206 and #35025 by hand into llamAmpere's recurrent/graph code (sets the
   recurrent replay/rollback; needed for multi-turn cache reuse/long context); pick #35176/#35165 (optional).
4. Build CUDA sm_86 (`cmake -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86 ...`), run `tests/test-llama-archs`.
5. Smoke test with Unsloth `UD-Q4_K_XL` (or a smaller quant first: UD-IQ2_XXS 24.9 GiB) through `llama-server`:
   coherence, tool calls, reasoning, MTP on/off, 32K context; then benchmark 4K/16K decode/prefill and compare with
   the llama.cpp 1x3090 numbers (~66.9 base / 80–92 MTP tok/s Q4_K_M; chonk 108) and with Strata.
6. Optional after that: check llamAmpere `--decensor` on NemoChonk (was only tested on Qwen3.8/Qwen4/Inkling — the
   direction extractor may need an arch hook), and borrow chonk.cpp's expert-cache patches.
7. Upgrade the fork's other features (dynamic tiered KV etc.) need a re-run of their tests.

**Effort/risk:** roughly 1,000 lines from upstream of which ~400 are a new self-contained model file; the
remaining work is 3 manual conflict resolutions + the recurrent patch port + build/test/benchmark. A focused day or
two for someone who knows llama.cpp; more with the recurrent patches and benchmarking. Main risks: llamAmpere's
customised graph/context/memory code; recurrent replay #35025 still open upstream; the fork may drift. Extra
context: llamAmpere is actively maintained (v0.9.1.2 today) and has not opened an issue/P R for NemoChonk yet — they
may add it themselves soon.

**Pragmatic alternative before forking:** try chonk.cpp (ready-made 3090-tuned llama.cpp with NemoChonk) or plain
upstream llama.cpp master now; keep llamAmpere for Swift-Qwen4/Qwen4; only fork if we want llamAmpere's feature set
(dynamic tiered KV, multi-model service, `--decensor`) on NemoChonk too. I would not start the fork as the first
step — a one-evening test with chonk/upstream answers "which engine is fast enough on this 3090" first.

(Static patch feasibility only — no build was attempted; no files in the user's repos were modified.)

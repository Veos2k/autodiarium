"""Skriver token-id:n som modellen inte får skriva: kinesiska, japanska och koreanska tecken.

    python3 tools/sparra_token.py <modell.gguf> <ut.json>

Swift-Qwen4 skrev ibland några kinesiska tecken mitt i ett svenskt svar i chatten (provet 2026-12-15). Filen anges med
DIARIUM_LLM_SPARRA_TOKEN, och agenten och chatten skickar id:na som logit_bias -100 (docs/reference/configuration.md).
Läser bara ordlistan i filens huvud (GGUF), inte vikterna, och behöver inga paket.
"""
import json
import struct
import sys

# Typerna i ett GGUF-huvud: storleken i byte för talen, 8 är en sträng och 9 en lista.
STORLEK = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def ordlista(sokvag):
    with open(sokvag, "rb") as f:
        def tal(fmt):
            return struct.unpack("<" + fmt, f.read(struct.calcsize(fmt)))[0]

        def strang():
            return f.read(tal("Q"))

        def hoppa(typ):
            if typ == 8:
                strang()
            elif typ == 9:
                deltyp, n = tal("I"), tal("Q")
                for _ in range(n):
                    hoppa(deltyp)
            else:
                f.read(STORLEK[typ])

        if f.read(4) != b"GGUF":
            sys.exit("inte en GGUF-fil")
        tal("I"), tal("Q")
        for _ in range(tal("Q")):
            nyckel, typ = strang().decode(), tal("I")
            if nyckel == "tokenizer.ggml.tokens":
                tal("I")
                return [strang().decode("utf-8", "replace") for _ in range(tal("Q"))]
            hoppa(typ)
    sys.exit("ingen ordlista (tokenizer.ggml.tokens) i filen")


def byte_karta():
    """GPT-2:s byte-nivå: varje byte står som ett tecken i ordlistan."""
    bs = list(range(33, 127)) + list(range(161, 173)) + list(range(174, 256))
    cs, n = bs[:], 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return {chr(c): b for b, c in zip(bs, cs)}


def sparrad(rad):
    # 0xE3–0xED inleder tecknen U+3000–U+DFFF (kinesiska, japanska, koreanska). 0xE2 (tankstreck, citattecken) får
    # vara kvar. Helbreda och halvbreda tecken (U+FF00–U+FFEF) börjar med EF BC–EF BF.
    return any(0xE3 <= b <= 0xED for b in rad) or any(bytes([0xEF, b]) in rad for b in range(0xBC, 0xC0))


def main():
    karta = byte_karta()
    ids = []
    for i, t in enumerate(ordlista(sys.argv[1])):
        try:
            rad = bytes(karta[ch] for ch in t)
        except KeyError:  # specialtoken som <|im_end|>
            continue
        if sparrad(rad):
            ids.append(i)
    with open(sys.argv[2], "w") as f:
        json.dump(ids, f)
    print(f"{len(ids)} token spärrade")


if __name__ == "__main__":
    main()

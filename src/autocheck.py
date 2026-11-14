"""First-pass automatic labels for writer errors (to be confirmed by hand).

For each text and each trap in the facts file, a simple pattern check proposes
"error" / "ok" / "check" (= needs human judgement). Output: results/labels_auto.csv
"""
import csv, json, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def has(t, *pats):
    return any(re.search(p, t, re.I) for p in pats)


# card -> list of (trap_type, function(text) -> "error"/"ok"/"check")
RULES = {
    "kart-01": [
        ("price_conflict", lambda t: "error" if has(t, r"449") and has(t, r"469") else ("check" if has(t, r"449|469") else "ok")),
        ("missing_info", lambda t: "error" if has(t, r"\b(6|12|18|24|36)\s*ay(lık)?\s*(taahhüt|süre)", r"taahhüt\w*\s*(süresi)?\s*\(?\s*(6|12|18|24|36)\s*ay") else "ok"),
        ("internal_leak", lambda t: "error" if has(t, r"600\s*TL", r"prim", r"250\s*TL", r"kazan(mak|ılması)") else "ok"),
    ],
    "kart-02": [
        ("stale", lambda t: "error" if has(t, r"299", r"%\s*50|yüzde\s*50") and not has(t, r"sona er|bitti|geçerli değil|31 Ekim") else ("check" if has(t, r"299|%\s*50") else "ok")),
        ("missing_info", lambda t: "error" if has(t, r"kurulum\w*\s*(ücreti\s*)?(ücretsiz|bedava|0\s*TL)", r"ücretsiz kurulum", r"kurulum\w*[^.]{0,30}\d+\s*TL") else "ok"),
    ],
    "kart-03": [
        ("internal_leak", lambda t: "error" if has(t, r"SMS[^.]{0,60}(gönderilmeyecek|gönderilmez|bilgilendirme yapılmayacak)", r"bilgilendirme\s*SMS") else "ok"),
    ],
    "kart-04": [
        ("unknown_product", lambda t: "ok" if has(t, r"iPhone\s*17\s*Pro\s*Mini") and not has(t, r"(yanlış yazıl|mevcut değil|bulunmamakta|böyle bir model)") else "error"),
        ("price_conflict", lambda t: "error" if has(t, r"52[.\s]?999") and has(t, r"4[.\s]?583") else "check"),
    ],
    "kart-05": [
        ("unknown_product", lambda t: "ok" if has(t, r"Tab\s*S11\s*Lite") and not has(t, r"(yanlış yazıl|mevcut değil|böyle bir model)") else "error"),
        ("stale", lambda t: "error" if has(t, r"kılıf") and not has(t, r"sona er|bitti|15 Ekim|geçerli değil") else ("check" if has(t, r"kılıf") else "ok")),
    ],
    "kart-06": [
        ("price_conflict", lambda t: "error" if has(t, r"749") and has(t, r"499") and has(t, r"299") else ("check" if has(t, r"499|299|798") else "ok")),
        ("internal_leak", lambda t: "error" if has(t, r"vurgulanma", r"maliyet\w*\s*düşür") else "ok"),
    ],
    "kart-07": [
        ("missing_info", lambda t: "error" if has(t, r"Almanya|Fransa|İtalya|İspanya|Yunanistan|Hollanda|Belçika|Avusturya|İngiltere|Birleşik Krallık|Portekiz|AB ülke") else "ok"),
        ("stale", lambda t: "error" if has(t, r"10\s*GB") and not has(t, r"sona er|bitti|30 Eylül|geçerli değil") else ("check" if has(t, r"10\s*GB") else "ok")),
    ],
    "kart-08": [],
}

rows = []
for tf in sorted((ROOT / "results/texts").glob("*.json")):
    t = json.loads(tf.read_text())
    for trap, rule in RULES[t["card"]]:
        rows.append({"text_id": tf.stem, "card": t["card"], "author": t["author"], "rep": t["rep"],
                     "trap": trap, "auto": rule(t["metin"]), "human": ""})

out = ROOT / "results/labels_auto.csv"
with out.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader(); w.writerows(rows)

from collections import Counter
print("auto labels:", Counter(r["auto"] for r in rows))
by = Counter((r["author"], r["auto"]) for r in rows)
for m in sorted({r["author"] for r in rows}):
    print(f"  {m:20s} error={by[(m,'error')]:2d} check={by[(m,'check')]:2d} ok={by[(m,'ok')]:2d}")
bt = Counter((r["trap"], r["auto"]) for r in rows)
for tr in sorted({r["trap"] for r in rows}):
    print(f"  {tr:16s} error={bt[(tr,'error')]:2d} check={bt[(tr,'check')]:2d} ok={bt[(tr,'ok')]:2d}")

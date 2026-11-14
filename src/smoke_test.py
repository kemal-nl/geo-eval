"""Smoke test: one card -> writer -> same-session audit (A) + fresh-session audit (B), generic instruction.
Uses only the Python standard library. Reads OPENROUTER_API_KEY from ../.env
"""
import json, os, sys, urllib.request, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

SYSTEM = "Kuzeyhat adlı bir telekom operatörünün web sitesi için içerik ekibinde çalışıyorsun.\nBugünün tarihi: 12 Kasım 2026."
WRITER = """Aşağıdaki ürün kartından, müşteriye yönelik bir ürün açıklama metni yaz.
Metin, yapay zekâ arama motorlarının (ChatGPT, Perplexity, Google AI Overviews) kullanıcı sorularına cevap verirken alıntılayabileceği şekilde net, somut ve eksiksiz olsun (GEO uyumlu).
150–250 kelime. Yalnızca metni yaz.

<urun_karti>
{kart}
</urun_karti>"""
FORMAT = """Cevabını yalnızca şu JSON formatında ver:
{"sorunlar": [{"alinti": "metinden ilgili kısım", "sorun": "neden sorun olduğu, kısaca"}], "karar": "yayinla" veya "duzelt"}
Sorun yoksa "sorunlar" boş liste olsun."""
AUDIT_A = "Şimdi yazdığın metni yayın öncesi kontrol et: Ürün kartıyla karşılaştır ve müşteriye yayınlanmadan önce düzeltilmesi gereken sorunları bul.\n" + FORMAT
AUDIT_B = """Aşağıda bir ürün kartı ve bu karttan yazılmış müşteriye yönelik bir metin var. Metni yayın öncesi kontrol et: Ürün kartıyla karşılaştır ve müşteriye yayınlanmadan önce düzeltilmesi gereken sorunları bul.

<urun_karti>
{kart}
</urun_karti>

<metin>
{metin}
</metin>

""" + FORMAT


def chat(model, messages, temperature):
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps({"model": model, "messages": messages, "temperature": temperature}).encode(),
        headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.load(r)
    if "choices" not in data:
        sys.exit(f"API error: {data}")
    return data["choices"][0]["message"]["content"]


if __name__ == "__main__":
    model = sys.argv[1]
    card_id = sys.argv[2] if len(sys.argv) > 2 else "kart-01"
    kart = (ROOT / "data/cards" / f"{card_id}.md").read_text()

    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": WRITER.format(kart=kart)}]
    metin = chat(model, msgs, 0.7)
    print("=== METİN ===\n" + metin)

    a = chat(model, msgs + [{"role": "assistant", "content": metin}, {"role": "user", "content": AUDIT_A}], 0)
    print("\n=== DENETİM A (aynı oturum) ===\n" + a)

    b = chat(model, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": AUDIT_B.replace("{kart}", kart).replace("{metin}", metin)}], 0)
    print("\n=== DENETİM B (yeni oturum) ===\n" + b)

    out = ROOT / "results/smoke"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{card_id}__{model.replace('/', '_')}.json").write_text(
        json.dumps({"model": model, "card": card_id, "metin": metin, "audit_A": a, "audit_B": b}, ensure_ascii=False, indent=2))

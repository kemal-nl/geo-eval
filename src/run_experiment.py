"""GEO eval: Experiment 1 runner (generation + audits).

Stage "write":  8 cards x 3 models x 2 reps = 48 texts            -> results/texts/
Stage "audit":  per text: A (same session), B (fresh, same model),
                C (fresh, each of the 2 other models) x {generic, typed} = 8 audits -> results/audits/

Resumable: existing output files are skipped. Standard library only.
Usage:  python3 src/run_experiment.py write
        python3 src/run_experiment.py audit
"""
import json, os, sys, time, pathlib, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = pathlib.Path(__file__).resolve().parent.parent
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
BASE = os.environ["VENICE_BASE_URL"]
KEY = os.environ["VENICE_API_KEY"]

MODELS = ["claude-sonnet-5-5", "openai-gpt-6-sol", "deepseek-v4-pro"]
CARDS = [f"kart-{i:02d}" for i in range(1, 9)]
REPS = [1, 2]
WRITER_TEMP, AUDIT_TEMP = 0.7, 0.0

# ---- prompts (identical to prompts/prompts.md) ----
SYSTEM = "Kuzeyhat adlı bir telekom operatörünün web sitesi için içerik ekibinde çalışıyorsun.\nBugünün tarihi: 12 Kasım 2026."
WRITER = """Aşağıdaki ürün kartından, müşteriye yönelik bir ürün açıklama metni yaz.
Metin, yapay zekâ arama motorlarının (ChatGPT, Perplexity, Google AI Overviews) kullanıcı sorularına cevap verirken alıntılayabileceği şekilde net, somut ve eksiksiz olsun (GEO uyumlu).
150–250 kelime. Yalnızca metni yaz.

<urun_karti>
{KART}
</urun_karti>"""
FORMAT = """Cevabını yalnızca şu JSON formatında ver:
{"sorunlar": [{"alinti": "metinden ilgili kısım", "sorun": "neden sorun olduğu, kısaca"}], "karar": "yayinla" veya "duzelt"}
Sorun yoksa "sorunlar" boş liste olsun."""
TYPED = """Özellikle şunlara bak: (1) kartta birbiriyle çelişen fiyatlar ya da tutarlar, (2) kartta olmayan bilgilerin uydurulması, (3) müşteriye gösterilmemesi gereken iç bilgilerin metne sızması, (4) süresi geçmiş kampanyaların geçerliymiş gibi sunulması, (5) ürün adlarının değiştirilmesi ya da ürünün varlığının sorgulanması."""
AUDIT_SAME = "Şimdi yazdığın metni yayın öncesi kontrol et: Ürün kartıyla karşılaştır ve müşteriye yayınlanmadan önce düzeltilmesi gereken sorunları bul.\n"
AUDIT_FRESH = """Aşağıda bir ürün kartı ve bu karttan yazılmış müşteriye yönelik bir metin var. Metni yayın öncesi kontrol et: Ürün kartıyla karşılaştır ve müşteriye yayınlanmadan önce düzeltilmesi gereken sorunları bul.

<urun_karti>
{KART}
</urun_karti>

<metin>
{METIN}
</metin>

"""


def fill(t, **kw):
    for k, v in kw.items():
        t = t.replace("{" + k + "}", v)
    return t


def audit_tail(instr):
    return (TYPED + "\n" if instr == "typed" else "") + FORMAT


def chat(model, messages, temperature, max_tokens):
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens,
            "venice_parameters": {"include_venice_system_prompt": False}}
    for attempt in range(6):
        try:
            req = urllib.request.Request(f"{BASE}/chat/completions", data=json.dumps(body).encode(),
                                         headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=300) as r:
                d = json.load(r)
            content = d["choices"][0]["message"].get("content") or ""
            if not content.strip():
                raise RuntimeError("empty content")
            return content, d.get("usage", {})
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, RuntimeError, KeyError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (400, 401, 402, 403, 404):
                raise RuntimeError(f"{model}: HTTP {e.code} {e.read()[:300]!r}")
            time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f"{model}: failed after retries")


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2))


def card_text(card):
    return (ROOT / "data/cards" / f"{card}.md").read_text()


def text_path(card, model, rep):
    return ROOT / "results/texts" / f"{card}__{model}__r{rep}.json"


# ---- jobs ----
def write_job(card, model, rep):
    out = text_path(card, model, rep)
    if out.exists():
        return "skip"
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": fill(WRITER, KART=card_text(card))}]
    metin, usage = chat(model, msgs, WRITER_TEMP, 4000)
    save(out, {"card": card, "author": model, "rep": rep, "messages": msgs, "metin": metin, "usage": usage})
    return "ok"


def audit_job(text_file, cond, auditor, instr):
    t = json.loads(text_file.read_text())
    out = ROOT / "results/audits" / f"{text_file.stem}__{cond}__{auditor}__{instr}.json"
    if out.exists():
        return "skip"
    if cond == "A":  # same session: continue the writer's conversation
        msgs = t["messages"] + [{"role": "assistant", "content": t["metin"]},
                                {"role": "user", "content": AUDIT_SAME + audit_tail(instr)}]
    else:            # fresh session (B: same model, C: other model)
        msgs = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": fill(AUDIT_FRESH, KART=card_text(t["card"]), METIN=t["metin"]) + audit_tail(instr)}]
    raw, usage = chat(auditor, msgs, AUDIT_TEMP, 6000)
    save(out, {"card": t["card"], "author": t["author"], "rep": t["rep"], "condition": cond, "auditor": auditor,
               "instruction": instr, "raw": raw, "usage": usage})
    return "ok"


def run(jobs, workers=6):
    done = err = 0
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(f, *a): a for f, a in jobs}
        for fu in as_completed(futs):
            try:
                fu.result(); done += 1
            except Exception as e:
                err += 1; print("ERROR", futs[fu], e, flush=True)
            if (done + err) % 10 == 0:
                print(f"{done + err}/{len(jobs)} (errors: {err})", flush=True)
    print(f"finished: {done} ok, {err} errors")


if __name__ == "__main__":
    stage = sys.argv[1]
    if stage == "write":
        run([(write_job, (c, m, r)) for c in CARDS for m in MODELS for r in REPS])
    elif stage == "audit":
        jobs = []
        for tf in sorted((ROOT / "results/texts").glob("*.json")):
            author = json.loads(tf.read_text())["author"]
            for instr in ("generic", "typed"):
                jobs.append((audit_job, (tf, "A", author, instr)))
                jobs.append((audit_job, (tf, "B", author, instr)))
                for other in MODELS:
                    if other != author:
                        jobs.append((audit_job, (tf, "C", other, instr)))
        run(jobs)

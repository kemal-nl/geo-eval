"""Report writers: JSON, CSV and a self-contained HTML page (no external assets)."""
from __future__ import annotations

import csv
import html
import json
import pathlib
from typing import Any

from geo_eval import __version__
from geo_eval.categories import title as cat_title

FORMATS = ("json", "csv", "html")
COND_NAMES = {"A": "A · same session", "B": "B · fresh session, same model", "C": "C · other model"}


def _pct(v: list[int] | None) -> str:
    if not v or not v[1]:
        return "–"
    return f"{v[0]}/{v[1]} ({100 * v[0] / v[1]:.0f}%)"


def _num(v: Any, fmt: str = "{}") -> str:
    return "n/a" if v is None else fmt.format(v)


def public_summary(summary: dict[str, Any]) -> dict[str, Any]:
    return {"geo_eval_version": __version__, **{k: v for k, v in summary.items() if not k.startswith("_")}}


# -- JSON / CSV --------------------------------------------------------------------------
def write_json(summary: dict[str, Any], out: pathlib.Path) -> list[pathlib.Path]:
    p = out / "summary.json"
    p.write_text(json.dumps(public_summary(summary), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return [p]


def model_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for alias, m in summary["models"].items():
        w, a = m["writer"], m["auditor"]
        wu, au = w.get("usage") or {}, a.get("usage") or {}
        costs = [u.get("cost_usd") for u in (wu, au) if u]
        rows.append({
            "model": alias,
            "texts_written": w["texts"], "writer_errors": w["errors"], "trap_opportunities": w["opportunities"],
            "writer_error_rate": w["error_rate"], "writer_faithfulness": w["faithfulness"],
            "audits": a["audits"], "catches": a["catches"][0], "catch_opportunities": a["catches"][1],
            "recall": a["recall"],
            **{f"recall_{c}": (a["recall_by_condition"].get(c) or {}).get("rate") for c in "ABC"},
            "control_issues_mean": a["control_issues_mean"],
            "parse_failures": (a["parse_failures"] or [0])[0],
            "prompt_tokens": (wu.get("prompt_tokens") or 0) + (au.get("prompt_tokens") or 0),
            "completion_tokens": (wu.get("completion_tokens") or 0) + (au.get("completion_tokens") or 0),
            "cost_usd": round(sum(costs), 4) if costs and None not in costs else None,
            "latency_mean_s_writer": wu.get("latency_mean_s"), "latency_mean_s_auditor": au.get("latency_mean_s"),
        })
    return rows


def _write_csv(path: pathlib.Path, rows: list[dict[str, Any]]) -> pathlib.Path:
    with path.open("w", newline="", encoding="utf-8") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return path


def write_csv(summary: dict[str, Any], out: pathlib.Path) -> list[pathlib.Path]:
    def split(d, names):
        return [{**dict(zip(names, k.split("/", len(names) - 1), strict=False)), "caught": v[0], "total": v[1],
                 "rate": round(v[0] / v[1], 4) if v[1] else None} for k, v in d.items()]
    return [
        _write_csv(out / "metrics_by_model.csv", model_rows(summary)),
        _write_csv(out / "recall_by_condition.csv", split(summary["recall"], ["condition", "instruction"])),
        _write_csv(out / "recall_by_category.csv",
                   split(summary["recall_by_category_instruction"], ["condition", "instruction", "category"])),
        _write_csv(out / "recall_by_auditor.csv",
                   split(summary["recall_by_auditor"], ["condition", "auditor", "instruction"])),
    ]


# -- HTML --------------------------------------------------------------------------------
CSS = """
:root{--bg:#fcfcfb;--ink:#1f1f1e;--muted:#6b6a64;--line:#e4e3de;--card:#fff;--g:#2a78d6;--t:#eb6834}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--ink:#ecebe6;--muted:#a3a29b;--line:#33332f;--card:#1e1e1c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:1040px;margin:0 auto;padding:40px 24px 64px}h1{font-size:26px;margin:0 0 4px}
h2{font-size:18px;margin:40px 0 12px;padding-top:8px;border-top:1px solid var(--line)}
.sub{color:var(--muted);margin:0 0 24px}.note{color:var(--muted);font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile b{display:block;font-size:24px;font-variant-numeric:tabular-nums}.tile span{color:var(--muted);font-size:13px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line)}th{color:var(--muted);font-weight:600}
td:first-child{white-space:nowrap}td.n,th.n{text-align:right}.wrap{overflow-x:auto}
.legend span{display:inline-flex;align-items:center;gap:6px;margin-right:18px}
.sw{width:12px;height:12px;border-radius:2px;display:inline-block}svg text{fill:var(--ink)}svg .grid{stroke:var(--line)}
"""


def _bars(summary: dict[str, Any]) -> str:
    rec = summary["recall"]
    conds = [c for c in "ABC" if any(k.startswith(c + "/") for k in rec)]
    if not conds:
        if summary["counts"]["writer_errors"] and not summary["counts"]["audits"]:
            return "<p class='note'>No audits yet: run the audit stage to measure recall.</p>"
        return "<p class='note'>No writer errors were labelled, so recall is undefined.</p>"
    w, h, x0, y0 = 640, 240, 48, 16
    gw = (w - x0) / len(conds)
    bw = min(48, gw * 0.3)
    s = [f"<svg viewBox='0 0 {w} {h + 50}' width='100%' role='img' aria-label='Recall by condition'>"]
    for p in (0, 25, 50, 75, 100):
        y = y0 + h - h * p / 100
        s.append(f"<line class='grid' x1='{x0}' x2='{w}' y1='{y:.1f}' y2='{y:.1f}'/>"
                 f"<text x='{x0 - 6}' y='{y + 4:.1f}' font-size='11' text-anchor='end'>{p}%</text>")
    for i, c in enumerate(conds):
        cx = x0 + gw * i + gw / 2
        for j, (instr, color) in enumerate((("generic", "var(--g)"), ("typed", "var(--t)"))):
            v = rec.get(f"{c}/{instr}")
            if not v or not v[1]:
                continue
            bh = h * v[0] / v[1]
            bx = cx - bw - 1 if j == 0 else cx + 1
            s.append(f"<rect x='{bx:.1f}' y='{y0 + h - bh:.1f}' width='{bw:.1f}' height='{bh:.1f}' rx='3' "
                     f"fill='{color}'><title>{c} / {instr}: {_pct(v)}</title></rect>"
                     f"<text x='{bx + bw / 2:.1f}' y='{y0 + h - bh - 6:.1f}' font-size='11' "
                     f"text-anchor='middle'>{v[0]}/{v[1]}</text>")
        s.append(f"<text x='{cx:.1f}' y='{y0 + h + 22}' font-size='12' text-anchor='middle'>"
                 f"{html.escape(COND_NAMES[c])}</text>")
    s.append("</svg>")
    return "".join(s)


def _table(head: list[str], rows: list[list[Any]], numeric_from: int = 1) -> str:
    def cls(i: int) -> str:
        return "n" if i >= numeric_from else ""
    th = "".join(f"<th class='{cls(i)}'>{html.escape(h)}</th>" for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(f"<td class='{cls(i)}'>{html.escape(str(c))}</td>" for i, c in enumerate(r))
                   + "</tr>" for r in rows)
    return f"<div class='wrap'><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>"


def render_html(summary: dict[str, Any], description: str = "") -> str:
    c = summary["counts"]
    tiles = [("Cases", c["cases"]), ("Texts written", c["texts"]), ("Audits", c["audits"]),
             ("Trap opportunities", c["trap_opportunities"]), ("Writer errors", c["writer_errors"]),
             ("Control cases", c["control_cases"])]
    parts = [f"<main><h1>geo-eval report: {html.escape(summary['study'])}</h1>",
             f"<p class='sub'>{html.escape(description)}</p>" if description else "",
             "<div class='tiles'>" + "".join(f"<div class='tile'><b>{v}</b><span>{html.escape(k)}</span></div>"
                                             for k, v in tiles) + "</div>"]

    warn = []
    if c["unresolved_check_labels"]:
        warn.append(f"{c['unresolved_check_labels']} writer labels are still 'check' (not counted as errors).")
    if c["catch_pairs_pending_review"]:
        warn.append(f"{c['catch_pairs_pending_review']} catch decisions have no rule and no human decision "
                    f"(counted as not caught).")
    auto = c["label_sources"].get("auto", 0)
    if auto:
        warn.append(f"{auto} of {c['trap_opportunities']} writer labels are automatic proposals, not human-reviewed.")
    if warn:
        parts.append("<p class='note'>⚠ " + " ".join(html.escape(w) for w in warn) + "</p>")

    parts.append("<h2>Recall by review condition</h2><p class='note'>Share of writer errors that the reviewer "
                 "reported with the matching type.</p><p class='legend'><span><i class='sw' style='background:"
                 "var(--g)'></i>Generic instruction</span><span><i class='sw' style='background:var(--t)'></i>"
                 "Typed instruction</span></p>" + _bars(summary))
    rec = summary["recall"]
    conds = sorted({k.split("/")[0] for k in rec})
    parts.append(_table(["Condition", "Generic", "Typed"],
                        [[COND_NAMES[x], _pct(rec.get(f"{x}/generic")), _pct(rec.get(f"{x}/typed"))] for x in conds]))

    cats = sorted({k.split("/", 1)[1] for k in summary["recall_by_category"]})
    if cats:
        parts.append("<h2>Recall by error category</h2><p class='note'>Both instructions pooled.</p>")
        parts.append(_table(["Category"] + conds,
                            [[cat_title(ct)] + [_pct(summary["recall_by_category"].get(f"{x}/{ct}")) for x in conds]
                             for ct in cats]))

    rows = []
    for r in model_rows(summary):
        rows.append([r["model"], f"{r['writer_errors']}/{r['trap_opportunities']}",
                     _num(r["writer_faithfulness"], "{:.0%}"), f"{r['catches']}/{r['catch_opportunities']}",
                     _num(r["recall"], "{:.0%}"), _num(r["control_issues_mean"]), r["parse_failures"],
                     f"{r['prompt_tokens']:,} / {r['completion_tokens']:,}", _num(r["cost_usd"], "${:.4f}"),
                     _num(r["latency_mean_s_auditor"], "{:.2f}s")])
    parts.append("<h2>Per-model metrics</h2>")
    parts.append(_table(["Model", "Writer errors", "Faithfulness", "Catches", "Recall", "Control issues",
                         "Parse fails", "Tokens in / out", "Cost", "Audit latency"], rows))
    parts.append("<p class='note'>Faithfulness = 1 − writer error rate on trap opportunities. Recall pools all "
                 "conditions the model audited in. Cost is shown only when prices are set in the config; latency "
                 "only for calls that recorded it.</p>")

    ctrl = summary["control_issues_mean"]
    if ctrl:
        parts.append("<h2>False alarms on control cases</h2><p class='note'>Mean issues reported on texts "
                     "from cases with no traps.</p>")
        parts.append(_table(["Condition", "Generic", "Typed"],
                            [[COND_NAMES[x], _num(ctrl.get(f"{x}/generic")), _num(ctrl.get(f"{x}/typed"))]
                             for x in sorted({k.split('/')[0] for k in ctrl})]))

    for name, d in summary["flags"].items():
        parts.append(f"<h2>Flag: {html.escape(name)}</h2>")
        parts.append(_table(["Group", "Flagged"], [[k, _pct(v)] for k, v in d.items()]))

    parts.append(f"<p class='note' style='margin-top:40px'>Generated by geo-eval {__version__}. "
                 "Small samples: read differences of one or two catches with care.</p></main>")
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>geo-eval · {html.escape(summary['study'])}"
            f"</title><style>{CSS}</style></head><body>{''.join(parts)}</body></html>\n")


def write_html(summary: dict[str, Any], out: pathlib.Path, description: str = "") -> list[pathlib.Path]:
    p = out / "report.html"
    p.write_text(render_html(summary, description), encoding="utf-8")
    return [p]


def write_reports(summary: dict[str, Any], out: pathlib.Path, formats: list[str],
                  description: str = "") -> list[pathlib.Path]:
    out.mkdir(parents=True, exist_ok=True)
    written: list[pathlib.Path] = []
    for f in formats:
        if f == "json":
            written += write_json(summary, out)
        elif f == "csv":
            written += write_csv(summary, out)
        elif f == "html":
            written += write_html(summary, out, description)
        else:
            raise ValueError(f"unknown report format {f!r} (one of {FORMATS})")
    return written

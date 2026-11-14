"""Figures for the report (standard library only; writes SVG to results/figures/).

fig1_recall.svg        recall by audit condition x instruction (all 13 writer errors)
fig2_recall_author.svg same, split by who wrote the error (DeepSeek vs Claude+GPT)
Source of truth: results/catches_review.csv (kemal column = hand-approved catch decisions).
"""
import csv, pathlib
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "results/figures"
OUT.mkdir(parents=True, exist_ok=True)

COLORS = {"generic": "#2a78d6", "typed": "#eb6834"}   # validated: CVD dE 24.7, normal dE 33.6
LABELS = {"generic": "Generic instruction", "typed": "Typed instruction"}
CONDS = [("A", "Same session"), ("B", "Fresh session,", "same model"), ("C", "Other model")]
INK, MUTED, GRID, BG = "#1f1f1e", "#6b6a64", "#e4e3de", "#fcfcfb"
FONT = "font-family='Helvetica, Arial, sans-serif'"

rows = list(csv.DictReader((ROOT / "results/catches_review.csv").open()))
tally = defaultdict(lambda: [0, 0])  # (group, cond, instr) -> [caught, total]
for r in rows:
    _, author, _, cond, _, instr = r["audit_id"].split("__")
    caught = int(r["kemal"] or r["auto_caught"])
    for g in ("all", "deepseek" if "deepseek" in author else "claude+gpt"):
        tally[(g, cond, instr)][0] += caught
        tally[(g, cond, instr)][1] += 1


def bar(x, y, w, h):
    """Bar with 4px rounded top, square base on the baseline."""
    r = min(4, h, w / 2)
    return (f"M{x:.1f},{y + h:.1f} L{x:.1f},{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
            f"L{x + w - r:.1f},{y:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} L{x + w:.1f},{y + h:.1f} Z")


def panel(group, x0, y0, w, h, title=None, yaxis=True):
    s = []
    if title:
        s.append(f"<text x='{x0}' y='{y0 - 14}' {FONT} font-size='13' font-weight='600' fill='{INK}'>{title}</text>")
    for p in (0, 25, 50, 75, 100):
        y = y0 + h - h * p / 100
        s.append(f"<line x1='{x0}' x2='{x0 + w}' y1='{y:.1f}' y2='{y:.1f}' stroke='{GRID}' stroke-width='1'/>")
        if yaxis:
            s.append(f"<text x='{x0 - 8}' y='{y + 4:.1f}' {FONT} font-size='11' fill='{MUTED}' text-anchor='end'>{p}%</text>")
    gw = w / 3
    bw = min(44, gw * 0.3)
    for i, cond in enumerate(CONDS):
        cx = x0 + gw * i + gw / 2
        for j, instr in enumerate(("generic", "typed")):
            c, n = tally[(group, cond[0], instr)]
            bh = h * c / n
            bx = cx - bw - 1 if j == 0 else cx + 1          # 2px gap between the pair
            s.append(f"<path d='{bar(bx, y0 + h - bh, bw, bh)}' fill='{COLORS[instr]}'>"
                     f"<title>{cond[0]} / {LABELS[instr]}: {c}/{n} ({100 * c / n:.0f}%)</title></path>")
            s.append(f"<text x='{bx + bw / 2:.1f}' y='{y0 + h - bh - 6:.1f}' {FONT} font-size='11' fill='{INK}' "
                     f"text-anchor='middle'>{c}/{n}</text>")
        for k, line in enumerate((f"{cond[0]}: {cond[1]}",) + cond[2:]):
            s.append(f"<text x='{cx:.1f}' y='{y0 + h + 18 + 14 * k}' {FONT} font-size='12' fill='{INK}' "
                     f"text-anchor='middle'>{line}</text>")
    s.append(f"<line x1='{x0}' x2='{x0 + w}' y1='{y0 + h}' y2='{y0 + h}' stroke='{MUTED}' stroke-width='1'/>")
    return s


def legend(x, y):
    s = []
    for instr in ("generic", "typed"):
        s.append(f"<rect x='{x}' y='{y - 10}' width='12' height='12' rx='2' fill='{COLORS[instr]}'/>")
        s.append(f"<text x='{x + 18}' y='{y}' {FONT} font-size='12' fill='{INK}'>{LABELS[instr]}</text>")
        x += 170
    return s


def svg(width, height, title, subtitle, body):
    head = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}' viewBox='0 0 {width} {height}'>",
            f"<rect width='100%' height='100%' fill='{BG}'/>",
            f"<text x='24' y='30' {FONT} font-size='16' font-weight='700' fill='{INK}'>{title}</text>",
            f"<text x='24' y='50' {FONT} font-size='12' fill='{MUTED}'>{subtitle}</text>"]
    return "\n".join(head + body + ["</svg>"])


(OUT / "fig1_recall.svg").write_text(svg(
    640, 380, "Share of writer errors caught, by audit condition",
    "13 hand-labelled writer errors; type-matched catches. C has 2 auditors per text (n = 26).",
    legend(70, 80) + panel("all", 70, 110, 540, 200)))

(OUT / "fig2_recall_author.svg").write_text(svg(
    880, 400, "Split by who wrote the error",
    "DeepSeek errors were mostly price conflicts; Claude and GPT errors were mostly internal-info leaks.",
    legend(70, 80) + panel("deepseek", 70, 130, 360, 200, "Errors written by DeepSeek (7)")
    + panel("claude+gpt", 500, 130, 360, 200, "Errors written by Claude or GPT (6)", yaxis=False)))

for k in sorted(tally):
    print(k, tally[k])
print("wrote", sorted(p.name for p in OUT.glob("*.svg")))

"""docs/img/rco-vs-grep-tokens.svg, drawn from the table in a docs/baseline vs-grep report.

Usage: python docs/img/vs_grep_chart.py docs/baseline/rel019-30d1562-vs-grep.md docs/img/rco-vs-grep-tokens.svg
Every bar is a number copied from the report's table: rco tok and grep tok, log scale.
"""
import math
import re
import sys
from html import escape


def _cells(line: str):
    """Split a table row on |, keeping an escaped \\| inside a cell."""
    return [c.replace("\0", "|") for c in line.strip().strip("|").replace("\\|", "\0").split("|")]


def rows(report: str):
    out = []
    table = report.split("## Table", 1)[1].split("\n## ", 1)[0]
    for line in table.splitlines():
        cells = [c.strip() for c in _cells(line)]
        if len(cells) < 9 or not cells[0].startswith("`"):
            continue
        rco, grep = (c.replace(",", "") for c in (cells[3], cells[6]))
        if not (rco.isdigit() and grep.isdigit()):
            continue
        name = re.sub(r"\s*\(old [^)]*\)|\s*\(current\)", "", cells[0].strip("`"))
        name = name.replace("`", "") + (" (current PRs)" if "(current)" in cells[0] else "")
        out.append((name, int(rco), int(grep)))
    return out


def svg(data, sha: str) -> str:
    label_w, bar_w, row_h, top = 300, 520, 26, 54
    vmax = max(max(r, g) for _, r, g in data)
    decades = math.ceil(math.log10(vmax))

    def x(v):
        return label_w + bar_w * (math.log10(max(v, 1)) / decades)

    h = top + row_h * len(data) + 40
    w = label_w + bar_w + 90
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="sans-serif" font-size="12">',
         f'<rect width="{w}" height="{h}" fill="white"/>',
         f'<text x="10" y="20" font-size="12" font-weight="bold">Output size per command, not task cost: tokens printed, rco vs grep (log scale, tiktoken cl100k_base, release/0.1.9 {escape(sha)})</text>',
         f'<rect x="10" y="30" width="12" height="10" fill="#2b6cb0"/><text x="26" y="39">rco</text>',
         f'<rect x="70" y="30" width="12" height="10" fill="#dd6b20"/><text x="86" y="39">grep / git / ctags</text>',
         f'<text x="210" y="39" fill="#555">fewer is better only where both answered; the report\'s table says which did</text>']
    for d in range(decades + 1):
        gx = label_w + bar_w * d / decades
        p.append(f'<line x1="{gx:.1f}" y1="{top - 4}" x2="{gx:.1f}" y2="{h - 34}" stroke="#ddd"/>')
        p.append(f'<text x="{gx:.1f}" y="{h - 20}" text-anchor="middle">{10 ** d:,}</text>')
    for i, (name, r, g) in enumerate(data):
        y = top + i * row_h
        p.append(f'<text x="{label_w - 6}" y="{y + 15}" text-anchor="end">{escape(name)}</text>')
        for off, v, col in ((2, r, "#2b6cb0"), (12, g, "#dd6b20")):
            bw = max(x(v) - label_w, 1)
            p.append(f'<rect x="{label_w}" y="{y + off}" width="{bw:.1f}" height="9" fill="{col}"/>')
            p.append(f'<text x="{label_w + bw + 4:.1f}" y="{y + off + 8}" font-size="10">{v:,}</text>')
    p.append("</svg>")
    return "\n".join(p) + "\n"


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    text = open(src, encoding="utf-8").read()
    sha = re.search(r"`([0-9a-f]{12})`", text).group(1)
    open(dst, "w", encoding="utf-8").write(svg(rows(text), sha))

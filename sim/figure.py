"""Deterministic, dependency-free SVG from checked simulator outputs."""


def render(results):
    pair, align = results[1], results[2]
    blue, red, ink, muted = "#006b70", "#b64423", "#102d40", "#475d6d"
    base, scale = 285, 135 / 32000
    left, right = 96, 551
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="960" height="410" viewBox="0 0 960 410" role="img" aria-labelledby="title desc">',
             '<title id="title">Two ways to decimate after a dropped ADC sample</title>',
             '<desc id="desc">Signed outputs after a gap, mixed-stream losses and dropped IDs for two second-stall positions.</desc>',
             '<rect width="960" height="410" rx="16" fill="#f6f9fa"/>',
             '<g font-family="Segoe UI,Arial,sans-serif">']

    def text(x, y, s, size=16, fill=ink, weight=400, anchor="start"):
        parts.append(f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" '
                     f'font-weight="{weight}" text-anchor="{anchor}">{s}</text>')

    def line(x1, y1, x2, y2, color="#ccdade", width=1):
        parts.append(f'<path d="M{x1} {y1} L{x2} {y2}" stroke="{color}" stroke-width="{width}"/>')

    def xpos(n):
        return left + (right - left) * (n - 7) / 39

    text(30, 38, "After a missing sample", 26, ink, 700)
    text(30, 65, "Five stalled clocks, then 40 zero inputs", 17, muted)
    for group, name, x, color in ((pair, "Pair", 32, red), (align, "Align", 282, blue)):
        peak = group["gap"]["peak"]
        text(x, 108, f"{name}   {peak:,} peak", 21, color, 700)
        data = [(n, v) for _, n, v, _ in group["gap"]["ledger"] if n > 6]
        group_path = " ".join(f"{xpos(n):.2f},{base-scale*v:.2f}" for n, v in data)
        if group is pair:
            for v in (0, 16000, 32000):
                y = base - v * scale
                line(left, y, right, y)
                text(80, y+5, f"{v:,}", 15, muted, anchor="end")
            for n in (7, 16, 26, 36, 46):
                text(xpos(n), 327, n, 15, muted, anchor="middle")
        parts.append(f'<polyline points="{group_path}" fill="none" stroke="{color}" stroke-width="3"/>')
        for n, v in data:
            parts.append(f'<circle cx="{xpos(n):.2f}" cy="{base-scale*v:.2f}" r="3.4" fill="{color}"/>')
    text(324, 354, "Source index at output", 16, muted, anchor="middle")
    text(31, 389, "Signed output codes. Dots mark delivered samples.", 16, muted)
    line(585, 25, 585, 385)
    text(615, 39, "Mixed traffic", 23, ink, 700)
    text(615, 67, f'Dropped out of {pair["mixed"]["ticks"]:,} arrivals', 17, muted)
    for row, group, label, color in ((0, pair, "Pair", red), (1, align, "Align", blue)):
        y = 108 + 40*row
        count = group["mixed"]["drops"]
        text(615, y, label, 17, color, 700)
        line(681, y-6, 681+count, y-6, color, 14)
        text(927, y, count, 19, ink, 700, "end")
    line(615, 179, 929, 179)
    text(615, 217, "One more stalled clock", 21, ink, 700)
    text(615, 246, "Dropped source indices", 16, muted)
    for x, s, color in ((615,"Stall at",muted),(740,"Pair",red),(844,"Align",blue)):
        text(x, 285, s, 17, color, 700)
    for i, n in enumerate((12, 13)):
        y = 325 + i*42
        line(615, y-26, 927, y-26)
        text(615, y, n, 18, ink)
        for x, group in ((740, pair), (844, align)):
            ids = group[f"retry{n}"]["lost"]
            text(x, y, ", ".join(map(str, ids)), 18, ink, 700 if len(ids) > 1 else 400)
    parts.append("</g></svg>")
    return "\n".join(parts) + "\n"

#!/usr/bin/env python3
"""Draw a user's GitHub contribution grid with a spear sweeping along each row (light and dark SVG).

    python3 scripts/contrib_spear.py <user> <out_dir>

With GITHUB_TOKEN set (the GitHub Action) it reads the contribution calendar from the GraphQL API; without one
(a local preview) it reads the public calendar page. Writes spear-grid.svg and spear-grid-dark.svg.
The spear goes down the rows and back up, left to right, then right to left, and so on; each square with
contributions pops each time the spear's tip passes it. Standard library only.
"""

import json
import os
import re
import sys
import urllib.request
from html import unescape

CELL, GAP, PAD, CAPTION = 11, 3, 6, 22
PITCH = CELL + GAP
ROW_S = 2.4            # seconds per row
PAUSE_S = 1.6          # pause after the last row
SCALE = 0.42           # spear size (the art below is about 290 x 30)
TIP, TAIL = 156, -134  # tip and tail of the art, in its own units
LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
THEMES = {
    "spear-grid.svg": {"cells": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"], "text": "#57606a",
                       "edge": "#8c959f"},
    "spear-grid-dark.svg": {"cells": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"], "text": "#8b949e",
                            "edge": "#5a5a5a"},
}


def from_api(user, token):
    q = """query($login:String!){user(login:$login){contributionsCollection{contributionCalendar{
      totalContributions weeks{contributionDays{date weekday contributionCount contributionLevel}}}}}}"""
    req = urllib.request.Request("https://api.github.com/graphql", method="POST",
                                 data=json.dumps({"query": q, "variables": {"login": user}}).encode(),
                                 headers={"Authorization": f"bearer {token}", "User-Agent": "contrib-spear"})
    cal = json.load(urllib.request.urlopen(req, timeout=30))["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(d["weekday"], LEVELS[d["contributionLevel"]], d["contributionCount"]) for d in w["contributionDays"]]
             for w in cal["weeks"]]
    return weeks, cal["totalContributions"]


def from_page(user):
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions", headers={"User-Agent": "contrib-spear"})
    html = urllib.request.urlopen(req, timeout=30).read().decode()
    cells = {}
    for td in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", html):
        m = re.search(r'id="contribution-day-component-(\d+)-(\d+)"', td)
        lv = re.search(r'data-level="(\d)"', td)
        if m and lv:
            cells[(int(m.group(2)), int(m.group(1)))] = int(lv.group(1))
    n = max(w for w, _ in cells) + 1
    weeks = [[(d, cells[(w, d)], None) for d in range(7) if (w, d) in cells] for w in range(n)]
    total = re.search(r"([\d,]+)\s+contributions?\s+in the last year", unescape(html))
    return weeks, int(total.group(1).replace(",", "")) if total else sum(1 for w in weeks for c in w if c[1])


def spear_art(edge):
    return f"""<g id="art">
  <rect x="-128" y="-4" width="192" height="8" rx="4" fill="url(#shaft)" stroke="{edge}" stroke-width=".8"/>
  <rect x="-134" y="-5" width="10" height="10" rx="3" fill="url(#metal)"/>
  <path d="M58 -5.5 H80 L84 -3.5 V3.5 L80 5.5 H58 Z" fill="url(#metal)"/>
  <path d="M64 -5.5 V5.5 M70 -5.5 V5.5" stroke="#2b2d31" stroke-width="1.2"/>
  <path d="M82 0 C96 -15 124 -14 156 0 C124 14 96 15 82 0 Z" fill="url(#blade)" stroke="#5e6268" stroke-width=".8"/>
  <path d="M86 0 H152" stroke="#ffffff" stroke-opacity=".75" stroke-width="1"/>
</g>"""


def render(weeks, total, theme):
    cols = len(weeks)
    width = PAD * 2 + cols * PITCH - GAP
    grid_h = 7 * PITCH - GAP
    height = PAD * 2 + grid_h + CAPTION
    # down the rows and back up (0..6, then 5..1), alternating direction each pass, so it never jumps far
    passes = list(range(7)) + list(range(5, 0, -1))
    cycle = len(passes) * ROW_S + PAUSE_S
    tip, tail = TIP * SCALE, -TAIL * SCALE
    frames, sweeps = [], {}
    for k, r in enumerate(passes):
        y = PAD + r * PITCH + CELL / 2
        right = k % 2 == 0
        # start and end with the whole spear outside the picture, so the move to the next row isn't seen
        x0, x1 = (-tip - 4, width + tail + 4) if right else (width + tip + 4, -tail - 4)
        t0, t1 = k * ROW_S, (k + 1) * ROW_S
        sx = SCALE if right else -SCALE
        frames.append((t0, x0, y, sx))
        frames.append((t1 - 0.001, x1, y, sx))
        sweeps.setdefault(r, []).append((x0, x1, t0, t1, right))
    frames.append((cycle, frames[0][1], frames[0][2], frames[0][3]))
    kf = "\n".join(f"  {t / cycle * 100:.3f}% {{ transform: translate({x:.1f}px, {y:.1f}px) scale({sx}, {SCALE}); }}"
                   for t, x, y, sx in frames)

    cells, pulses = [], {}
    for c, week in enumerate(weeks):
        for d, level, count in week:
            x, y = PAD + c * PITCH, PAD + d * PITCH
            style = ""
            if level:
                cx = x + CELL / 2
                times = []
                for x0, x1, t0, t1, right in sweeps[d]:   # when the spear's tip reaches this square, on each pass
                    tip0, tip1 = x0 + (tip if right else -tip), x1 + (tip if right else -tip)
                    times.append(t0 + (cx - tip0) / (tip1 - tip0) * (t1 - t0))
                times.sort()
                # one animation per square, starting at its first pass, with a pop at each later pass
                key = tuple(round((t - times[0]) / cycle * 100, 1) for t in times)
                name = pulses.setdefault(key, f"hit{len(pulses)}")
                style = f' class="hit" style="animation-name:{name};animation-delay:{times[0]:.2f}s"'
            title = f"<title>{count} contributions</title>" if count is not None else ""
            cells.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" '
                         f'fill="{theme["cells"][level]}"{style}>{title}</rect>' if title else
                         f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="2" fill="{theme["cells"][level]}"{style}/>')

    def pop_keyframes(name, starts):
        stops = {0.0: 1, 100.0: 1}
        for p in starts:
            stops.setdefault(p, 1)
            stops[min(p + 1.2, 99.0)] = 1.45
            stops.setdefault(min(p + 3, 99.5), 1)
        return f"@keyframes {name} {{ " + " ".join(f"{p:.1f}% {{ transform: scale({v}); }}" for p, v in sorted(stops.items())) + " }"
    pop_css = "\n".join(pop_keyframes(n, k) for k, n in pulses.items())

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{total} contributions in the last year, with a spear sweeping along each row">
<title>{total} contributions in the last year</title>
<defs>
  <linearGradient id="blade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset=".45" stop-color="#d4d6da"/><stop offset=".55" stop-color="#9ea2a8"/><stop offset="1" stop-color="#6c7077"/></linearGradient>
  <linearGradient id="metal" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8a8e94"/><stop offset="1" stop-color="#3b3e43"/></linearGradient>
  <linearGradient id="shaft" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3a3a"/><stop offset=".35" stop-color="#141414"/><stop offset="1" stop-color="#050505"/></linearGradient>
</defs>
<style>
.spear {{ animation: sweep {cycle:.1f}s linear infinite; }}
@keyframes sweep {{
{kf}
}}
.hit {{ transform-box: fill-box; transform-origin: center; animation-duration: {cycle:.1f}s; animation-timing-function: linear; animation-iteration-count: infinite; }}
{pop_css}
@media (prefers-reduced-motion: reduce) {{ .spear, .hit {{ animation: none; }} .spear {{ transform: translate({width / 2:.0f}px, {PAD + 3 * PITCH + CELL / 2:.1f}px) scale({SCALE}); }} }}
</style>
{chr(10).join(cells)}
<g class="spear">{spear_art(theme["edge"])}</g>
<text x="{PAD}" y="{height - 6}" font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif" font-size="12" fill="{theme["text"]}">{total} contributions in the last year</text>
</svg>
"""


def main():
    user, out = sys.argv[1], sys.argv[2]
    token = os.environ.get("GITHUB_TOKEN")
    weeks, total = from_api(user, token) if token else from_page(user)
    os.makedirs(out, exist_ok=True)
    for name, theme in THEMES.items():
        with open(os.path.join(out, name), "w") as f:
            f.write(render(weeks, total, theme))
    print(f"{total} contributions, {len(weeks)} weeks -> {out}")


if __name__ == "__main__":
    main()

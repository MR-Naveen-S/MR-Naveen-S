"""Generate a cosmic 3D architectural skyline SVG aligned to the GitHub contribution grid.

Animation sequence (15s loop):
1. Flat 2D GitHub-style grid displays "HELLO" in glowing cosmic pixels
2. Collapses into the original flat 2D GitHub contribution grid
3. The grid tilts backward onto the horizontal land axis and obsidian-glass
   cosmic skyscrapers elevate from each cell by commit count, with lit windows,
   cast shadows, beacons, a reflective floor and a shooting-star sky.

Usage:
    python generate_cosmic_skyline.py                 # live data (GITHUB_USERNAME / GITHUB_TOKEN)
    python generate_cosmic_skyline.py --demo          # synthetic data, no network
    python generate_cosmic_skyline.py --demo --snapshot out.svg   # static "city" frame for previews
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import random
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "MR-Naveen-S")
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "cosmic-skyline.svg"

SANS = "'Segoe UI', 'Inter', system-ui, -apple-system, sans-serif"
MONO = "'JetBrains Mono', 'Consolas', 'SFMono-Regular', monospace"

HELLO_FONT: dict[str, list[str]] = {
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
}

# Per-tier palette: (front gradient, side gradient, top face, edge highlight)
TIERS = {
    1: ("url(#t1Front)", "url(#t1Side)", "#38bdf8", "#38bdf8"),
    2: ("url(#t2Front)", "url(#t2Side)", "#60a5fa", "#60a5fa"),
    3: ("url(#t3Front)", "url(#t3Side)", "#a5b4fc", "#818cf8"),
    4: ("url(#t4Front)", "url(#t4Side)", "#e9d5ff", "#c4b5fd"),
}


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def build_hello_cells(start_col: int = 10) -> set[tuple[int, int]]:
    """Return (col, row) coordinates that spell HELLO on the 53x7 grid."""
    cells: set[tuple[int, int]] = set()
    col_offset = start_col
    for ch in "HELLO":
        for r, line in enumerate(HELLO_FONT[ch]):
            for c, bit in enumerate(line):
                if bit == "1":
                    cells.add((col_offset + c, r))
        col_offset += 7
    return cells


@dataclass(frozen=True)
class ContributionDay:
    """Single day in the 53x7 GitHub contribution calendar."""

    date: str
    col: int
    row: int
    count: int
    level: int


def fetch_via_graphql(username: str, token: str) -> tuple[int, list[ContributionDay]] | None:
    """Fetch exact contribution calendar via GitHub GraphQL API when a token is available."""
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    level_map = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "cosmic-skyline-generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        total = int(cal["totalContributions"])
        days: list[ContributionDay] = []
        for col, week in enumerate(cal["weeks"]):
            for row, item in enumerate(week["contributionDays"]):
                days.append(
                    ContributionDay(
                        date=item["date"],
                        col=col,
                        row=row,
                        count=int(item["contributionCount"]),
                        level=level_map.get(item["contributionLevel"], 0),
                    )
                )
        return total, days
    except Exception as exc:
        print(f"GraphQL fetch failed ({exc}), falling back to public contributions page.")
        return None


def fetch_via_public_page(username: str) -> tuple[int, list[ContributionDay]]:
    """Fetch contribution calendar from GitHub's public contributions endpoint."""
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8")

    total_match = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    total = int(total_match.group(1).replace(",", "")) if total_match else 0

    tooltip_counts: dict[str, int] = {}
    for elem_id, tip_text in re.findall(
        r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]+)</tool-tip>', html
    ):
        m = re.match(r"(\d+)\s+contributions?\s+on", tip_text.strip())
        tooltip_counts[elem_id] = int(m.group(1)) if m else 0

    days: list[ContributionDay] = []
    td_pattern = re.compile(
        r'<td[^>]*data-date="([^"]+)"[^>]*id="contribution-day-component-(\d+)-(\d+)"[^>]*data-level="(\d+)"[^>]*>'
    )
    for date_str, row_str, col_str, level_str in td_pattern.findall(html):
        elem_id = f"contribution-day-component-{row_str}-{col_str}"
        level = int(level_str)
        count = tooltip_counts.get(elem_id, level)
        days.append(
            ContributionDay(
                date=date_str,
                col=int(col_str),
                row=int(row_str),
                count=count,
                level=level,
            )
        )

    if not days:
        raise RuntimeError(f"Could not parse any contribution cells for {username}")

    if total == 0:
        total = sum(d.count for d in days)

    return total, days


def build_demo_days(seed: int = 7) -> tuple[int, list[ContributionDay]]:
    """Synthetic calendar so the generator can be previewed offline."""
    rng = random.Random(seed)
    today = dt.date.today()
    start = today - dt.timedelta(days=today.weekday() + 1 + 52 * 7)  # a Sunday
    days: list[ContributionDay] = []
    for col in range(53):
        for row in range(7):
            date = start + dt.timedelta(days=col * 7 + row)
            if date > today:
                continue
            busy = 0.35 + 0.45 * math.sin(col / 6.0) ** 2
            roll = rng.random()
            if roll > busy + (0.12 if row in (0, 6) else 0.28):
                count = 0
            else:
                count = int(rng.paretovariate(1.6)) + rng.randint(0, 3)
                count = min(count, 38)
            level = 0 if count == 0 else 1 if count < 3 else 2 if count < 5 else 3 if count < 8 else 4
            days.append(ContributionDay(date.isoformat(), col, row, count, level))
    return sum(d.count for d in days), days


def compute_stats(days: list[ContributionDay]) -> tuple[int, int, str, int]:
    """Return (active_days, max_count, max_date, longest_streak)."""
    ordered = sorted(days, key=lambda d: d.date)
    active_days = sum(1 for d in ordered if d.count > 0)
    best = max(ordered, key=lambda d: d.count)
    longest = 0
    current = 0
    for d in ordered:
        if d.count > 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return active_days, best.count, best.date, longest


# --------------------------------------------------------------------------- #
# Geometry helpers
# --------------------------------------------------------------------------- #
def skyscraper_height(count: int, max_count: int) -> float:
    """Map contribution count monotonically to tower height in pixels."""
    if count <= 0:
        return 0.0
    max_h = 188.0
    min_h = 24.0
    if max_count <= 1:
        return 56.0
    if max_count <= 12:
        return min_h + (count / max_count) * (max_h - min_h)
    linear_part = count / max_count
    log_part = math.log1p(count) / math.log1p(max_count)
    return min_h + (0.45 * linear_part + 0.55 * log_part) * (max_h - min_h)


def tier_of(d: ContributionDay) -> int:
    if d.level >= 4 or d.count >= 8:
        return 4
    if d.level == 3 or d.count >= 5:
        return 3
    if d.level == 2 or d.count >= 3:
        return 2
    return 1


def github_tile_color(level: int, count: int) -> str:
    """Original GitHub dark-mode contribution green palette."""
    if count <= 0:
        return "#161b22"
    if level >= 4 or count >= 8:
        return "#39d353"
    if level == 3 or count >= 5:
        return "#26a641"
    if level == 2 or count >= 3:
        return "#006d32"
    return "#0e4429"


def fmt_pts(pts: list[tuple[float, float]]) -> str:
    return " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)


# --------------------------------------------------------------------------- #
# Towers
# --------------------------------------------------------------------------- #
def draw_prism(
    x0: float,
    w: float,
    y_bot: float,
    h_left: float,
    h_right: float,
    dx: float,
    dy: float,
    front_fill: str,
    side_fill: str,
    top_fill: str,
    edge_color: str,
) -> str:
    """Draw a 3D glass prism with sheen, rim light and crisp edges."""
    yl = y_bot - h_left
    yr = y_bot - h_right
    p_front = [(x0, yl), (x0 + w, yr), (x0 + w, y_bot), (x0, y_bot)]
    p_side = [(x0 + w, yr), (x0 + w + dx, yr + dy), (x0 + w + dx, y_bot + dy), (x0 + w, y_bot)]
    p_top = [(x0, yl), (x0 + dx, yl + dy), (x0 + w + dx, yr + dy), (x0 + w, yr)]
    front_pts = fmt_pts(p_front)
    return (
        f'<polygon points="{fmt_pts(p_side)}" fill="{side_fill}" stroke="#020510" stroke-width="0.4"/>'
        f'<polygon points="{front_pts}" fill="{front_fill}" stroke="#020510" stroke-width="0.4"/>'
        f'<polygon points="{front_pts}" fill="url(#sheen)"/>'
        f'<polygon points="{fmt_pts(p_top)}" fill="{top_fill}" stroke="{edge_color}" stroke-opacity="0.75" stroke-width="0.5"/>'
        f'<line x1="{x0:.1f}" y1="{yl:.1f}" x2="{x0:.1f}" y2="{y_bot:.1f}" stroke="{edge_color}" stroke-opacity="0.35" stroke-width="0.6"/>'
        f'<line x1="{x0 + w:.1f}" y1="{yr:.1f}" x2="{x0 + w:.1f}" y2="{y_bot:.1f}" stroke="#e0f2fe" stroke-opacity="0.28" stroke-width="0.5"/>'
    )


def lit_windows(
    rng: random.Random, x0: float, w: float, y_bot: float, h: float, density: float = 0.58
) -> tuple[str, str]:
    """Return (cool_path_d, warm_path_d): scattered lit office windows on a facade."""
    if h < 14.0 or w < 6.0:
        return "", ""
    step = 6.2
    floors = int((h - 5.0) // step)
    cols = max(2, int((w - 3.0) // 3.6))
    cell = (w - 3.0) / cols
    cool: list[str] = []
    warm: list[str] = []
    for fl in range(1, floors + 1):
        wy = y_bot - fl * step + 1.0
        for c in range(cols):
            roll = rng.random()
            if roll > density:
                continue
            wx = x0 + 1.5 + c * cell + cell * 0.18
            seg = f"M{wx:.1f} {wy:.1f}h{cell * 0.64:.1f}"
            (warm if roll < density * 0.2 else cool).append(seg)
    return "".join(cool), "".join(warm)


def build_architectural_tower(
    d: ContributionDay, h: float, cell_w: float, dx: float, dy: float
) -> str:
    """Build a sleek obsidian-glass & starlight skyscraper anchored at (0, 0)."""
    rng = random.Random(d.date)
    tier = tier_of(d)
    front, side, top, edge = TIERS[tier]
    cool_d: list[str] = []
    warm_d: list[str] = []

    def add_windows(x0: float, w: float, y_bot: float, hh: float, dens: float = 0.58) -> None:
        c, wm = lit_windows(rng, x0, w, y_bot, hh, dens)
        cool_d.append(c)
        warm_d.append(wm)

    parts: list[str] = [f"<title>{d.date}: {d.count} contribution{'s' if d.count != 1 else ''}</title>"]

    # Glowing base plinth on the land cell
    plinth = [(-1.5, 1.0), (dx - 1.5, dy - 0.5), (cell_w + dx + 1.5, dy - 0.5), (cell_w + 1.5, 1.0)]
    parts.append(f'<polygon points="{fmt_pts(plinth)}" fill="{edge}" fill-opacity="0.22"/>')

    tail = ""
    if tier == 4:
        # Supertall stepped citadel with a starlight crown and magenta beacon
        h1, h2, h3 = h * 0.36, h * 0.74, h
        parts.append(draw_prism(0.0, cell_w, 0.0, h1, h1, dx, dy, front, side, "#a5b4fc", edge))
        add_windows(0.0, cell_w, 0.0, h1, 0.62)
        parts.append(
            draw_prism(1.6, cell_w - 3.2, -h1, h2 - h1, h2 - h1, dx * 0.85, dy * 0.85, front, side, "#c4b5fd", edge)
        )
        add_windows(1.6, cell_w - 3.2, -h1, h2 - h1, 0.66)
        parts.append(
            draw_prism(3.4, cell_w - 6.8, -h2, h3 - h2, h3 - h2 + 4.5, dx * 0.7, dy * 0.7,
                       "url(#t4Crown)", side, "#ffffff", "#f5d0fe")
        )
        # Glowing setback bands
        for yb, x_a, x_b in ((-h1, 0.0, cell_w), (-h2, 1.6, cell_w - 1.6)):
            parts.append(
                f'<line x1="{x_a:.1f}" y1="{yb:.1f}" x2="{x_b:.1f}" y2="{yb:.1f}" '
                f'stroke="#f0abfc" stroke-opacity="0.75" stroke-width="0.9"/>'
            )
        sx = cell_w / 2.0 + dx * 0.35
        sy = -h + dy * 0.35 - 2.0
        tail = (
            f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{sx:.1f}" y2="{sy - 18:.1f}" stroke="#f5d0fe" stroke-width="1.1"/>'
            f'<circle class="beacon" cx="{sx:.1f}" cy="{sy - 18:.1f}" r="2.6" fill="#f0abfc" filter="url(#glow)"/>'
        )
    elif tier == 3:
        # Slanted-crown sapphire spire
        parts.append(draw_prism(0.5, cell_w - 1.0, 0.0, h, h * 0.88, dx, dy, front, side, top, edge))
        add_windows(0.5, cell_w - 1.0, 0.0, h * 0.85, 0.6)
        sx = 3.0 + dx * 0.5
        sy = -h + dy * 0.5
        tail = (
            f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{sx:.1f}" y2="{sy - 11:.1f}" stroke="#c7d2fe" stroke-width="1"/>'
            f'<circle class="beacon" cx="{sx:.1f}" cy="{sy - 11:.1f}" r="2" fill="#a5b4fc" filter="url(#glow)"/>'
        )
    elif tier == 2:
        # Stepped setback tower
        h1 = h * 0.56
        parts.append(draw_prism(0.4, cell_w - 0.8, 0.0, h1, h1, dx, dy, front, side, top, edge))
        add_windows(0.4, cell_w - 0.8, 0.0, h1, 0.55)
        parts.append(
            draw_prism(2.2, cell_w - 4.4, -h1, h - h1, h - h1, dx * 0.8, dy * 0.8, front, side, "#bfdbfe", edge)
        )
        add_windows(2.2, cell_w - 4.4, -h1, h - h1, 0.6)
    else:
        # Low-rise obsidian pod
        parts.append(draw_prism(0.8, cell_w - 1.6, 0.0, h * 0.86, h, dx * 0.9, dy * 0.9, front, side, top, edge))
        add_windows(0.8, cell_w - 1.6, 0.0, h * 0.82, 0.5)

    cool = "".join(cool_d)
    warm = "".join(warm_d)
    flick = ("win-flick-a", "win-flick-b", "")[rng.randrange(3)]
    if cool:
        parts.append(
            f'<path d="{cool}" fill="none" stroke="#bae6fd" stroke-opacity="0.8" stroke-width="2" class="{flick}"/>'
        )
    if warm:
        parts.append(f'<path d="{warm}" fill="none" stroke="#fde68a" stroke-opacity="0.9" stroke-width="2"/>')
    parts.append(tail)
    return "".join(parts)


# --------------------------------------------------------------------------- #
# Static scenery
# --------------------------------------------------------------------------- #
def build_sky() -> str:
    """Stars, sparkles, nebulae, galactic band and shooting stars."""
    rng = random.Random(42)
    tints = ["#f8fafc", "#f8fafc", "#bae6fd", "#c7d2fe", "#fbcfe8"]
    stars: list[str] = []
    for i in range(130):
        sx = rng.uniform(8, 1192)
        sy = rng.uniform(8, 330) ** 1.0
        sr = rng.choice((0.5, 0.7, 0.9, 1.1, 1.5))
        cls = ("twinkle-a", "twinkle-b", "twinkle-c")[i % 3]
        stars.append(f'<circle class="{cls}" cx="{sx:.0f}" cy="{sy:.0f}" r="{sr:.2f}" fill="{rng.choice(tints)}"/>')

    sparkles: list[str] = []
    for i in range(9):
        x = rng.uniform(60, 1140)
        y = rng.uniform(20, 210)
        s = rng.uniform(4.5, 8.0)
        cls = ("twinkle-a", "twinkle-b", "twinkle-c")[i % 3]
        sparkles.append(
            f'<path class="{cls}" d="M{x:.0f},{y - s:.1f} Q{x:.0f},{y:.0f} {x + s:.1f},{y:.0f} '
            f'Q{x:.0f},{y:.0f} {x:.0f},{y + s:.1f} Q{x:.0f},{y:.0f} {x - s:.1f},{y:.0f} '
            f'Q{x:.0f},{y:.0f} {x:.0f},{y - s:.1f}Z" fill="#e0f2fe"/>'
        )

    return (
        '<ellipse cx="320" cy="150" rx="340" ry="130" fill="url(#nebulaViolet)"/>'
        '<ellipse cx="880" cy="210" rx="360" ry="140" fill="url(#nebulaCyan)"/>'
        '<ellipse cx="620" cy="70" rx="300" ry="90" fill="url(#nebulaPink)"/>'
        '<g transform="rotate(-14 600 150)" filter="url(#bigBlur)">'
        '<ellipse cx="600" cy="150" rx="760" ry="46" fill="url(#galaxyBand)"/></g>'
        f'<g>{"".join(stars)}</g><g>{"".join(sparkles)}</g>'
        '<g transform="translate(150,34)"><line class="shoot shoot-a" x1="0" y1="0" x2="-84" y2="-34" '
        'stroke="url(#streak)" stroke-width="1.6" stroke-linecap="round"/></g>'
        '<g transform="translate(760,22)"><line class="shoot shoot-b" x1="0" y1="0" x2="-70" y2="-28" '
        'stroke="url(#streak)" stroke-width="1.4" stroke-linecap="round"/></g>'
    )


def build_moon() -> str:
    return (
        '<circle cx="1075" cy="96" r="78" fill="url(#moonGlow)" opacity="0.55"/>'
        '<circle cx="1075" cy="96" r="52" fill="url(#moonGlow)"/>'
        '<circle cx="1075" cy="96" r="22" fill="url(#moonBody)"/>'
        '<circle cx="1068" cy="89" r="4.2" fill="#93c5fd" fill-opacity="0.28"/>'
        '<circle cx="1082" cy="101" r="3" fill="#93c5fd" fill-opacity="0.24"/>'
        '<circle cx="1079" cy="86" r="2" fill="#93c5fd" fill-opacity="0.22"/>'
        '<circle cx="1066" cy="103" r="2.2" fill="#93c5fd" fill-opacity="0.2"/>'
    )


def build_floor() -> str:
    """Reflective perspective floor beneath the city (fades in with the skyline)."""
    lines: list[str] = []
    vp_x, vp_y = 600.0, 330.0
    top_y, bot_y = 442.0, 560.0
    t = (top_y - vp_y) / (bot_y - vp_y)
    for k in range(-16, 17):
        xb = 600 + k * 90
        xt = vp_x + (xb - vp_x) * t
        lines.append(f"M{xt:.1f} {top_y:.0f}L{xb:.1f} {bot_y:.0f}")
    for y in (452, 466, 484, 508, 536):
        lines.append(f"M0 {y}H1200")
    return (
        f'<rect x="0" y="{top_y:.0f}" width="1200" height="{bot_y - top_y:.0f}" fill="url(#floorFill)"/>'
        f'<path d="{"".join(lines)}" fill="none" stroke="#38bdf8" stroke-opacity="0.09" stroke-width="0.8"/>'
        f'<rect x="0" y="{top_y - 1:.0f}" width="1200" height="1.4" fill="url(#horizonLine)"/>'
    )


# --------------------------------------------------------------------------- #
# CSS
# --------------------------------------------------------------------------- #
CSS = """
.twinkle-a { animation: twinkle 3.8s ease-in-out infinite; }
.twinkle-b { animation: twinkle 5.2s ease-in-out infinite 1.4s; }
.twinkle-c { animation: twinkle 4.4s ease-in-out infinite 2.6s; }
.beacon { animation: pulseBeacon 2.4s ease-in-out infinite; }
.win-flick-a { animation: flick 5.5s ease-in-out infinite; }
.win-flick-b { animation: flick 7.3s ease-in-out infinite 2s; }
.px { animation: shimmer 2.6s ease-in-out infinite; }

.land-plane { transform-origin: __PX__px __PY__px; animation: tiltLand 15s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
.hello-layer { animation: helloSeq 15s ease-in-out infinite; }
.github-layer { animation: githubSeq 15s ease-in-out infinite; }
.elevate { transform-origin: 0px 0px; animation: elevateSeq 15s cubic-bezier(0.22, 1, 0.36, 1) infinite; }
.city-fade { animation: cityFade 15s ease-in-out infinite; }
.cap-a { animation: capA 15s ease-in-out infinite; }
.cap-b { animation: capB 15s ease-in-out infinite; }
.cap-c { animation: capC 15s ease-in-out infinite; }
.shoot { opacity: 0; }
.shoot-a { animation: shootA 15s linear infinite; }
.shoot-b { animation: shootB 15s linear infinite; }

@keyframes tiltLand {
  0%, 38% { transform: skewX(0deg) scaleY(1); }
  47%, 91% { transform: skewX(__SKEW__deg) scaleY(__SCALE__); }
  97%, 100% { transform: skewX(0deg) scaleY(1); }
}
@keyframes helloSeq { 0%, 17% { opacity: 1; } 23%, 96% { opacity: 0; } 100% { opacity: 1; } }
@keyframes githubSeq {
  0%, 18% { opacity: 0; } 24%, 44% { opacity: 1; } 50%, 93% { opacity: 0.38; } 98%, 100% { opacity: 0; }
}
@keyframes elevateSeq {
  0%, 46% { transform: scaleY(0); opacity: 0; }
  49% { opacity: 1; }
  60%, 88% { transform: scaleY(1); opacity: 1; }
  94%, 100% { transform: scaleY(0); opacity: 0; }
}
@keyframes cityFade { 0%, 46% { opacity: 0; } 58%, 88% { opacity: 1; } 94%, 100% { opacity: 0; } }
@keyframes capA { 0%, 17% { opacity: 1; } 22%, 96% { opacity: 0; } 100% { opacity: 1; } }
@keyframes capB { 0%, 21% { opacity: 0; } 25%, 40% { opacity: 1; } 45%, 100% { opacity: 0; } }
@keyframes capC { 0%, 47% { opacity: 0; } 52%, 88% { opacity: 1; } 93%, 100% { opacity: 0; } }
@keyframes twinkle { 0%, 100% { opacity: 0.2; } 50% { opacity: 0.95; } }
@keyframes pulseBeacon { 0%, 100% { opacity: 0.5; } 50% { opacity: 1; } }
@keyframes flick { 0%, 100% { opacity: 1; } 42% { opacity: 0.35; } 58% { opacity: 0.9; } }
@keyframes shimmer { 0%, 100% { opacity: 0.8; } 50% { opacity: 1; } }
@keyframes shootA {
  0%, 6% { opacity: 0; transform: translate(0, 0); }
  7% { opacity: 1; }
  11%, 100% { opacity: 0; transform: translate(300px, 122px); }
}
@keyframes shootB {
  0%, 62% { opacity: 0; transform: translate(0, 0); }
  63% { opacity: 1; }
  67%, 100% { opacity: 0; transform: translate(260px, 106px); }
}
"""

SNAPSHOT_CSS = """
* { animation: none !important; }
.land-plane { transform: none; }
.hello-layer, .cap-a, .cap-b, .shoot { opacity: 0; }
.github-layer { opacity: 0.38; }
.elevate, .city-fade, .cap-c { opacity: 1; transform: none; }
"""


# --------------------------------------------------------------------------- #
# Render
# --------------------------------------------------------------------------- #
def render_skyline_svg(
    username: str, total: int, days: list[ContributionDay], snapshot: bool = False
) -> str:
    """Render the HELLO -> Flat GitHub -> Tilted Land + Obsidian Glass Skyscrapers SVG."""
    active_days, max_count, max_date, longest_streak = compute_stats(days)
    hello_cells = build_hello_cells(start_col=10)

    grid_x0, grid_y0 = 96.0, 264.0
    col_step, row_step = 19.6, 23.0
    cell_w = cell_h = 15.0

    pivot_x, pivot_y = 600.0, 440.0
    land_scale_y = 0.40
    land_skew_deg = -30.0
    tan_skew = math.tan(math.radians(land_skew_deg))

    def to_land(px: float, py: float) -> tuple[float, float]:
        dy = (py - pivot_y) * land_scale_y
        dx = (px - pivot_x) + dy * tan_skew
        return pivot_x + dx, pivot_y + dy

    depth_x = -(cell_h * land_scale_y) * tan_skew
    depth_y = -(cell_h * land_scale_y)

    # Month / weekday labels --------------------------------------------------
    month_labels_svg: list[str] = []
    seen_months: set[tuple[int, int]] = set()
    for d in sorted(days, key=lambda item: item.date):
        if d.row != 0:
            continue
        parsed = dt.date.fromisoformat(d.date)
        ym = (parsed.year, parsed.month)
        if ym not in seen_months and parsed.day <= 10:
            seen_months.add(ym)
            month_labels_svg.append(
                f'<text x="{grid_x0 + d.col * col_step:.1f}" y="{grid_y0 - 12.0:.1f}" '
                f'font-family="{SANS}" font-size="11.5" font-weight="600" fill="#94a3b8">'
                f'{parsed.strftime("%b")}</text>'
            )

    day_labels_svg = [
        f'<text x="{grid_x0 - 14:.1f}" y="{grid_y0 + r * row_step + 11.5:.1f}" text-anchor="end" '
        f'font-family="{SANS}" font-size="11.5" font-weight="600" fill="#94a3b8">{label}</text>'
        for r, label in ((1, "Mon"), (3, "Wed"), (5, "Fri"))
    ]

    # Cells, tiles, shadows, towers -------------------------------------------
    base_pads_svg: list[str] = []
    hello_svg: list[str] = []
    github_tiles_svg: list[str] = []
    shadows_svg: list[str] = []
    buildings_svg: list[str] = []

    for d in sorted(days, key=lambda item: (item.row, -item.col)):
        x = grid_x0 + d.col * col_step
        y = grid_y0 + d.row * row_step

        base_pads_svg.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3.5" '
            f'fill="#0b1226" fill-opacity="0.95" stroke="#22304d" stroke-opacity="0.9" stroke-width="0.75"/>'
        )

        if (d.col, d.row) in hello_cells:
            hello_color = "#38bdf8" if d.col < 24 else ("#818cf8" if d.col < 38 else "#22d3ee")
            hello_svg.append(
                f'<rect class="px" style="animation-delay:{(d.col * 7 + d.row * 3) % 13 * 0.19:.2f}s" '
                f'x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3.5" '
                f'fill="{hello_color}" stroke="#e0f2fe" stroke-opacity="0.7" stroke-width="0.8"/>'
            )

        if d.count > 0:
            gh_color = github_tile_color(d.level, d.count)
            github_tiles_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3.5" '
                f'fill="{gh_color}" stroke="#0b0f29" stroke-width="0.4"/>'
            )

            bx, by = to_land(x, y + cell_h)
            h = skyscraper_height(d.count, max_count)

            # Cast shadow: moon sits top-right, so shadows fall toward the viewer's left.
            length = min(h * 0.5, 64.0)
            shadow = [
                (bx, by),
                (bx + cell_w, by),
                (bx + cell_w - length, by + length * 0.3),
                (bx - length, by + length * 0.3),
            ]
            shadows_svg.append(f'<polygon points="{fmt_pts(shadow)}" fill="#010208" fill-opacity="0.38"/>')

            delay_ms = d.col * 12
            tower_inner = build_architectural_tower(d, h, cell_w, depth_x, depth_y)
            buildings_svg.append(
                f'<g transform="translate({bx:.1f},{by:.1f})">'
                f'<g class="elevate" style="animation-delay:{delay_ms}ms">{tower_inner}</g>'
                f"</g>"
            )

    # Header chips (auto-sized) ----------------------------------------------
    chip_specs = [
        (f"Active days  {active_days}", "#38bdf8", "#7dd3fc"),
        (f"Peak day  {max_count} commits", "#818cf8", "#c7d2fe"),
        (f"Longest streak  {longest_streak}d", "#22d3ee", "#a5f3fc"),
    ]
    chips_svg: list[str] = []
    cx = 0.0
    for text, stroke, fill in chip_specs:
        w = 24 + len(text) * 6.3
        chips_svg.append(
            f'<rect x="{cx:.0f}" y="0" width="{w:.0f}" height="26" rx="13" fill="#0b1226" fill-opacity="0.82" '
            f'stroke="{stroke}" stroke-opacity="0.55"/>'
            f'<circle cx="{cx + 13:.0f}" cy="13" r="3" fill="{stroke}"/>'
            f'<text x="{cx + 23:.0f}" y="17.5" fill="{fill}">{text}</text>'
        )
        cx += w + 10

    # Legend -------------------------------------------------------------------
    legend_svg = (
        f'<g transform="translate(900,521)" font-family="{SANS}" font-size="11" fill="#94a3b8">'
        '<text x="0" y="10">Fewer</text>'
        '<rect x="40" y="1" width="12" height="12" rx="3" fill="#38bdf8" fill-opacity="0.85"/>'
        '<rect x="58" y="1" width="12" height="12" rx="3" fill="#60a5fa" fill-opacity="0.9"/>'
        '<rect x="76" y="1" width="12" height="12" rx="3" fill="#818cf8"/>'
        '<rect x="94" y="1" width="12" height="12" rx="3" fill="#c4b5fd"/>'
        '<text x="114" y="10">More</text></g>'
    )

    # Stars / scenery -----------------------------------------------------------
    sky_svg = build_sky()
    moon_svg = build_moon()
    floor_svg = build_floor()

    css = (
        CSS.replace("__PX__", f"{pivot_x:.0f}")
        .replace("__PY__", f"{pivot_y:.0f}")
        .replace("__SKEW__", f"{land_skew_deg:.0f}")
        .replace("__SCALE__", f"{land_scale_y:.2f}")
    )
    if snapshot:
        css += SNAPSHOT_CSS
    plane_transform = ""
    if snapshot:
        plane_transform = (
            f' transform="translate({pivot_x:.0f},{pivot_y:.0f}) skewX({land_skew_deg:.0f}) '
            f'scale(1,{land_scale_y:.2f}) translate({-pivot_x:.0f},{-pivot_y:.0f})"'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 560" width="1200" height="560" role="img" aria-label="Cosmic Contribution Skyline for {username}">
  <defs>
    <linearGradient id="skyBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#02040e"/>
      <stop offset="48%" stop-color="#060b20"/>
      <stop offset="100%" stop-color="#0e0928"/>
    </linearGradient>
    <radialGradient id="horizonGlow" cx="50%" cy="76%" r="58%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.20"/>
      <stop offset="50%" stop-color="#6366f1" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="#030511" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="nebulaViolet"><stop offset="0%" stop-color="#7c3aed" stop-opacity="0.22"/><stop offset="100%" stop-color="#7c3aed" stop-opacity="0"/></radialGradient>
    <radialGradient id="nebulaCyan"><stop offset="0%" stop-color="#0ea5e9" stop-opacity="0.18"/><stop offset="100%" stop-color="#0ea5e9" stop-opacity="0"/></radialGradient>
    <radialGradient id="nebulaPink"><stop offset="0%" stop-color="#db2777" stop-opacity="0.14"/><stop offset="100%" stop-color="#db2777" stop-opacity="0"/></radialGradient>
    <linearGradient id="galaxyBand" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#6366f1" stop-opacity="0"/>
      <stop offset="50%" stop-color="#a5b4fc" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="moonGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#e0f2fe" stop-opacity="0.9"/>
      <stop offset="45%" stop-color="#38bdf8" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="moonBody" cx="38%" cy="35%" r="75%">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#bae6fd"/>
    </radialGradient>
    <linearGradient id="streak" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#e0f2fe" stop-opacity="0"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="1"/>
    </linearGradient>
    <linearGradient id="titleGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#e0f2fe"/>
      <stop offset="55%" stop-color="#a5b4fc"/>
      <stop offset="100%" stop-color="#f0abfc"/>
    </linearGradient>
    <linearGradient id="landFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#0a1128" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#050816" stop-opacity="0.8"/>
    </linearGradient>
    <linearGradient id="landStroke" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.75"/>
      <stop offset="50%" stop-color="#6366f1" stop-opacity="0.5"/>
      <stop offset="100%" stop-color="#e879f9" stop-opacity="0.7"/>
    </linearGradient>
    <linearGradient id="floorFill" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#0c1a3f" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="#030511" stop-opacity="0.95"/>
    </linearGradient>
    <linearGradient id="horizonLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0"/>
      <stop offset="50%" stop-color="#7dd3fc" stop-opacity="0.8"/>
      <stop offset="100%" stop-color="#e879f9" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="cityGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.42"/>
      <stop offset="55%" stop-color="#6366f1" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#6366f1" stop-opacity="0"/>
    </radialGradient>

    <linearGradient id="sheen" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="30%" stop-color="#ffffff" stop-opacity="0.16"/>
      <stop offset="62%" stop-color="#ffffff" stop-opacity="0.02"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.06"/>
    </linearGradient>
    <linearGradient id="t1Front" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#1f4d7a"/><stop offset="100%" stop-color="#070d20"/></linearGradient>
    <linearGradient id="t1Side" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#14304f"/><stop offset="100%" stop-color="#03060f"/></linearGradient>
    <linearGradient id="t2Front" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#2d62bd"/><stop offset="100%" stop-color="#0a1230"/></linearGradient>
    <linearGradient id="t2Side" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#1a3a86"/><stop offset="100%" stop-color="#050914"/></linearGradient>
    <linearGradient id="t3Front" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#5b6cf0"/><stop offset="55%" stop-color="#232b73"/><stop offset="100%" stop-color="#080d22"/></linearGradient>
    <linearGradient id="t3Side" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#3441a5"/><stop offset="100%" stop-color="#050818"/></linearGradient>
    <linearGradient id="t4Front" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#67e8f9"/><stop offset="28%" stop-color="#6366f1"/><stop offset="68%" stop-color="#27226b"/><stop offset="100%" stop-color="#070a1c"/></linearGradient>
    <linearGradient id="t4Side" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#5b4fe0"/><stop offset="45%" stop-color="#1c1a5c"/><stop offset="100%" stop-color="#04050f"/></linearGradient>
    <linearGradient id="t4Crown" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#a5b4fc"/></linearGradient>

    <filter id="glow" x="-60%" y="-60%" width="220%" height="220%">
      <feGaussianBlur stdDeviation="2.6" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="softGlow" x="-10%" y="-30%" width="120%" height="160%">
      <feGaussianBlur stdDeviation="3.2" result="blur"/>
      <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="bigBlur" x="-20%" y="-200%" width="140%" height="500%"><feGaussianBlur stdDeviation="16"/></filter>
    <clipPath id="cardClip"><rect x="0" y="0" width="1200" height="560" rx="18"/></clipPath>
  </defs>

  <style>{css}</style>

  <g clip-path="url(#cardClip)">
    <rect width="1200" height="560" fill="url(#skyBg)"/>
    <rect width="1200" height="560" fill="url(#horizonGlow)"/>
    {sky_svg}
    {moon_svg}

    <g class="city-fade">{floor_svg}</g>
    <ellipse class="city-fade" cx="600" cy="436" rx="620" ry="70" fill="url(#cityGlow)"/>

    <text x="36" y="44" font-family="{SANS}" font-size="22" font-weight="800" letter-spacing="1.6" fill="url(#titleGrad)">COSMIC CONTRIBUTION SKYLINE</text>
    <text x="36" y="66" font-family="{MONO}" font-size="13" fill="#38bdf8">@{username}  •  {total:,} contributions in the last year</text>
    <g transform="translate(36,80)" font-family="{SANS}" font-size="11.5" font-weight="600">{''.join(chips_svg)}</g>

    <g class="land-plane"{plane_transform}>
      <rect x="44" y="232" width="1112" height="214" rx="14" fill="url(#landFill)" stroke="url(#landStroke)" stroke-width="1.4"/>
      {''.join(month_labels_svg)}
      {''.join(day_labels_svg)}
      <g>{''.join(base_pads_svg)}</g>
      <g class="hello-layer" filter="url(#softGlow)">{''.join(hello_svg)}</g>
      <g class="github-layer">{''.join(github_tiles_svg)}</g>
    </g>

    <g class="city-fade">{''.join(shadows_svg)}</g>
    <g>{''.join(buildings_svg)}</g>

    <g font-family="{SANS}" font-size="11.5" fill="#94a3b8">
      <text class="cap-a" x="44" y="536">Step 1 of 3  ·  Hello, world</text>
      <text class="cap-b" x="44" y="536">Step 2 of 3  ·  A year of commits, one cell per day</text>
      <text class="cap-c" x="44" y="536">Step 3 of 3  ·  Every commit raises the skyline  ·  Peak: {max_date} ({max_count})</text>
    </g>
    {legend_svg}
    <rect x="1" y="1" width="1198" height="558" rx="17" fill="none" stroke="url(#landStroke)" stroke-opacity="0.6" stroke-width="1.5"/>
  </g>
</svg>
"""
    return svg


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the cosmic contribution skyline SVG.")
    parser.add_argument("--user", default=USERNAME, help="GitHub username")
    parser.add_argument("--demo", action="store_true", help="use synthetic data (no network)")
    parser.add_argument("--out", type=Path, default=OUTPUT_PATH, help="output SVG path")
    parser.add_argument("--snapshot", type=Path, help="also write a static, final-state frame (for previews)")
    args = parser.parse_args()

    if args.demo:
        total, days = build_demo_days()
    else:
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        result = fetch_via_graphql(args.user, token) if token else None
        total, days = result if result is not None else fetch_via_public_page(args.user)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_skyline_svg(args.user, total, days), encoding="utf-8")
    print(f"Generated {args.out} ({len(days)} days, {total} total contributions)")

    if args.snapshot:
        args.snapshot.parent.mkdir(parents=True, exist_ok=True)
        args.snapshot.write_text(render_skyline_svg(args.user, total, days, snapshot=True), encoding="utf-8")
        print(f"Wrote static preview frame to {args.snapshot}")


if __name__ == "__main__":
    main()

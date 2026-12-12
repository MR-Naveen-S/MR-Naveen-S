"""Generate a cosmic 3D architectural skyline SVG aligned to the GitHub contribution grid.

Animation sequence (15s loop):
1. Flat 2D GitHub-style grid displays "HELLO" in cosmic pixels
2. Collapses into the original flat 2D GitHub contribution grid
3. The grid tilts backward onto the horizontal land axis (with every cell marked)
   and obsidian-glass cosmic skyscrapers elevate from each cell by commit count
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "MR-Naveen-S")
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "cosmic-skyline.svg"

HELLO_FONT: dict[str, list[str]] = {
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
}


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
    edge_color: str = "#38bdf8",
) -> str:
    """Draw a 3D glass prism with crisp edge highlights."""
    yl = y_bot - h_left
    yr = y_bot - h_right
    p_front = [(x0, yl), (x0 + w, yr), (x0 + w, y_bot), (x0, y_bot)]
    p_side = [(x0 + w, yr), (x0 + w + dx, yr + dy), (x0 + w + dx, y_bot + dy), (x0 + w, y_bot)]
    p_top = [(x0, yl), (x0 + dx, yl + dy), (x0 + w + dx, yr + dy), (x0 + w, yr)]
    return (
        f'<polygon points="{fmt_pts(p_side)}" fill="{side_fill}" stroke="#040817" stroke-width="0.45"/>'
        f'<polygon points="{fmt_pts(p_front)}" fill="{front_fill}" stroke="#040817" stroke-width="0.45"/>'
        f'<polygon points="{fmt_pts(p_top)}" fill="{top_fill}" stroke="{edge_color}" stroke-opacity="0.55" stroke-width="0.45"/>'
        f'<line x1="{x0:.1f}" y1="{yl:.1f}" x2="{x0:.1f}" y2="{y_bot:.1f}" stroke="{edge_color}" stroke-opacity="0.28" stroke-width="0.6"/>'
    )


def draw_windows(
    x0: float, w: float, y_bot: float, h: float, color: str, opacity: float = 0.65
) -> str:
    """Draw crisp architectural floor window bands across a glass facade."""
    if h < 22.0 or w < 6.0:
        return ""
    lines: list[str] = []
    floor_step = 7.5
    floors = int((h - 8.0) // floor_step)
    for fl in range(1, floors + 1):
        wy = y_bot - fl * floor_step
        if wy <= y_bot - h + 5.0:
            break
        # Alternate subtle intensity for realistic lit office floors
        fl_op = opacity if (fl % 3 != 0) else opacity * 0.45
        lines.append(
            f'<line x1="{x0 + 2.0:.1f}" y1="{wy:.1f}" x2="{x0 + w - 2.0:.1f}" y2="{wy:.1f}" '
            f'stroke="{color}" stroke-opacity="{fl_op:.2f}" stroke-width="1.4" stroke-dasharray="1.8 1.6"/>'
        )
    return "".join(lines)


def build_architectural_tower(
    d: ContributionDay, h: float, cell_w: float, dx: float, dy: float
) -> str:
    """Build a sleek obsidian-glass & starlight skyscraper anchored at (0, 0)."""
    parts: list[str] = [f'<title>{d.date}: {d.count} contribution{"s" if d.count != 1 else ""}</title>']

    # Subtle glowing base plinth on the land cell
    plinth = [(0.0, 0.0), (dx, dy), (cell_w + dx, dy), (cell_w, 0.0)]
    parts.append(f'<polygon points="{fmt_pts(plinth)}" fill="#38bdf8" fill-opacity="0.18"/>')

    if d.level >= 4 or d.count >= 8:
        # Tier 4: Supertall Stepped Glass Citadel (Obsidian-Indigo + Starlight Cyan Crown)
        h1 = h * 0.36
        h2 = h * 0.74
        h3 = h
        parts.append(draw_prism(0.0, cell_w, 0.0, h1, h1, dx, dy, "url(#t4Front)", "#0d1330", "#60a5fa", "#7dd3fc"))
        parts.append(draw_windows(0.0, cell_w, 0.0, h1, "#bae6fd", 0.55))

        parts.append(draw_prism(1.6, cell_w - 3.2, -h1, h2 - h1, h2 - h1, dx * 0.85, dy * 0.85, "url(#t4Front)", "#131c44", "#38bdf8", "#a5f3fc"))
        parts.append(draw_windows(1.6, cell_w - 3.2, -h1, h2 - h1, "#e0f2fe", 0.72))

        parts.append(draw_prism(3.4, cell_w - 6.8, -h2, h3 - h2, h3 - h2 + 4.5, dx * 0.7, dy * 0.7, "url(#t4Crown)", "#1e2b5e", "#e0f2fe", "#ffffff"))

        # Twin illuminated vertical mullions + spire
        cx = cell_w / 2.0
        sx = cx + dx * 0.35
        sy = -h + dy * 0.35 - 2.0
        parts.append(
            f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{sx:.1f}" y2="{sy - 16:.1f}" stroke="#e0f2fe" stroke-width="1.2"/>'
            f'<circle class="beacon" cx="{sx:.1f}" cy="{sy - 16:.1f}" r="2.4" fill="#38bdf8" filter="url(#glow)"/>'
        )
    elif d.level == 3 or d.count >= 5:
        # Tier 3: Slanted-Crown Sapphire Glass Spire
        parts.append(draw_prism(0.5, cell_w - 1.0, 0.0, h, h * 0.88, dx, dy, "url(#t3Front)", "#0c1433", "#7dd3fc", "#38bdf8"))
        parts.append(draw_windows(0.5, cell_w - 1.0, 0.0, h * 0.85, "#bae6fd", 0.65))
        sx = 3.0 + dx * 0.5
        sy = -h + dy * 0.5
        parts.append(
            f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{sx:.1f}" y2="{sy - 10:.1f}" stroke="#bae6fd" stroke-width="1.0"/>'
            f'<circle class="beacon" cx="{sx:.1f}" cy="{sy - 10:.1f}" r="1.9" fill="#7dd3fc" filter="url(#glow)"/>'
        )
    elif d.level == 2 or d.count >= 3:
        # Tier 2: Stepped Setback Sapphire Tower
        h1 = h * 0.56
        parts.append(draw_prism(0.4, cell_w - 0.8, 0.0, h1, h1, dx, dy, "url(#t2Front)", "#091029", "#60a5fa", "#60a5fa"))
        parts.append(draw_windows(0.4, cell_w - 0.8, 0.0, h1, "#93c5fd", 0.55))
        parts.append(draw_prism(2.2, cell_w - 4.4, -h1, h - h1, h - h1, dx * 0.8, dy * 0.8, "url(#t2Front)", "#0e1738", "#93c5fd", "#93c5fd"))
        parts.append(draw_windows(2.2, cell_w - 4.4, -h1, h - h1, "#bfdbfe", 0.65))
    else:
        # Tier 1: Sleek Obsidian Low-Rise Pod
        parts.append(draw_prism(0.8, cell_w - 1.6, 0.0, h * 0.86, h, dx * 0.9, dy * 0.9, "url(#t1Front)", "#070c1e", "#38bdf8", "#38bdf8"))
        parts.append(draw_windows(0.8, cell_w - 1.6, 0.0, h * 0.82, "#7dd3fc", 0.45))

    return "".join(parts)


def render_skyline_svg(username: str, total: int, days: list[ContributionDay]) -> str:
    """Render the HELLO -> Flat GitHub -> Tilted Land + Obsidian Glass Skyscrapers SVG."""
    active_days, max_count, max_date, longest_streak = compute_stats(days)
    hello_cells = build_hello_cells(start_col=10)

    grid_x0 = 96.0
    grid_y0 = 264.0
    col_step = 19.6
    row_step = 23.0
    cell_w = 15.0
    cell_h = 15.0

    pivot_x = 600.0
    pivot_y = 440.0
    land_scale_y = 0.40
    land_skew_deg = -30.0
    tan_skew = math.tan(math.radians(land_skew_deg))

    def to_land(px: float, py: float) -> tuple[float, float]:
        dy = (py - pivot_y) * land_scale_y
        dx = (px - pivot_x) + dy * tan_skew
        return pivot_x + dx, pivot_y + dy

    depth_x = -(cell_h * land_scale_y) * tan_skew
    depth_y = -(cell_h * land_scale_y)

    stars_svg: list[str] = []
    for i in range(70):
        sx = (i * 197 + 43) % 1180 + 10
        sy = (i * 89 + 29) % 240 + 14
        sr = 0.8 + (i % 4) * 0.35
        cls = ("twinkle-a", "twinkle-b", "twinkle-c")[i % 3]
        stars_svg.append(f'<circle class="{cls}" cx="{sx}" cy="{sy}" r="{sr:.2f}"/>')

    month_labels_svg: list[str] = []
    seen_months: set[tuple[int, int]] = set()
    for d in sorted(days, key=lambda item: item.date):
        if d.row != 0:
            continue
        parsed = dt.date.fromisoformat(d.date)
        ym = (parsed.year, parsed.month)
        if ym not in seen_months and parsed.day <= 10:
            seen_months.add(ym)
            mx = grid_x0 + d.col * col_step
            my = grid_y0 - 12.0
            month_labels_svg.append(
                f'<text x="{mx:.1f}" y="{my:.1f}" '
                f'font-family="\'Segoe UI\', system-ui, sans-serif" font-size="11.5" '
                f'font-weight="600" fill="#94a3b8">{parsed.strftime("%b")}</text>'
            )

    day_labels_svg = []
    for r, label in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        ly = grid_y0 + r * row_step + 11.5
        day_labels_svg.append(
            f'<text x="{grid_x0 - 14:.1f}" y="{ly:.1f}" text-anchor="end" '
            f'font-family="\'Segoe UI\', system-ui, sans-serif" font-size="11.5" '
            f'font-weight="600" fill="#94a3b8">{label}</text>'
        )

    base_pads_svg: list[str] = []
    hello_svg: list[str] = []
    github_tiles_svg: list[str] = []
    buildings_svg: list[str] = []

    for d in sorted(days, key=lambda item: (item.row, -item.col)):
        x = grid_x0 + d.col * col_step
        y = grid_y0 + d.row * row_step

        base_pads_svg.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3" '
            f'fill="#0f172a" fill-opacity="0.95" stroke="#1e293b" stroke-opacity="0.85" stroke-width="0.75"/>'
        )

        if (d.col, d.row) in hello_cells:
            hello_color = "#38bdf8" if d.col < 24 else ("#818cf8" if d.col < 38 else "#22d3ee")
            hello_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3" '
                f'fill="{hello_color}" stroke="#e0f2fe" stroke-opacity="0.65" stroke-width="0.8"/>'
            )

        if d.count > 0:
            gh_color = github_tile_color(d.level, d.count)
            github_tiles_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3" '
                f'fill="{gh_color}" stroke="#0b0f29" stroke-width="0.4"/>'
            )

            bx, by = to_land(x, y + cell_h)
            h = skyscraper_height(d.count, max_count)
            delay_ms = d.col * 12
            tower_inner = build_architectural_tower(d, h, cell_w, depth_x, depth_y)
            buildings_svg.append(
                f'<g transform="translate({bx:.1f},{by:.1f})">'
                f'<g class="elevate" style="animation-delay:{delay_ms}ms">{tower_inner}</g>'
                f'</g>'
            )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 560" width="1200" height="560" role="img" aria-label="Cosmic Contribution Skyline for {username}">
  <defs>
    <linearGradient id="skyBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#030511"/>
      <stop offset="50%" stop-color="#070c22"/>
      <stop offset="100%" stop-color="#0f0b29"/>
    </linearGradient>
    <radialGradient id="horizonGlow" cx="50%" cy="68%" r="55%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.18"/>
      <stop offset="55%" stop-color="#6366f1" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="#030511" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="moonGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#e0f2fe" stop-opacity="0.95"/>
      <stop offset="45%" stop-color="#38bdf8" stop-opacity="0.40"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="t1Front" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#1e3a5f"/>
      <stop offset="100%" stop-color="#090f24"/>
    </linearGradient>
    <linearGradient id="t2Front" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#254785"/>
      <stop offset="100%" stop-color="#0b122b"/>
    </linearGradient>
    <linearGradient id="t3Front" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#3b5bdb"/>
      <stop offset="55%" stop-color="#1e2a63"/>
      <stop offset="100%" stop-color="#090f24"/>
    </linearGradient>
    <linearGradient id="t4Front" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="28%" stop-color="#3b5bdb"/>
      <stop offset="100%" stop-color="#0a1029"/>
    </linearGradient>
    <linearGradient id="t4Crown" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#e0f2fe"/>
      <stop offset="100%" stop-color="#2563eb"/>
    </linearGradient>
    <filter id="glow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <clipPath id="cardClip">
      <rect x="0" y="0" width="1200" height="560" rx="18"/>
    </clipPath>
  </defs>

  <style>
    .twinkle-a {{ animation: twinkle 3.8s ease-in-out infinite; }}
    .twinkle-b {{ animation: twinkle 5.2s ease-in-out infinite 1.4s; }}
    .twinkle-c {{ animation: twinkle 4.4s ease-in-out infinite 2.6s; }}
    .beacon {{ animation: pulseBeacon 2.4s ease-in-out infinite; }}

    .land-plane {{
      transform-origin: {pivot_x:.0f}px {pivot_y:.0f}px;
      animation: tiltLand 15s cubic-bezier(0.4, 0, 0.2, 1) infinite;
    }}
    .hello-layer {{
      animation: helloSeq 15s ease-in-out infinite;
    }}
    .github-layer {{
      animation: githubSeq 15s ease-in-out infinite;
    }}
    .elevate {{
      transform-origin: 0px 0px;
      animation: elevateSeq 15s cubic-bezier(0.22, 1, 0.36, 1) infinite;
    }}

    @keyframes tiltLand {{
      0%, 38% {{ transform: skewX(0deg) scaleY(1); }}
      47%, 91% {{ transform: skewX({land_skew_deg:.0f}deg) scaleY({land_scale_y:.2f}); }}
      97%, 100% {{ transform: skewX(0deg) scaleY(1); }}
    }}
    @keyframes helloSeq {{
      0%, 17% {{ opacity: 1; }}
      23%, 96% {{ opacity: 0; }}
      100% {{ opacity: 1; }}
    }}
    @keyframes githubSeq {{
      0%, 18% {{ opacity: 0; }}
      24%, 44% {{ opacity: 1; }}
      50%, 93% {{ opacity: 0.38; }}
      98%, 100% {{ opacity: 0; }}
    }}
    @keyframes elevateSeq {{
      0%, 46% {{ transform: scaleY(0); opacity: 0; }}
      49% {{ opacity: 1; }}
      60%, 88% {{ transform: scaleY(1); opacity: 1; }}
      94%, 100% {{ transform: scaleY(0); opacity: 0; }}
    }}
    @keyframes twinkle {{
      0%, 100% {{ opacity: 0.25; }}
      50% {{ opacity: 0.95; }}
    }}
    @keyframes pulseBeacon {{
      0%, 100% {{ opacity: 0.55; }}
      50% {{ opacity: 1; }}
    }}
  </style>

  <g clip-path="url(#cardClip)">
    <rect width="1200" height="560" fill="url(#skyBg)"/>
    <rect width="1200" height="560" fill="url(#horizonGlow)"/>

    <g fill="#f8fafc">
      {''.join(stars_svg)}
    </g>

    <circle cx="1075" cy="96" r="46" fill="url(#moonGlow)"/>
    <circle cx="1075" cy="96" r="18" fill="#e0f2fe"/>
    <circle cx="1081" cy="92" r="15" fill="#070c22" opacity="0.25"/>

    <text x="36" y="42" font-family="'Segoe UI', system-ui, sans-serif" font-size="20" font-weight="800" letter-spacing="1.4" fill="#f8fafc">COSMIC CONTRIBUTION SKYLINE</text>
    <text x="36" y="64" font-family="'Consolas', monospace" font-size="13" fill="#38bdf8">@{username}  •  {total} contributions in the last year</text>

    <g transform="translate(36, 78)" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5" font-weight="600">
      <rect x="0" y="0" width="132" height="24" rx="6" fill="#0f172a" fill-opacity="0.85" stroke="#38bdf8" stroke-opacity="0.45"/>
      <text x="10" y="16" fill="#7dd3fc">Active Days: {active_days}</text>

      <rect x="142" y="0" width="142" height="24" rx="6" fill="#0f172a" fill-opacity="0.85" stroke="#818cf8" stroke-opacity="0.45"/>
      <text x="152" y="16" fill="#c7d2fe">Peak Day: {max_count} commits</text>

      <rect x="294" y="0" width="136" height="24" rx="6" fill="#0f172a" fill-opacity="0.85" stroke="#22d3ee" stroke-opacity="0.45"/>
      <text x="304" y="16" fill="#a5f3fc">Max Streak: {longest_streak}d</text>
    </g>

    <g class="land-plane">
      <rect x="44" y="232" width="1112" height="214" rx="12" fill="#060919" fill-opacity="0.72" stroke="#334155" stroke-opacity="0.7" stroke-width="1.2"/>
      {''.join(month_labels_svg)}
      {''.join(day_labels_svg)}
      <g>{''.join(base_pads_svg)}</g>
      <g class="hello-layer">{''.join(hello_svg)}</g>
      <g class="github-layer">{''.join(github_tiles_svg)}</g>
    </g>

    <g>{''.join(buildings_svg)}</g>

    <text x="44" y="536" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5" fill="#94a3b8">HELLO  →  GitHub Grid  →  Horizontal Land + Obsidian Glass Skyscrapers  •  Peak: {max_date} ({max_count})</text>
    <rect x="1" y="1" width="1198" height="558" rx="17" fill="none" stroke="#3b82f6" stroke-opacity="0.35" stroke-width="1.5"/>
  </g>
</svg>
"""
    return svg


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    result = fetch_via_graphql(USERNAME, token) if token else None
    if result is None:
        total, days = fetch_via_public_page(USERNAME)
    else:
        total, days = result

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    svg_content = render_skyline_svg(USERNAME, total, days)
    OUTPUT_PATH.write_text(svg_content, encoding="utf-8")
    print(f"Generated {OUTPUT_PATH} ({len(days)} days, {total} total contributions)")


if __name__ == "__main__":
    main()

"""Generate a cosmic 3D skyscraper SVG aligned to the horizontal GitHub contribution grid.

Animation sequence (15s loop):
1. Flat 2D GitHub-style grid displays "HELLO" in cosmic pixels
2. Collapses into the original flat 2D GitHub contribution grid
3. The entire grid tilts backward onto the horizontal land axis (with every cell marked)
   and 3D cosmic skyscrapers elevate straight up from each cell based on commit count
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

# 5x7 pixel font for "HELLO" (5 cols each, 2-col gap => 33 cols wide, centered at col=10)
HELLO_FONT: dict[str, list[str]] = {
    "H": [
        "10001",
        "10001",
        "10001",
        "11111",
        "10001",
        "10001",
        "10001",
    ],
    "E": [
        "11111",
        "10000",
        "10000",
        "11110",
        "10000",
        "10000",
        "11111",
    ],
    "L": [
        "10000",
        "10000",
        "10000",
        "10000",
        "10000",
        "10000",
        "11111",
    ],
    "O": [
        "01110",
        "10001",
        "10001",
        "10001",
        "10001",
        "10001",
        "01110",
    ],
}


def build_hello_cells(start_col: int = 10) -> set[tuple[int, int]]:
    """Return (col, row) coordinates that spell HELLO on the 53x7 grid."""
    cells: set[tuple[int, int]] = set()
    col_offset = start_col
    for ch in "HELLO":
        bitmap = HELLO_FONT[ch]
        for r, line in enumerate(bitmap):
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
    """Map contribution count monotonically to skyscraper height in pixels."""
    if count <= 0:
        return 0.0
    max_h = 185.0
    min_h = 22.0
    if max_count <= 1:
        return 56.0
    if max_count <= 12:
        return min_h + (count / max_count) * (max_h - min_h)
    linear_part = count / max_count
    log_part = math.log1p(count) / math.log1p(max_count)
    return min_h + (0.45 * linear_part + 0.55 * log_part) * (max_h - min_h)


def tier_palette(level: int, count: int) -> tuple[str, str, str, str]:
    """Return (top_color, front_color, side_color, window_color) for a skyscraper."""
    if level >= 4 or count >= 8:
        return ("#fde047", "#ec4899", "#701a75", "#fef08a")
    if level == 3 or count >= 5:
        return ("#22d3ee", "#6366f1", "#312e81", "#a5f3fc")
    if level == 2 or count >= 3:
        return ("#c084fc", "#7e22ce", "#3b0764", "#e9d5ff")
    return ("#38bdf8", "#0284c7", "#0c4a6e", "#bae6fd")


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


def render_skyline_svg(username: str, total: int, days: list[ContributionDay]) -> str:
    """Render the HELLO -> Flat GitHub -> Tilted Horizontal Land + 3D Skyscrapers SVG."""
    active_days, max_count, max_date, longest_streak = compute_stats(days)
    hello_cells = build_hello_cells(start_col=10)

    # Flat 2D GitHub grid coordinates (matches uploaded screenshot layout)
    grid_x0 = 96.0
    grid_y0 = 264.0
    col_step = 19.6
    row_step = 23.0
    cell_w = 15.0
    cell_h = 15.0

    # Land-tilt transform around pivot (600, 440):
    # CSS: transform: skewX(-30deg) scaleY(0.40)
    pivot_x = 600.0
    pivot_y = 440.0
    land_scale_y = 0.40
    land_skew_deg = -30.0
    tan_skew = math.tan(math.radians(land_skew_deg))

    def to_land(px: float, py: float) -> tuple[float, float]:
        dy = (py - pivot_y) * land_scale_y
        dx = (px - pivot_x) + dy * tan_skew
        return pivot_x + dx, pivot_y + dy

    # Skyscraper depth vector matching a tilted cell's top-to-bottom edge
    depth_x = -(cell_h * land_scale_y) * tan_skew  # +3.46px
    depth_y = -(cell_h * land_scale_y)              # -6.00px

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

    # Painter's order for (+depth_x, -depth_y): back-to-front by row, right-to-left by col
    for d in sorted(days, key=lambda item: (item.row, -item.col)):
        x = grid_x0 + d.col * col_step
        y = grid_y0 + d.row * row_step

        # Layer 1 (inside land-plane): Every cell clearly marked on the base
        base_pads_svg.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3" '
            f'fill="#111827" fill-opacity="0.95" stroke="#334155" stroke-opacity="0.7" stroke-width="0.75"/>'
        )

        # Layer 2 (inside land-plane): HELLO pixel cells
        if (d.col, d.row) in hello_cells:
            hello_color = "#38bdf8" if d.col < 24 else ("#c084fc" if d.col < 38 else "#22d3ee")
            hello_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3" '
                f'fill="{hello_color}" stroke="#e0f2fe" stroke-opacity="0.65" stroke-width="0.8"/>'
            )

        # Layer 3 (inside land-plane): Original flat GitHub contribution tiles
        if d.count > 0:
            gh_color = github_tile_color(d.level, d.count)
            github_tiles_svg.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="3" '
                f'fill="{gh_color}" stroke="#0b0f29" stroke-width="0.4"/>'
            )

            # Layer 4 (world-space): 3D Cosmic Skyscraper anchored at the cell's tilted land position
            bx, by = to_land(x, y + cell_h)
            h = skyscraper_height(d.count, max_count)
            top_c, front_c, side_c, win_c = tier_palette(d.level, d.count)

            p_front = [(0.0, -h), (cell_w, -h), (cell_w, 0.0), (0.0, 0.0)]
            p_top = [
                (0.0, -h),
                (depth_x, -h + depth_y),
                (cell_w + depth_x, -h + depth_y),
                (cell_w, -h),
            ]
            p_side = [
                (cell_w, -h),
                (cell_w + depth_x, -h + depth_y),
                (cell_w + depth_x, depth_y),
                (cell_w, 0.0),
            ]

            delay_ms = d.col * 12
            parts = [
                f'<g transform="translate({bx:.1f},{by:.1f})">',
                f'<g class="elevate" style="animation-delay:{delay_ms}ms">',
                f'<title>{d.date}: {d.count} contribution{"s" if d.count != 1 else ""}</title>',
                f'<polygon points="{fmt_pts(p_side)}" fill="{side_c}" stroke="#070b1e" stroke-width="0.45"/>',
                f'<polygon points="{fmt_pts(p_front)}" fill="{front_c}" stroke="#070b1e" stroke-width="0.45"/>',
                f'<polygon points="{fmt_pts(p_top)}" fill="{top_c}" stroke="#f8fafc" stroke-opacity="0.4" stroke-width="0.45"/>',
            ]

            if h >= 26.0:
                floors = max(2, int((h - 8.0) // 11.0))
                for fl in range(1, floors):
                    wy = -fl * 11.0
                    if wy <= -h + 5.0:
                        break
                    parts.append(
                        f'<line x1="2.5" y1="{wy:.1f}" x2="{cell_w - 2.5:.1f}" y2="{wy:.1f}" '
                        f'stroke="{win_c}" stroke-opacity="0.8" stroke-width="1.6" stroke-dasharray="2.4 2.4"/>'
                    )

            if d.level >= 3 or d.count >= 5:
                sx = (cell_w + depth_x) / 2.0
                sy_base = -h + depth_y / 2.0
                spire_h = 12.0 if d.level >= 4 or d.count >= 8 else 7.5
                beacon_color = "#fde047" if (d.level >= 4 or d.count >= 8) else "#22d3ee"
                parts.append(
                    f'<line x1="{sx:.1f}" y1="{sy_base:.1f}" x2="{sx:.1f}" y2="{sy_base - spire_h:.1f}" '
                    f'stroke="#e2e8f0" stroke-width="1.1"/>'
                    f'<circle class="beacon" cx="{sx:.1f}" cy="{sy_base - spire_h:.1f}" r="2.2" '
                    f'fill="{beacon_color}" filter="url(#glow)"/>'
                )

            parts.append("</g></g>")
            buildings_svg.append("".join(parts))

    # Legend mini-skyscrapers (bottom-right)
    legend_tiers = [
        ("0", 0.0, "#111827", "#111827", "#334155"),
        ("Low", 12.0, "#38bdf8", "#0284c7", "#0c4a6e"),
        ("Mid", 20.0, "#c084fc", "#7e22ce", "#3b0764"),
        ("High", 28.0, "#22d3ee", "#6366f1", "#312e81"),
        ("Peak", 36.0, "#fde047", "#ec4899", "#701a75"),
    ]
    legend_svg: list[str] = []
    for idx, (label, lh, tc, fc, sc) in enumerate(legend_tiers):
        lx = 900.0 + idx * 52.0
        ly = 524.0
        lw = 12.0
        if lh == 0:
            legend_svg.append(
                f'<rect x="{lx:.1f}" y="{ly - 10:.1f}" width="{lw:.1f}" height="10" rx="2" '
                f'fill="{tc}" stroke="{sc}" stroke-width="0.8"/>'
            )
        else:
            pt = [(lx, ly - lh), (lx + 3.5, ly - lh - 5), (lx + lw + 3.5, ly - lh - 5), (lx + lw, ly - lh)]
            pf = [(lx, ly - lh), (lx + lw, ly - lh), (lx + lw, ly), (lx, ly)]
            ps = [(lx + lw, ly - lh), (lx + lw + 3.5, ly - lh - 5), (lx + lw + 3.5, ly - 5), (lx + lw, ly)]
            legend_svg.append(
                f'<polygon points="{fmt_pts(ps)}" fill="{sc}"/>'
                f'<polygon points="{fmt_pts(pf)}" fill="{fc}"/>'
                f'<polygon points="{fmt_pts(pt)}" fill="{tc}"/>'
            )
        legend_svg.append(
            f'<text x="{lx + lw / 2:.1f}" y="542" text-anchor="middle" '
            f'font-family="\'Segoe UI\', system-ui, sans-serif" font-size="10" fill="#94a3b8">{label}</text>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 560" width="1200" height="560" role="img" aria-label="Cosmic Contribution Skyline for {username}">
  <defs>
    <linearGradient id="skyBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#030511"/>
      <stop offset="50%" stop-color="#0a0e29"/>
      <stop offset="100%" stop-color="#150b30"/>
    </linearGradient>
    <radialGradient id="horizonGlow" cx="50%" cy="68%" r="55%">
      <stop offset="0%" stop-color="#6366f1" stop-opacity="0.30"/>
      <stop offset="55%" stop-color="#a855f7" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#030511" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="moonGlow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#e0f2fe" stop-opacity="0.95"/>
      <stop offset="45%" stop-color="#38bdf8" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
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

    /* Whole grid tilts backward from flat 2D calendar into horizontal land */
    .land-plane {{
      transform-origin: {pivot_x:.0f}px {pivot_y:.0f}px;
      animation: tiltLand 15s cubic-bezier(0.4, 0, 0.2, 1) infinite;
    }}
    /* Stage 1 (0% -> 20%): HELLO on flat 2D grid */
    .hello-layer {{
      animation: helloSeq 15s ease-in-out infinite;
    }}
    /* Stage 2 (22% -> 40%): Original flat 2D GitHub contributions */
    .github-layer {{
      animation: githubSeq 15s ease-in-out infinite;
    }}
    /* Stage 3 (48% -> 92%): 3D Skyscrapers elevate from the tilted land cells */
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

    <!-- Starfield -->
    <g fill="#f8fafc">
      {''.join(stars_svg)}
    </g>

    <!-- Distant Cosmic Moon -->
    <circle cx="1075" cy="96" r="46" fill="url(#moonGlow)"/>
    <circle cx="1075" cy="96" r="18" fill="#e0f2fe"/>
    <circle cx="1081" cy="92" r="15" fill="#0a0e29" opacity="0.22"/>

    <!-- Top HUD -->
    <text x="36" y="42" font-family="'Segoe UI', system-ui, sans-serif" font-size="20" font-weight="800" letter-spacing="1.4" fill="#f8fafc">COSMIC CONTRIBUTION SKYLINE</text>
    <text x="36" y="64" font-family="'Consolas', monospace" font-size="13" fill="#38bdf8">@{username}  •  {total} contributions in the last year</text>

    <!-- Telemetry Badges -->
    <g transform="translate(36, 78)" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5" font-weight="600">
      <rect x="0" y="0" width="132" height="24" rx="6" fill="#0f172a" fill-opacity="0.85" stroke="#38bdf8" stroke-opacity="0.45"/>
      <text x="10" y="16" fill="#7dd3fc">Active Days: {active_days}</text>

      <rect x="142" y="0" width="142" height="24" rx="6" fill="#0f172a" fill-opacity="0.85" stroke="#a855f7" stroke-opacity="0.45"/>
      <text x="152" y="16" fill="#d8b4fe">Peak Day: {max_count} commits</text>

      <rect x="294" y="0" width="136" height="24" rx="6" fill="#0f172a" fill-opacity="0.85" stroke="#ec4899" stroke-opacity="0.45"/>
      <text x="304" y="16" fill="#f9a8d4">Max Streak: {longest_streak}d</text>
    </g>

    <!-- Tilting Base Land Plane (Flat 2D GitHub Grid -> Horizontal Land) -->
    <g class="land-plane">
      <rect x="44" y="232" width="1112" height="214" rx="12" fill="#060919" fill-opacity="0.72" stroke="#4f46e5" stroke-opacity="0.6" stroke-width="1.2"/>
      {''.join(month_labels_svg)}
      {''.join(day_labels_svg)}
      <g>{''.join(base_pads_svg)}</g>
      <g class="hello-layer">{''.join(hello_svg)}</g>
      <g class="github-layer">{''.join(github_tiles_svg)}</g>
    </g>

    <!-- 3D Cosmic Skyscrapers rising from each marked cell on the horizontal land -->
    <g>{''.join(buildings_svg)}</g>

    <!-- Bottom Caption & Height Legend -->
    <text x="44" y="536" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5" fill="#94a3b8">HELLO  →  GitHub Grid  →  Horizontal Land + 3D Skyscrapers  •  Peak: {max_date} ({max_count})</text>
    {''.join(legend_svg)}

    <rect x="1" y="1" width="1198" height="558" rx="17" fill="none" stroke="#4f46e5" stroke-opacity="0.4" stroke-width="1.5"/>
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

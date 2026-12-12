"""Generate a cosmic 3D isometric skyscraper SVG from GitHub contributions.

Animation sequence (14s loop):
1. HELLO text illuminated across the contribution grid
2. Collapses into the original GitHub contribution tiles
3. Elevates into 3D cosmic skyscrapers whose heights scale with daily contributions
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
        col_offset += 7  # 5 cols + 2 col spacing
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
    max_h = 122.0
    min_h = 16.0
    if max_count <= 1:
        return 44.0
    if max_count <= 12:
        return min_h + (count / max_count) * (max_h - min_h)
    linear_part = count / max_count
    log_part = math.log1p(count) / math.log1p(max_count)
    return min_h + (0.45 * linear_part + 0.55 * log_part) * (max_h - min_h)


def tier_palette(level: int, count: int) -> tuple[str, str, str, str]:
    """Return (top_color, left_color, right_color, window_color) for a skyscraper."""
    if level >= 4 or count >= 8:
        return ("#fde047", "#ec4899", "#581c87", "#fef08a")
    if level == 3 or count >= 5:
        return ("#22d3ee", "#6366f1", "#1e1b4b", "#a5f3fc")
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


def render_skyline_svg(username: str, total: int, days: list[ContributionDay]) -> str:
    """Render the animated HELLO -> GitHub -> 3D Cosmic Skyscraper SVG."""
    active_days, max_count, max_date, longest_streak = compute_stats(days)
    hello_cells = build_hello_cells(start_col=10)

    origin_x = 268.0
    origin_y = 196.0
    dx = 14.2
    dy = 5.4
    pad_scale = 0.80

    def iso_point(col: float, row: float, z: float = 0.0) -> tuple[float, float]:
        x = origin_x + (col - row) * dx
        y = origin_y + (col + row) * dy - z
        return x, y

    def fmt_pts(pts: list[tuple[float, float]]) -> str:
        return " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)

    stars_svg: list[str] = []
    for i in range(65):
        sx = (i * 197 + 43) % 1180 + 10
        sy = (i * 89 + 29) % 210 + 14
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
            mx, my = iso_point(d.col + 0.5, -1.05, 0)
            month_labels_svg.append(
                f'<text x="{mx:.1f}" y="{my:.1f}" text-anchor="middle" '
                f'font-family="\'Segoe UI\', system-ui, sans-serif" font-size="11" '
                f'font-weight="600" fill="#94a3b8">{parsed.strftime("%b")}</text>'
            )

    base_pads_svg: list[str] = []
    hello_svg: list[str] = []
    github_tiles_svg: list[str] = []
    buildings_svg: list[str] = []

    for d in sorted(days, key=lambda item: (item.col + item.row, item.col)):
        c0 = d.col + (1.0 - pad_scale) / 2.0
        r0 = d.row + (1.0 - pad_scale) / 2.0
        c1 = c0 + pad_scale
        r1 = r0 + pad_scale

        flat_pts = [
            iso_point(c0, r0, 0),
            iso_point(c1, r0, 0),
            iso_point(c1, r1, 0),
            iso_point(c0, r1, 0),
        ]

        # Layer 1: Dark cosmic base pad
        base_pads_svg.append(
            f'<polygon points="{fmt_pts(flat_pts)}" fill="#0d142b" '
            f'fill-opacity="0.86" stroke="#1e293b" stroke-width="0.6"/>'
        )

        # Layer 2: HELLO pixel cells (slightly raised glowing blocks)
        if (d.col, d.row) in hello_cells:
            hz = 12.0
            hp_top = [
                iso_point(c0, r0, hz),
                iso_point(c1, r0, hz),
                iso_point(c1, r1, hz),
                iso_point(c0, r1, hz),
            ]
            hp_left = [
                iso_point(c0, r1, hz),
                iso_point(c1, r1, hz),
                iso_point(c1, r1, 0),
                iso_point(c0, r1, 0),
            ]
            hp_right = [
                iso_point(c1, r1, hz),
                iso_point(c1, r0, hz),
                iso_point(c1, r0, 0),
                iso_point(c1, r1, 0),
            ]
            hello_color = "#38bdf8" if d.col < 24 else ("#a855f7" if d.col < 38 else "#22d3ee")
            hello_left = "#0284c7" if d.col < 24 else ("#7e22ce" if d.col < 38 else "#0891b2")
            hello_right = "#0c4a6e" if d.col < 24 else ("#3b0764" if d.col < 38 else "#164e63")
            hello_svg.append(
                f'<polygon points="{fmt_pts(hp_left)}" fill="{hello_left}"/>'
                f'<polygon points="{fmt_pts(hp_right)}" fill="{hello_right}"/>'
                f'<polygon points="{fmt_pts(hp_top)}" fill="{hello_color}" stroke="#e0f2fe" stroke-opacity="0.5" stroke-width="0.4"/>'
            )

        # Layer 3: Original flat GitHub contribution tiles
        if d.count > 0:
            gh_color = github_tile_color(d.level, d.count)
            github_tiles_svg.append(
                f'<polygon points="{fmt_pts(flat_pts)}" fill="{gh_color}" '
                f'stroke="#0b0f29" stroke-width="0.5"/>'
            )

            # Layer 4: 3D Cosmic Skyscraper anchored at its front-bottom corner (bx, by)
            bx, by = iso_point(c1, r1, 0)

            def rel(col: float, row: float, z: float) -> tuple[float, float]:
                px, py = iso_point(col, row, z)
                return px - bx, py - by

            h = skyscraper_height(d.count, max_count)
            top_c, left_c, right_c, win_c = tier_palette(d.level, d.count)

            p_top = [rel(c0, r0, h), rel(c1, r0, h), rel(c1, r1, h), rel(c0, r1, h)]
            p_left = [rel(c0, r1, h), rel(c1, r1, h), rel(c1, r1, 0), rel(c0, r1, 0)]
            p_right = [rel(c1, r1, h), rel(c1, r0, h), rel(c1, r0, 0), rel(c1, r1, 0)]

            delay_ms = d.col * 12
            parts = [
                f'<g transform="translate({bx:.1f},{by:.1f})">',
                f'<g class="elevate" style="animation-delay:{delay_ms}ms">',
                f'<title>{d.date}: {d.count} contribution{"s" if d.count != 1 else ""}</title>',
                f'<polygon points="{fmt_pts(p_left)}" fill="{left_c}" stroke="#070b1e" stroke-width="0.45"/>',
                f'<polygon points="{fmt_pts(p_right)}" fill="{right_c}" stroke="#070b1e" stroke-width="0.45"/>',
                f'<polygon points="{fmt_pts(p_top)}" fill="{top_c}" stroke="#f8fafc" stroke-opacity="0.35" stroke-width="0.45"/>',
            ]

            if h >= 24.0:
                floors = max(2, int((h - 8.0) // 11.0))
                for fl in range(1, floors):
                    z_w = fl * 11.0
                    if z_w >= h - 4.0:
                        break
                    lx1, ly1 = rel(c0 + 0.18, r1, z_w)
                    lx2, ly2 = rel(c1 - 0.18, r1, z_w)
                    rx1, ry1 = rel(c1, r1 - 0.18, z_w)
                    rx2, ry2 = rel(c1, r0 + 0.18, z_w)
                    parts.append(
                        f'<line x1="{lx1:.1f}" y1="{ly1:.1f}" x2="{lx2:.1f}" y2="{ly2:.1f}" '
                        f'stroke="{win_c}" stroke-opacity="0.72" stroke-width="1.3" stroke-dasharray="2.2 2.4"/>'
                        f'<line x1="{rx1:.1f}" y1="{ry1:.1f}" x2="{rx2:.1f}" y2="{ry2:.1f}" '
                        f'stroke="{win_c}" stroke-opacity="0.45" stroke-width="1.2" stroke-dasharray="2.0 2.5"/>'
                    )

            if d.level >= 3 or d.count >= 5:
                cx, cy_base = rel((c0 + c1) / 2.0, (r0 + r1) / 2.0, h)
                spire_h = 10.0 if d.level >= 4 or d.count >= 8 else 6.5
                beacon_color = "#fde047" if (d.level >= 4 or d.count >= 8) else "#22d3ee"
                parts.append(
                    f'<line x1="{cx:.1f}" y1="{cy_base:.1f}" x2="{cx:.1f}" y2="{cy_base - spire_h:.1f}" '
                    f'stroke="#e2e8f0" stroke-width="1.0"/>'
                    f'<circle class="beacon" cx="{cx:.1f}" cy="{cy_base - spire_h:.1f}" r="2.1" '
                    f'fill="{beacon_color}" filter="url(#glow)"/>'
                )

            parts.append("</g></g>")
            buildings_svg.append("".join(parts))

    # Legend mini-skyscrapers (bottom-right)
    legend_tiers = [
        ("0", 0.0, "#0d142b", "#0d142b", "#1e293b"),
        ("Low", 12.0, "#38bdf8", "#0284c7", "#0c4a6e"),
        ("Mid", 20.0, "#c084fc", "#7e22ce", "#3b0764"),
        ("High", 28.0, "#22d3ee", "#6366f1", "#1e1b4b"),
        ("Peak", 36.0, "#fde047", "#ec4899", "#581c87"),
    ]
    legend_svg: list[str] = []
    for idx, (label, lh, tc, lc, rc) in enumerate(legend_tiers):
        bx = 915 + idx * 52
        by = 532.0
        w = 8.0
        h_iso = 4.0
        if lh == 0:
            pts = [(bx, by - h_iso), (bx + w, by), (bx, by + h_iso), (bx - w, by)]
            legend_svg.append(
                f'<polygon points="{fmt_pts(pts)}" fill="{tc}" stroke="#334155" stroke-width="0.7"/>'
            )
        else:
            pt = [(bx, by - h_iso - lh), (bx + w, by - lh), (bx, by + h_iso - lh), (bx - w, by - lh)]
            pl = [(bx - w, by - lh), (bx, by + h_iso - lh), (bx, by + h_iso), (bx - w, by)]
            pr = [(bx, by + h_iso - lh), (bx + w, by - lh), (bx + w, by), (bx, by + h_iso)]
            legend_svg.append(
                f'<polygon points="{fmt_pts(pl)}" fill="{lc}"/>'
                f'<polygon points="{fmt_pts(pr)}" fill="{rc}"/>'
                f'<polygon points="{fmt_pts(pt)}" fill="{tc}"/>'
            )
        legend_svg.append(
            f'<text x="{bx}" y="547" text-anchor="middle" '
            f'font-family="\'Segoe UI\', system-ui, sans-serif" font-size="9.5" fill="#94a3b8">{label}</text>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 560" width="1200" height="560" role="img" aria-label="Cosmic Contribution Skyline for {username}">
  <defs>
    <linearGradient id="skyBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#030511"/>
      <stop offset="50%" stop-color="#0a0e29"/>
      <stop offset="100%" stop-color="#150b30"/>
    </linearGradient>
    <radialGradient id="horizonGlow" cx="50%" cy="62%" r="52%">
      <stop offset="0%" stop-color="#6366f1" stop-opacity="0.28"/>
      <stop offset="55%" stop-color="#a855f7" stop-opacity="0.12"/>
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

    /* Stage 1 (0% -> 24%): HELLO blocks visible, then collapse */
    .hello-layer {{
      transform-box: fill-box;
      transform-origin: center bottom;
      animation: helloSeq 14s ease-in-out infinite;
    }}
    /* Stage 2 (24% -> 46%): Original GitHub contribution tiles */
    .github-layer {{
      animation: githubSeq 14s ease-in-out infinite;
    }}
    /* Stage 3 (42% -> 94%): 3D Skyscrapers elevate from the ground */
    .elevate {{
      transform-origin: 0px 0px;
      animation: elevateSeq 14s cubic-bezier(0.22, 1, 0.36, 1) infinite;
    }}

    @keyframes helloSeq {{
      0%, 19% {{ opacity: 1; transform: scaleY(1); }}
      26%, 96% {{ opacity: 0; transform: scaleY(0.05); }}
      100% {{ opacity: 1; transform: scaleY(1); }}
    }}
    @keyframes githubSeq {{
      0%, 20% {{ opacity: 0; }}
      27%, 45% {{ opacity: 1; }}
      52%, 95% {{ opacity: 0.25; }}
      99%, 100% {{ opacity: 0; }}
    }}
    @keyframes elevateSeq {{
      0%, 40% {{ transform: scaleY(0); opacity: 0; }}
      43% {{ opacity: 1; }}
      56%, 89% {{ transform: scaleY(1); opacity: 1; }}
      96%, 100% {{ transform: scaleY(0); opacity: 0; }}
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

    <!-- Month Labels -->
    {''.join(month_labels_svg)}

    <!-- Layer 1: Base Cosmic Grid -->
    <g>{''.join(base_pads_svg)}</g>

    <!-- Layer 2: HELLO Contribution Intro -->
    <g class="hello-layer">{''.join(hello_svg)}</g>

    <!-- Layer 3: Original GitHub Contributions (Flat Grid) -->
    <g class="github-layer">{''.join(github_tiles_svg)}</g>

    <!-- Layer 4: 3D Isometric Cosmic Skyscrapers -->
    <g>{''.join(buildings_svg)}</g>

    <!-- Bottom Caption & Height Legend -->
    <text x="36" y="538" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5" fill="#94a3b8">HELLO  →  GitHub Contributions  →  3D Skyscrapers (height scales with daily commits)  •  Peak: {max_date} ({max_count})</text>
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

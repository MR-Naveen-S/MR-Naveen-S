"""Generate GitHub-green terminal profile & arcade contribution shooter SVGs.

Outputs:
1. assets/terminal-profile.svg  - neofetch-style ASCII avatar + system/resume specs
2. assets/arcade-contributions.svg - arcade starfighter shooting 1 bullet per contribution
"""

from __future__ import annotations

import datetime as dt
import html as html_mod
import io
import json
import os
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

USERNAME = os.environ.get("GITHUB_USERNAME", "MR-Naveen-S")
ROOT_DIR = Path(__file__).resolve().parent.parent
TERMINAL_OUT = ROOT_DIR / "assets" / "terminal-profile.svg"
ARCADE_OUT = ROOT_DIR / "assets" / "arcade-contributions.svg"


@dataclass(frozen=True)
class ContributionDay:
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
            "User-Agent": "github-arcade-generator",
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
        raw_html = resp.read().decode("utf-8")

    total_match = re.search(r"([\d,]+)\s+contributions?\s+in the last year", raw_html)
    total = int(total_match.group(1).replace(",", "")) if total_match else 0

    tooltip_counts: dict[str, int] = {}
    for elem_id, tip_text in re.findall(
        r'<tool-tip[^>]*for="([^"]+)"[^>]*>([^<]+)</tool-tip>', raw_html
    ):
        m = re.match(r"(\d+)\s+contributions?\s+on", tip_text.strip())
        tooltip_counts[elem_id] = int(m.group(1)) if m else 0

    days: list[ContributionDay] = []
    td_pattern = re.compile(
        r'<td[^>]*data-date="([^"]+)"[^>]*id="contribution-day-component-(\d+)-(\d+)"[^>]*data-level="(\d+)"[^>]*>'
    )
    for date_str, row_str, col_str, level_str in td_pattern.findall(raw_html):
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


def fetch_avatar_ascii(username: str, cols: int = 44, rows: int = 24) -> list[list[tuple[str, str]]]:
    """Convert the user's GitHub avatar into colored GitHub-green ASCII art."""
    url = f"https://github.com/{username}.png?size=200"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        img_bytes = resp.read()

    img = Image.open(io.BytesIO(img_bytes)).convert("L").resize((cols, rows))
    ramp = " .:-=+*#%@"
    grid: list[list[tuple[str, str]]] = []
    for y in range(rows):
        line: list[tuple[str, str]] = []
        for x in range(cols):
            val = img.getpixel((x, y))
            idx = min(len(ramp) - 1, int(val / 256 * len(ramp)))
            ch = ramp[idx]
            if val > 195:
                color = "#39d353"
            elif val > 140:
                color = "#26a641"
            elif val > 85:
                color = "#006d32"
            elif val > 40:
                color = "#0e4429"
            else:
                color = "#1b2430"
            line.append((ch, color))
        grid.append(line)
    return grid


def render_terminal_profile_svg(username: str, total: int, days: list[ContributionDay]) -> str:
    """Render a neofetch-style GitHub-green terminal profile SVG with ASCII portrait."""
    ascii_grid = fetch_avatar_ascii(username, cols=44, rows=24)
    active_days = sum(1 for d in days if d.count > 0)
    best_day = max(days, key=lambda d: d.count)

    ascii_svg: list[str] = []
    start_x = 34
    start_y = 76
    char_w = 8.4
    line_h = 14.5
    for r, row_chars in enumerate(ascii_grid):
        y = start_y + r * line_h
        # Group consecutive characters of same color into tspans for compact SVG
        spans: list[str] = []
        cur_color = row_chars[0][1]
        cur_buf: list[str] = []
        for ch, col in row_chars:
            if col == cur_color:
                cur_buf.append(ch)
            else:
                spans.append(f'<tspan fill="{cur_color}">{html_mod.escape("".join(cur_buf))}</tspan>')
                cur_color = col
                cur_buf = [ch]
        if cur_buf:
            spans.append(f'<tspan fill="{cur_color}">{html_mod.escape("".join(cur_buf))}</tspan>')
        ascii_svg.append(
            f'<text x="{start_x}" y="{y:.1f}" xml:space="preserve" '
            f'font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="13">{"".join(spans)}</text>'
        )

    specs = [
        ("Degree", "B.E. Computer Science &amp; Eng (2024–2028)"),
        ("Host", "KPR Institute of Engineering &amp; Tech"),
        ("CGPA", "9.05 / 10.0  (Top Performance Tier)"),
        ("Location", "Sulur / Coimbatore, Tamil Nadu"),
        ("Intern", "Starlit Steel · Level 1 Automation (4 wks)"),
        ("Languages", "C (Proficient) · Python · SQL · Java · JS"),
        ("Web &amp; UI", "HTML5 · CSS3 · Figma (15+ screen UI/UX)"),
        ("Analytics", "Power BI · QGIS · Tableau · MATLAB"),
        ("Certs", "NPTEL Industry 4.0 (Elite) · CCNA Mod 1"),
        ("Email", "nn9819687@gmail.com"),
        ("LinkedIn", "linkedin.com/in/naveen-s-a5bb17328"),
        ("GitHub", f"13 Repos · {total} Contribs · Peak {best_day.count}/day ({active_days}d)"),
    ]

    spec_lines: list[str] = [
        f'<text x="455" y="76" font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="14" font-weight="700" fill="#39d353">naveen<tspan fill="#e6edf3">@</tspan>kpriet</text>',
        '<text x="455" y="94" font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="12" fill="#30363d">------------------------------------------------------------</text>',
    ]
    for idx, (k, v) in enumerate(specs):
        sy = 116 + idx * 23
        dots = "." * max(2, 13 - len(html_mod.unescape(k)))
        spec_lines.append(
            f'<text x="455" y="{sy}" font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="13">'
            f'<tspan fill="#39d353" font-weight="700">{k}</tspan>'
            f'<tspan fill="#484f58"> {dots} </tspan>'
            f'<tspan fill="#e6edf3">{v}</tspan></text>'
        )

    swatches = ["#0d1117", "#0e4429", "#006d32", "#26a641", "#39d353", "#58a6ff", "#e6edf3"]
    swatch_svg = "".join(
        f'<rect x="{455 + i * 28}" y="400" width="24" height="14" rx="2" fill="{c}" stroke="#30363d" stroke-width="0.6"/>'
        for i, c in enumerate(swatches)
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 440" width="1100" height="440" role="img" aria-label="Naveen S Terminal Profile">
  <defs>
    <clipPath id="termClip">
      <rect x="0" y="0" width="1100" height="440" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#termClip)">
    <rect width="1100" height="440" fill="#0d1117"/>
    <!-- Terminal Header -->
    <rect width="1100" height="36" fill="#161b22"/>
    <line x1="0" y1="36" x2="1100" y2="36" stroke="#30363d" stroke-width="1"/>
    <circle cx="20" cy="18" r="6" fill="#ff5f56"/>
    <circle cx="40" cy="18" r="6" fill="#ffbd2e"/>
    <circle cx="60" cy="18" r="6" fill="#27c93f"/>
    <text x="550" y="22" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="12.5" fill="#8b949e">naveen@kpriet: ~/github-profile — neofetch</text>

    <!-- ASCII Avatar (Left) -->
    <g>{''.join(ascii_svg)}</g>

    <!-- System / Resume Specs (Right) -->
    <g>{''.join(spec_lines)}</g>
    {swatch_svg}

    <rect x="0.5" y="0.5" width="1099" height="439" rx="11.5" fill="none" stroke="#30363d" stroke-width="1"/>
  </g>
</svg>
"""


def github_green(level: int, count: int) -> str:
    """Official GitHub dark-mode contribution green palette."""
    if count <= 0:
        return "#161b22"
    if level >= 4 or count >= 8:
        return "#39d353"
    if level == 3 or count >= 5:
        return "#26a641"
    if level == 2 or count >= 3:
        return "#006d32"
    return "#0e4429"


def render_arcade_contributions_svg(username: str, total: int, days: list[ContributionDay]) -> str:
    """Render a clean GitHub-green contribution grid with a starfighter shooting 1 bullet per commit."""
    grid_x0 = 60.0
    grid_y0 = 40.0
    col_step = 17.6
    row_step = 20.5
    cell_w = 13.5
    cell_h = 13.5
    ship_y = 222.0

    # Group active cells by column (left-to-right), firing bottom-to-top within each column
    active_cells = sorted([d for d in days if d.count > 0], key=lambda d: (d.col, -d.row))
    cols_map: dict[int, list[ContributionDay]] = {}
    for d in active_cells:
        cols_map.setdefault(d.col, []).append(d)
    active_cols = sorted(cols_map.keys())

    loop_sec = 22.0
    start_pct = 3.0
    end_pct = 90.0

    # Allocate time per column: travel time to column + firing time for each cell in column
    col_records: list[tuple[int, float, list[tuple[ContributionDay, float]]]] = []
    prev_col = active_cols[0] if active_cols else 0
    total_units = 0.0
    for c in active_cols:
        travel_u = 0.8 + abs(c - prev_col) * 0.25 if c != prev_col else 0.4
        cell_units = [(d, 1.0 + min(d.count, 25) * 0.40) for d in cols_map[c]]
        fire_u = sum(u for _, u in cell_units)
        col_records.append((c, travel_u, cell_units))
        total_units += travel_u + fire_u
        prev_col = c

    total_units = max(total_units, 1.0)
    scale = (end_pct - start_pct) / total_units

    cell_timings: dict[tuple[int, int], tuple[float, float]] = {}
    first_cx = grid_x0 + (active_cols[0] if active_cols else 0) * col_step + cell_w / 2.0
    ship_keyframes: list[tuple[float, float]] = [(0.0, first_cx)]

    cur_pct = start_pct
    for c, travel_u, cell_units in col_records:
        cx = grid_x0 + c * col_step + cell_w / 2.0
        arrive_pct = cur_pct + travel_u * scale
        ship_keyframes.append((arrive_pct, cx))
        cur_pct = arrive_pct

        for d, u in cell_units:
            t0 = cur_pct
            t1 = cur_pct + u * scale
            cell_timings[(d.col, d.row)] = (t0, t1)
            cur_pct = t1

        # Hold steady at cx until the last bullet in this column finishes
        if cur_pct > ship_keyframes[-1][0] + 0.02:
            ship_keyframes.append((cur_pct, cx))

    # Smoothly glide back to the first active column at the end of the wave
    ship_keyframes.append((97.5, first_cx))
    ship_keyframes.append((100.0, first_cx))

    # Deduplicate / enforce strictly increasing percentages
    clean_kf: list[tuple[float, float]] = []
    for pct, sx in ship_keyframes:
        if not clean_kf or pct > clean_kf[-1][0] + 0.01:
            clean_kf.append((pct, sx))

    ship_kf_css = "\n".join(
        f"      {pct:.2f}% {{ transform: translate({sx:.1f}px, {ship_y:.1f}px); }}"
        for pct, sx in clean_kf
    )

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
            month_labels_svg.append(
                f'<text x="{mx:.1f}" y="{grid_y0 - 10:.1f}" '
                f'font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="11" fill="#8b949e">{parsed.strftime("%b")}</text>'
            )

    day_labels_svg = []
    for r, label in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        ly = grid_y0 + r * row_step + 10.5
        day_labels_svg.append(
            f'<text x="{grid_x0 - 10:.1f}" y="{ly:.1f}" text-anchor="end" '
            f'font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="11" fill="#8b949e">{label}</text>'
        )

    cells_svg: list[str] = []
    bullets_svg: list[str] = []
    bursts_svg: list[str] = []
    extra_css: list[str] = []

    for d in days:
        x = grid_x0 + d.col * col_step
        y = grid_y0 + d.row * row_step

        cells_svg.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="2.5" '
            f'fill="#161b22" stroke="#21262d" stroke-width="0.6"/>'
        )

        if d.count <= 0:
            continue

        t0, t1 = cell_timings[(d.col, d.row)]
        color = github_green(d.level, d.count)
        cid = f"c_{d.col}_{d.row}"
        cx = x + cell_w / 2.0
        target_y = y + cell_h / 2.0

        # Active green block: crushes inward (squash + shatter) when the final bullet hits
        cells_svg.append(
            f'<g transform="translate({cx:.1f},{target_y:.1f})">'
            f'<rect class="{cid}" x="{-cell_w / 2:.1f}" y="{-cell_h / 2:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="2.5" '
            f'fill="{color}">'
            f'<title>{d.date}: {d.count} contribution{"s" if d.count != 1 else ""}</title></rect></g>'
        )

        hit_pct = max(t0 + 0.05, t1 - 0.12)
        crush_end = min(95.5, t1 + 0.35)
        extra_css.append(
            f".{cid} {{ transform-origin: 0px 0px; animation: kf_{cid} {loop_sec:.1f}s linear infinite; }}\n"
            f"@keyframes kf_{cid} {{\n"
            f"  0%, {max(0.0, t0):.2f}% {{ opacity: 1; fill: {color}; transform: scale(1, 1); }}\n"
            f"  {max(0.0, hit_pct - 0.12):.2f}% {{ opacity: 1; fill: #a7f3d0; transform: scale(1.18, 0.55); }}\n"
            f"  {t1:.2f}% {{ opacity: 0.85; fill: #ffffff; transform: scale(1.35, 0.18); }}\n"
            f"  {crush_end:.2f}%, 96% {{ opacity: 0; transform: scale(0.1, 0.1); }}\n"
            f"  99%, 100% {{ opacity: 1; fill: {color}; transform: scale(1, 1); }}\n"
            f"}}"
        )

        # Crush into 6 independent tumbling pixel pieces flying outward from (cx, target_y)
        pieces_spec = [
            (-3.5, -3.5, 4.5, 4.5, -18, -16, -145),
            (0.5, -3.5, 4.5, 4.0, 19, -15, 135),
            (-4.0, 0.5, 4.0, 4.5, -24, 6, -95),
            (0.5, 0.5, 4.5, 4.5, 23, 8, 115),
            (-2.0, -1.0, 3.5, 3.5, -11, 22, -165),
            (-1.0, 1.5, 3.5, 3.5, 12, 24, 155),
        ]
        fx_end = min(96.5, t1 + 3.2)
        fx_mid = min(96.0, t1 + 1.1)
        piece_elems: list[str] = [
            f'<circle class="ring_{d.col}_{d.row}" cx="0" cy="0" r="8" fill="none" stroke="#39d353" stroke-width="1.4"/>'
        ]
        extra_css.append(
            f".ring_{d.col}_{d.row} {{ transform-origin: 0px 0px; animation: kf_ring_{d.col}_{d.row} {loop_sec:.1f}s ease-out infinite; opacity: 0; }}\n"
            f"@keyframes kf_ring_{d.col}_{d.row} {{\n"
            f"  0%, {max(0.0, hit_pct - 0.05):.2f}% {{ opacity: 0; transform: scale(0.3); }}\n"
            f"  {t1:.2f}% {{ opacity: 0.9; transform: scale(0.9); }}\n"
            f"  {fx_mid:.2f}%, 100% {{ opacity: 0; transform: scale(2.1); }}\n"
            f"}}"
        )
        for p_idx, (px, py, pw, ph, vx, vy, rot) in enumerate(pieces_spec):
            pid = f"p_{d.col}_{d.row}_{p_idx}"
            pcol = "#a7f3d0" if p_idx in (1, 4) else color
            piece_elems.append(
                f'<rect class="{pid}" x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="0.6" fill="{pcol}"/>'
            )
            extra_css.append(
                f".{pid} {{ transform-origin: 0px 0px; animation: kf_{pid} {loop_sec:.1f}s cubic-bezier(0.16, 1, 0.3, 1) infinite; opacity: 0; }}\n"
                f"@keyframes kf_{pid} {{\n"
                f"  0%, {max(0.0, hit_pct - 0.02):.2f}% {{ opacity: 0; transform: translate(0px, 0px) rotate(0deg) scale(1); }}\n"
                f"  {t1:.2f}% {{ opacity: 1; transform: translate({vx * 0.35:.1f}px, {vy * 0.35:.1f}px) rotate({rot * 0.35:.0f}deg) scale(1); }}\n"
                f"  {fx_mid:.2f}% {{ opacity: 0.9; transform: translate({vx * 0.78:.1f}px, {vy * 0.78:.1f}px) rotate({rot * 0.75:.0f}deg) scale(0.85); }}\n"
                f"  {fx_end:.2f}%, 100% {{ opacity: 0; transform: translate({vx:.1f}px, {vy + 6:.1f}px) rotate({rot:.0f}deg) scale(0.25); }}\n"
                f"}}"
            )
        bursts_svg.append(f'<g transform="translate({cx:.1f},{target_y:.1f})">{"".join(piece_elems)}</g>')

        bullet_span = max(0.25, (t1 - t0) * 0.85)
        n_bullets = d.count
        for b_idx in range(n_bullets):
            frac = b_idx / max(1, n_bullets)
            bt0 = t0 + frac * bullet_span
            bt1 = min(t1, bt0 + 0.75)
            bid = f"b_{d.col}_{d.row}_{b_idx}"
            bullets_svg.append(
                f'<rect class="{bid}" x="{cx - 1.5:.1f}" y="0" width="3" height="9" rx="1.5" fill="#39d353"/>'
            )
            extra_css.append(
                f".{bid} {{ animation: kf_{bid} {loop_sec:.1f}s linear infinite; opacity: 0; }}\n"
                f"@keyframes kf_{bid} {{\n"
                f"  0%, {max(0.0, bt0 - 0.05):.2f}% {{ opacity: 0; transform: translateY({ship_y - 16:.1f}px); }}\n"
                f"  {bt0:.2f}% {{ opacity: 1; transform: translateY({ship_y - 16:.1f}px); }}\n"
                f"  {bt1:.2f}% {{ opacity: 1; transform: translateY({target_y:.1f}px); }}\n"
                f"  {min(99.9, bt1 + 0.15):.2f}%, 100% {{ opacity: 0; transform: translateY({target_y:.1f}px); }}\n"
                f"}}"
            )

    legend_colors = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    legend_svg = "".join(
        f'<rect x="{882 + i * 16}" y="191" width="11" height="11" rx="2" fill="{c}" stroke="#30363d" stroke-width="0.5"/>'
        for i, c in enumerate(legend_colors)
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1016 246" width="1016" height="246" role="img" aria-label="GitHub Green Contribution Shooter">
  <defs>
    <filter id="greenGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.2" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <clipPath id="arcadeClip">
      <rect x="0" y="0" width="1016" height="246" rx="10"/>
    </clipPath>
  </defs>

  <style>
    .ship {{
      animation: shipMove {loop_sec:.1f}s linear infinite;
    }}
    .thruster {{
      animation: thrust 0.22s ease-in-out infinite alternate;
    }}
    @keyframes thrust {{
      0% {{ opacity: 0.75; transform: scaleY(0.85); }}
      100% {{ opacity: 1; transform: scaleY(1.2); }}
    }}
    @keyframes shipMove {{
{ship_kf_css}
    }}
    {chr(10).join(extra_css)}
  </style>

  <g clip-path="url(#arcadeClip)">
    <rect width="1016" height="246" fill="#0d1117"/>

    {''.join(month_labels_svg)}
    {''.join(day_labels_svg)}
    <g>{''.join(cells_svg)}</g>

    <text x="874" y="200" text-anchor="end" font-family="'Cascadia Code', 'Consolas', monospace" font-size="10.5" fill="#8b949e">Less</text>
    {legend_svg}
    <text x="966" y="200" font-family="'Cascadia Code', 'Consolas', monospace" font-size="10.5" fill="#8b949e">More</text>

    <g filter="url(#greenGlow)">{''.join(bullets_svg)}</g>
    <g filter="url(#greenGlow)">{''.join(bursts_svg)}</g>

    <!-- Twin-engine delta-wing arcade starfighter -->
    <g class="ship">
      <!-- Twin plasma thrusters -->
      <g class="thruster" style="transform-origin:0px 10px;">
        <polygon points="-7,10 -3.5,10 -5.2,19" fill="#39d353"/>
        <polygon points="3.5,10 7,10 5.2,19" fill="#39d353"/>
      </g>
      <!-- Swept outer delta wings -->
      <polygon points="0,-16 -17,8 -13,11 -6,7 6,7 13,11 17,8" fill="#8b949e" stroke="#30363d" stroke-width="0.7"/>
      <!-- Inner armored fuselage -->
      <polygon points="0,-18 -6,4 -4,11 4,11 6,4" fill="#e6edf3" stroke="#39d353" stroke-width="0.8"/>
      <!-- Wingtip laser cannons -->
      <rect x="-13.5" y="-1" width="2.2" height="9" rx="0.8" fill="#39d353"/>
      <rect x="11.3" y="-1" width="2.2" height="9" rx="0.8" fill="#39d353"/>
      <!-- Neon wing trim -->
      <line x1="-11" y1="6" x2="-5" y2="-4" stroke="#39d353" stroke-width="1.2"/>
      <line x1="11" y1="6" x2="5" y2="-4" stroke="#39d353" stroke-width="1.2"/>
      <!-- Emerald cockpit canopy -->
      <polygon points="0,-10 -2.6,1 2.6,1" fill="#26a641" stroke="#a7f3d0" stroke-width="0.6"/>
      <!-- Engine nacelles -->
      <rect x="-7" y="6" width="3.5" height="5" rx="0.8" fill="#21262d" stroke="#39d353" stroke-width="0.5"/>
      <rect x="3.5" y="6" width="3.5" height="5" rx="0.8" fill="#21262d" stroke="#39d353" stroke-width="0.5"/>
    </g>

    <rect x="0.5" y="0.5" width="1015" height="245" rx="9.5" fill="none" stroke="#30363d" stroke-width="1"/>
  </g>
</svg>
"""


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    result = fetch_via_graphql(USERNAME, token) if token else None
    if result is None:
        total, days = fetch_via_public_page(USERNAME)
    else:
        total, days = result

    TERMINAL_OUT.parent.mkdir(parents=True, exist_ok=True)
    TERMINAL_OUT.write_text(render_terminal_profile_svg(USERNAME, total, days), encoding="utf-8")
    ARCADE_OUT.write_text(render_arcade_contributions_svg(USERNAME, total, days), encoding="utf-8")
    print(f"Generated {TERMINAL_OUT} and {ARCADE_OUT} ({len(days)} days, {total} total contributions)")


if __name__ == "__main__":
    main()

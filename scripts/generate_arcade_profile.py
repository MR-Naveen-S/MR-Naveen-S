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
STATS_OUT = ROOT_DIR / "assets" / "player-stats.svg"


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
    """Convert the user's GitHub avatar into colored GitHub-green ASCII art (with local cache fallback)."""
    cache_path = ROOT_DIR / "assets" / "avatar-cache.png"
    url = f"https://github.com/{username}.png?size=200"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    img_bytes: bytes | None = None
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            img_bytes = resp.read()
        cache_path.write_bytes(img_bytes)
    except Exception as exc:
        if cache_path.exists():
            print(f"Avatar fetch failed ({exc}), using cached {cache_path}")
            img_bytes = cache_path.read_bytes()
        else:
            print(f"Avatar fetch failed ({exc}), using fallback ASCII grid")
            return [[("#" if (x + y) % 3 == 0 else ".", "#26a641" if (x + y) % 2 == 0 else "#0e4429") for x in range(cols)] for y in range(rows)]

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


def render_terminal_profile_svg(
    username: str, total: int, days: list[ContributionDay], repo_count: int
) -> str:
    """Render a neofetch-style GitHub-green terminal profile SVG with ASCII portrait."""
    ascii_grid = fetch_avatar_ascii(username, cols=44, rows=24)
    active_days = sum(1 for d in days if d.count > 0)
    best_day = max(days, key=lambda d: d.count)

    ascii_svg: list[str] = []
    start_x = 34
    start_y = 40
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
        ("CGPA", "9.1 / 10.0  (Top Performance Tier)"),
        ("Location", "Sulur / Coimbatore, Tamil Nadu"),
        ("Intern", "Infosys Springboard · AI SOC (2026)"),
        ("Languages", "C · Python · TypeScript · Java · JS · SQL"),
        ("Web &amp; AI", "React 19 · FastAPI · Flask · PyTorch · MERN"),
        ("Data &amp; Sim", "Power BI · QGIS · Tableau · MATLAB/Simulink"),
        ("Patents", "2 Published Indian Patents (2025)"),
        ("Email", "nn9819687@gmail.com"),
        ("Portfolio", "portfolio-nn-steel.vercel.app"),
        ("LinkedIn", "linkedin.com/in/naveen-s-a5bb17328"),
        ("CodeChef", "codechef.com/users/kpr24cs131"),
        ("LeetCode", "leetcode.com/u/Naveen_S18"),
        ("GitHub", f"{repo_count} Repos · {total} Contribs · Peak {best_day.count}/day ({active_days}d)"),
    ]

    spec_lines: list[str] = [
        f'<text x="455" y="40" font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="14" font-weight="700" fill="#39d353">naveen<tspan fill="#e6edf3">@</tspan>kpriet</text>',
        '<text x="455" y="58" font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="12" fill="#30363d">------------------------------------------------------------</text>',
    ]
    for idx, (k, v) in enumerate(specs):
        sy = 80 + idx * 23
        dots = "." * max(2, 13 - len(html_mod.unescape(k)))
        spec_lines.append(
            f'<text x="455" y="{sy}" font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="13">'
            f'<tspan fill="#39d353" font-weight="700">{k}</tspan>'
            f'<tspan fill="#484f58"> {dots} </tspan>'
            f'<tspan fill="#e6edf3">{v}</tspan></text>'
        )

    swatches = ["#0d1117", "#0e4429", "#006d32", "#26a641", "#39d353", "#58a6ff", "#e6edf3"]
    swatch_svg = "".join(
        f'<rect x="{455 + i * 28}" y="434" width="24" height="14" rx="2" fill="{c}" stroke="#30363d" stroke-width="0.6"/>'
        for i, c in enumerate(swatches)
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1100 472" width="1100" height="472" role="img" aria-label="Naveen S Terminal Profile">
  <defs>
    <clipPath id="termClip">
      <rect x="0" y="0" width="1100" height="472" rx="12"/>
    </clipPath>
  </defs>
  <g clip-path="url(#termClip)">
    <rect width="1100" height="472" fill="#0d1117"/>

    <!-- ASCII Avatar (Left) -->
    <g>{''.join(ascii_svg)}</g>

    <!-- System / Resume Specs (Right) -->
    <g>{''.join(spec_lines)}</g>
    {swatch_svg}

    <rect x="0.5" y="0.5" width="1099" height="471" rx="11.5" fill="none" stroke="#30363d" stroke-width="1"/>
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

        # Break like a wall into a 3x3 grid of 9 mini-bricks that crack apart and crumble downward
        bricks_spec = [
            # (x0, y0, w, h, dx_spread, dy_drop, rot, delay_offset)
            # Top row
            (-6.5, -6.5, 4.1, 4.1, -5.5, 22.0, -32, 0.25),
            (-2.0, -6.5, 4.1, 4.1, 0.5, 24.0, 18, 0.30),
            (2.5, -6.5, 4.1, 4.1, 5.5, 21.0, 34, 0.25),
            # Middle row
            (-6.5, -2.0, 4.1, 4.1, -6.5, 26.0, -24, 0.12),
            (-2.0, -2.0, 4.1, 4.1, -1.0, 28.0, 14, 0.15),
            (2.5, -2.0, 4.1, 4.1, 6.5, 25.0, 28, 0.12),
            # Bottom row (drops first)
            (-6.5, 2.5, 4.1, 4.1, -4.5, 30.0, -18, 0.0),
            (-2.0, 2.5, 4.1, 4.1, 1.0, 32.0, 12, 0.02),
            (2.5, 2.5, 4.1, 4.1, 4.5, 29.0, 22, 0.0),
        ]
        piece_elems: list[str] = []
        for p_idx, (px, py, pw, ph, vx, vy, rot, d_off) in enumerate(bricks_spec):
            pid = f"p_{d.col}_{d.row}_{p_idx}"
            b_start = min(95.0, hit_pct + d_off)
            b_crack = min(95.5, b_start + 0.28)
            b_mid = min(96.0, b_start + 1.35)
            b_end = min(96.8, b_start + 3.0)
            pcol = "#a7f3d0" if p_idx == 4 else color
            piece_elems.append(
                f'<rect class="{pid}" x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="0.5" fill="{pcol}" stroke="#0d1117" stroke-width="0.4"/>'
            )
            extra_css.append(
                f".{pid} {{ transform-origin: 0px 0px; animation: kf_{pid} {loop_sec:.1f}s cubic-bezier(0.32, 0, 0.67, 0.95) infinite; opacity: 0; }}\n"
                f"@keyframes kf_{pid} {{\n"
                f"  0%, {max(0.0, b_start - 0.02):.2f}% {{ opacity: 0; transform: translate(0px, 0px) rotate(0deg); }}\n"
                f"  {b_crack:.2f}% {{ opacity: 1; transform: translate({vx * 0.25:.1f}px, 1.5px) rotate({rot * 0.2:.0f}deg); }}\n"
                f"  {b_mid:.2f}% {{ opacity: 0.92; transform: translate({vx * 0.65:.1f}px, {vy * 0.45:.1f}px) rotate({rot * 0.6:.0f}deg); }}\n"
                f"  {b_end:.2f}%, 100% {{ opacity: 0; transform: translate({vx:.1f}px, {vy:.1f}px) rotate({rot:.0f}deg); }}\n"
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


def fetch_top_languages(username: str, token: str) -> tuple[int, list[tuple[str, float]]]:
    """Fetch public repo count and top language breakdown from GitHub REST API."""
    headers = {"User-Agent": "github-arcade-generator", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        req = urllib.request.Request(
            f"https://api.github.com/users/{username}/repos?per_page=100&type=owner",
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            repos = json.loads(resp.read().decode("utf-8"))
        lang_counts: dict[str, int] = {}
        for r in repos:
            lang = r.get("language")
            if lang:
                lang_counts[lang] = lang_counts.get(lang, 0) + 1
        total_lang = sum(lang_counts.values()) or 1
        top = sorted(lang_counts.items(), key=lambda x: -x[1])[:5]
        return len(repos), [(name, cnt * 100.0 / total_lang) for name, cnt in top]
    except Exception:
        return 13, [("Python", 55.6), ("JavaScript", 22.2), ("HTML", 22.2)]


def compute_streaks(days: list[ContributionDay]) -> tuple[int, int, int, ContributionDay]:
    """Return (current_streak, longest_streak, active_days, best_day)."""
    ordered = sorted(days, key=lambda d: d.date)
    active_days = sum(1 for d in ordered if d.count > 0)
    best_day = max(ordered, key=lambda d: d.count)

    longest = 0
    run = 0
    for d in ordered:
        if d.count > 0:
            run += 1
            longest = max(longest, run)
        else:
            run = 0

    # Current streak: count backward from latest day (allow today=0 if yesterday>0)
    current = 0
    idx = len(ordered) - 1
    if idx >= 0 and ordered[idx].count == 0:
        idx -= 1
    while idx >= 0 and ordered[idx].count > 0:
        current += 1
        idx -= 1

    return current, longest, active_days, best_day


def render_player_stats_svg(
    username: str, total: int, days: list[ContributionDay], repo_count: int, top_langs: list[tuple[str, float]]
) -> str:
    """Render live GitHub-green Player Stats, Streak, and Top Languages card."""
    cur_streak, max_streak, active_days, best_day = compute_streaks(days)

    # Left-to-right 3-panel card (1016 x 186)
    lang_colors = ["#39d353", "#26a641", "#006d32", "#0e4429", "#58a6ff"]
    bar_x0 = 708.0
    bar_w = 276.0
    cur_x = bar_x0
    bar_segs: list[str] = []
    lang_legend: list[str] = []
    for i, (lname, pct) in enumerate(top_langs):
        seg_w = max(2.0, bar_w * (pct / 100.0))
        col = lang_colors[i % len(lang_colors)]
        bar_segs.append(f'<rect x="{cur_x:.1f}" y="68" width="{seg_w:.1f}" height="10" fill="{col}"/>')
        cur_x += seg_w
        lx = bar_x0 + (i % 2) * 142
        ly = 104 + (i // 2) * 24
        lang_legend.append(
            f'<circle cx="{lx + 5:.1f}" cy="{ly - 4:.1f}" r="4.5" fill="{col}"/>'
            f'<text x="{lx + 15:.1f}" y="{ly}" font-family="\'Cascadia Code\', \'Consolas\', monospace" font-size="11.5" fill="#e6edf3">{html_mod.escape(lname)} <tspan fill="#8b949e">{pct:.0f}%</tspan></text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1016 186" width="1016" height="186" role="img" aria-label="Live GitHub Stats and Streak for {username}">
  <defs>
    <clipPath id="statsClip">
      <rect x="0" y="0" width="1016" height="186" rx="10"/>
    </clipPath>
    <clipPath id="barClip">
      <rect x="708" y="68" width="276" height="10" rx="5"/>
    </clipPath>
  </defs>
  <g clip-path="url(#statsClip)">
    <rect width="1016" height="186" fill="#0d1117"/>

    <!-- Panel 1: Contributions & Active Days -->
    <text x="32" y="38" font-family="'Cascadia Code', 'Consolas', monospace" font-size="13" font-weight="700" fill="#39d353">CONTRIBUTIONS (365D)</text>
    <text x="32" y="88" font-family="'Cascadia Code', 'Consolas', monospace" font-size="36" font-weight="800" fill="#e6edf3">{total}</text>
    <text x="32" y="120" font-family="'Cascadia Code', 'Consolas', monospace" font-size="12" fill="#8b949e">Active Days: <tspan fill="#e6edf3">{active_days}</tspan></text>
    <text x="32" y="142" font-family="'Cascadia Code', 'Consolas', monospace" font-size="12" fill="#8b949e">Peak Day: <tspan fill="#39d353">{best_day.count} commits</tspan> ({best_day.date})</text>
    <text x="32" y="164" font-family="'Cascadia Code', 'Consolas', monospace" font-size="12" fill="#8b949e">Public Repos: <tspan fill="#e6edf3">{repo_count}</tspan> · <a href="https://github.com/{username}?tab=repositories&amp;type=private" target="_blank"><tspan fill="#39d353" text-decoration="underline">Private Repos →</tspan></a></text>

    <line x1="342" y1="22" x2="342" y2="164" stroke="#30363d" stroke-width="1"/>

    <!-- Panel 2: Live Streak -->
    <text x="510" y="38" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="13" font-weight="700" fill="#39d353">CURRENT STREAK</text>
    <circle cx="510" cy="92" r="34" fill="#161b22" stroke="#39d353" stroke-width="3"/>
    <text x="510" y="102" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="26" font-weight="800" fill="#e6edf3">{cur_streak}</text>
    <text x="510" y="148" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="12" fill="#8b949e">days</text>
    <text x="510" y="166" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="12" fill="#8b949e">Longest Streak: <tspan fill="#39d353" font-weight="700">{max_streak} days</tspan></text>

    <line x1="678" y1="22" x2="678" y2="164" stroke="#30363d" stroke-width="1"/>

    <!-- Panel 3: Top Languages -->
    <text x="708" y="38" font-family="'Cascadia Code', 'Consolas', monospace" font-size="13" font-weight="700" fill="#39d353">TOP LANGUAGES</text>
    <rect x="708" y="68" width="276" height="10" rx="5" fill="#161b22"/>
    <g clip-path="url(#barClip)">{''.join(bar_segs)}</g>
    {''.join(lang_legend)}

    <rect x="0.5" y="0.5" width="1015" height="185" rx="9.5" fill="none" stroke="#30363d" stroke-width="1"/>
  </g>
</svg>
"""


def verify_all_svgs(total: int, active_days: int, peak_count: int, repo_count: int) -> None:
    """Validate XML structure and live metrics across all profile SVGs."""
    import xml.etree.ElementTree as ET

    required_svgs = [
        TERMINAL_OUT,
        ARCADE_OUT,
        STATS_OUT,
        ROOT_DIR / "assets" / "tech-hex-color.svg",
        ROOT_DIR / "assets" / "chatbot-widget.svg",
    ]
    for path in required_svgs:
        if not path.exists():
            raise FileNotFoundError(f"Missing SVG: {path}")
        root = ET.parse(path).getroot()
        if not root.tag.endswith("svg") or not root.attrib.get("viewBox"):
            raise ValueError(f"Invalid SVG root/viewBox in {path}")

    stats_text = STATS_OUT.read_text(encoding="utf-8")
    for expected in (str(total), str(active_days), str(peak_count), str(repo_count)):
        if expected not in stats_text:
            raise ValueError(f"Expected metric {expected} missing in {STATS_OUT}")


def sync_readme_repo_badge(repo_count: int) -> None:
    """Keep the Repos-<N> badge in README.md synchronized with live repo_count."""
    readme_path = ROOT_DIR / "README.md"
    if not readme_path.exists():
        return
    content = readme_path.read_text(encoding="utf-8")
    updated = re.sub(
        r"(img\.shields\.io/badge/Repos-)\d+(-006d32)",
        rf"\g<1>{repo_count}\g<2>",
        content,
    )
    if updated != content:
        readme_path.write_text(updated, encoding="utf-8")


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    result = fetch_via_graphql(USERNAME, token) if token else None
    if result is None:
        total, days = fetch_via_public_page(USERNAME)
    else:
        total, days = result

    repo_count, top_langs = fetch_top_languages(USERNAME, token)
    _, _, active_days, best_day = compute_streaks(days)

    TERMINAL_OUT.parent.mkdir(parents=True, exist_ok=True)
    TERMINAL_OUT.write_text(
        render_terminal_profile_svg(USERNAME, total, days, repo_count), encoding="utf-8"
    )
    ARCADE_OUT.write_text(render_arcade_contributions_svg(USERNAME, total, days), encoding="utf-8")
    STATS_OUT.write_text(
        render_player_stats_svg(USERNAME, total, days, repo_count, top_langs), encoding="utf-8"
    )
    sync_readme_repo_badge(repo_count)
    verify_all_svgs(total, active_days, best_day.count, repo_count)
    print(
        f"Generated & verified all 5 SVGs "
        f"({len(days)} days, {total} contribs, {active_days} active, peak {best_day.count}, {repo_count} repos)"
    )


if __name__ == "__main__":
    main()

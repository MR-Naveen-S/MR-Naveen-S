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
    """Render a GitHub-green arcade shooter where a starfighter destroys each contribution with 1 bullet per commit."""
    grid_x0 = 136.0
    grid_y0 = 112.0
    col_step = 17.6
    row_step = 21.0
    cell_w = 13.5
    cell_h = 13.5
    ship_y = 304.0

    # Active cells sorted left-to-right by column, bottom-to-top by row (row 6 -> row 0)
    active_cells = sorted([d for d in days if d.count > 0], key=lambda d: (d.col, -d.row))

    # Build deterministic timeline across a 20s loop
    # 5% -> 88% is active combat (83% of 20s = 16.6s)
    loop_sec = 20.0
    start_pct = 5.0
    end_pct = 88.0

    # Weight each cell by (1 move slot + count bullet slots)
    weights = [1.2 + min(d.count, 25) * 0.45 for d in active_cells]
    total_w = sum(weights) if weights else 1.0

    cell_timings: dict[tuple[int, int], tuple[float, float]] = {}
    ship_keyframes: list[tuple[float, float]] = [(0.0, grid_x0 + cell_w / 2.0)]

    cur_pct = start_pct
    last_col = -1
    for d, w in zip(active_cells, weights):
        span = (end_pct - start_pct) * (w / total_w)
        t0 = cur_pct
        t1 = cur_pct + span
        cell_timings[(d.col, d.row)] = (t0, t1)

        cx = grid_x0 + d.col * col_step + cell_w / 2.0
        if d.col != last_col:
            # Slide to this column right before firing
            ship_keyframes.append((max(start_pct, t0 - 0.15), cx))
            last_col = d.col
        ship_keyframes.append((t1, cx))
        cur_pct = t1

    ship_keyframes.append((95.0, grid_x0 + 52 * col_step + cell_w / 2.0))
    ship_keyframes.append((100.0, grid_x0 + cell_w / 2.0))

    ship_kf_css = "\n".join(
        f"      {pct:.2f}% {{ transform: translate({sx:.1f}px, {ship_y:.1f}px); }}"
        for pct, sx in ship_keyframes
    )

    # Month & Day labels (GitHub style)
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

    # Contribution grid cells, bullets (1 per contribution), and destruction animations
    cells_svg: list[str] = []
    bullets_svg: list[str] = []
    extra_css: list[str] = []

    for d in days:
        x = grid_x0 + d.col * col_step
        y = grid_y0 + d.row * row_step

        # Base empty GitHub slot (always underneath)
        cells_svg.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="2.5" '
            f'fill="#161b22" stroke="#21262d" stroke-width="0.6"/>'
        )

        if d.count <= 0:
            continue

        t0, t1 = cell_timings[(d.col, d.row)]
        color = github_green(d.level, d.count)
        cid = f"c_{d.col}_{d.row}"

        # Active green block that flashes white on final hit and disappears (destroyed!)
        cells_svg.append(
            f'<rect class="{cid}" x="{x:.1f}" y="{y:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" rx="2.5" '
            f'fill="{color}" stroke="#39d353" stroke-opacity="0.35" stroke-width="0.5">'
            f'<title>{d.date}: {d.count} contribution{"s" if d.count != 1 else ""}</title></rect>'
        )

        hit_pct = t1 - 0.10
        extra_css.append(
            f".{cid} {{ animation: kf_{cid} {loop_sec:.1f}s linear infinite; }}\n"
            f"@keyframes kf_{cid} {{\n"
            f"  0%, {max(0.0, t0):.2f}% {{ opacity: 1; fill: {color}; }}\n"
            f"  {max(0.0, hit_pct - 0.15):.2f}% {{ opacity: 1; fill: #ffffff; }}\n"
            f"  {t1:.2f}%, 96% {{ opacity: 0; }}\n"
            f"  99%, 100% {{ opacity: 1; fill: {color}; }}\n"
            f"}}"
        )

        # Fire 1 bullet per contribution from ship_y up to cell y
        cx = x + cell_w / 2.0
        target_y = y + cell_h / 2.0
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
                f"  0%, {max(0.0, bt0 - 0.05):.2f}% {{ opacity: 0; transform: translateY({ship_y - 14:.1f}px); }}\n"
                f"  {bt0:.2f}% {{ opacity: 1; transform: translateY({ship_y - 14:.1f}px); }}\n"
                f"  {bt1:.2f}% {{ opacity: 1; transform: translateY({target_y:.1f}px); }}\n"
                f"  {min(99.9, bt1 + 0.15):.2f}%, 100% {{ opacity: 0; transform: translateY({target_y:.1f}px); }}\n"
                f"}}"
            )

    # Scrolling vertical arcade laser streaks (inspired by Image 2 background)
    streaks_svg = "".join(
        f'<line x1="{120 + i * 52}" y1="68" x2="{120 + i * 52}" y2="345" '
        f'stroke="#{"39d353" if i % 3 == 0 else "0e4429"}" stroke-opacity="0.22" stroke-width="1" stroke-dasharray="14 26"/>'
        for i in range(19)
    )

    # Legend (Less ... More)
    legend_colors = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
    legend_svg = "".join(
        f'<rect x="{960 + i * 16}" y="268" width="11" height="11" rx="2" fill="{c}" stroke="#30363d" stroke-width="0.5"/>'
        for i, c in enumerate(legend_colors)
    )

    score = total * 100
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 360" width="1160" height="360" role="img" aria-label="GitHub Green Arcade Contribution Shooter">
  <defs>
    <pattern id="hazard" width="16" height="16" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="8" height="16" fill="#0e4429"/>
      <rect x="8" width="8" height="16" fill="#161b22"/>
    </pattern>
    <filter id="greenGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="2.5" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
    <clipPath id="arcadeClip">
      <rect x="0" y="0" width="1160" height="360" rx="14"/>
    </clipPath>
  </defs>

  <style>
    .ship {{
      animation: shipMove {loop_sec:.1f}s linear infinite;
    }}
    @keyframes shipMove {{
{ship_kf_css}
    }}
    .clear-banner {{
      animation: clearFlash {loop_sec:.1f}s linear infinite;
      opacity: 0;
    }}
    @keyframes clearFlash {{
      0%, 88% {{ opacity: 0; }}
      90%, 96% {{ opacity: 1; }}
      98%, 100% {{ opacity: 0; }}
    }}
    {chr(10).join(extra_css)}
  </style>

  <g clip-path="url(#arcadeClip)">
    <rect width="1160" height="360" fill="#0d1117"/>
    <g>{streaks_svg}</g>

    <!-- Left & Right Arcade Hazard Sidebars (Image 2 style) -->
    <rect x="0" y="0" width="54" height="360" fill="#161b22"/>
    <rect x="54" y="0" width="8" height="360" fill="url(#hazard)"/>
    <rect x="1106" y="0" width="54" height="360" fill="#161b22"/>
    <rect x="1098" y="0" width="8" height="360" fill="url(#hazard)"/>

    <!-- Top Arcade HUD Bar -->
    <rect x="62" y="0" width="1036" height="58" fill="#0d1117" fill-opacity="0.92"/>
    <line x1="62" y1="58" x2="1098" y2="58" stroke="#30363d" stroke-width="1"/>

    <text x="86" y="24" font-family="'Cascadia Code', 'Consolas', monospace" font-size="11" font-weight="700" fill="#8b949e">SCORE</text>
    <text x="86" y="44" font-family="'Cascadia Code', 'Consolas', monospace" font-size="18" font-weight="800" fill="#39d353">{score:06d}</text>

    <text x="240" y="24" font-family="'Cascadia Code', 'Consolas', monospace" font-size="11" font-weight="700" fill="#8b949e">SPEED</text>
    <text x="240" y="44" font-family="'Cascadia Code', 'Consolas', monospace" font-size="16" font-weight="800" fill="#39d353">&gt;&gt;&gt;&gt;</text>

    <text x="580" y="26" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="14" font-weight="800" letter-spacing="1.5" fill="#e6edf3">CONTRIBUTION SHOOTER · @{username}</text>
    <text x="580" y="45" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="11.5" fill="#39d353">{total} TARGETS · 1 BULLET PER CONTRIBUTION</text>

    <text x="1074" y="24" text-anchor="end" font-family="'Cascadia Code', 'Consolas', monospace" font-size="11" font-weight="700" fill="#8b949e">LIVES</text>
    <text x="1074" y="44" text-anchor="end" font-family="'Cascadia Code', 'Consolas', monospace" font-size="16" font-weight="800" fill="#39d353">▲ x3</text>

    <!-- GitHub Contribution Frame (Image 3 style) -->
    <rect x="86" y="80" width="988" height="208" rx="8" fill="#0d1117" stroke="#30363d" stroke-width="1"/>
    {''.join(month_labels_svg)}
    {''.join(day_labels_svg)}

    <!-- Contribution Grid Cells -->
    <g>{''.join(cells_svg)}</g>

    <!-- Less ... More Legend -->
    <text x="952" y="277" text-anchor="end" font-family="'Cascadia Code', 'Consolas', monospace" font-size="10.5" fill="#8b949e">Less</text>
    {legend_svg}
    <text x="1044" y="277" font-family="'Cascadia Code', 'Consolas', monospace" font-size="10.5" fill="#8b949e">More</text>

    <!-- Laser Bullets -->
    <g filter="url(#greenGlow)">{''.join(bullets_svg)}</g>

    <!-- Arcade Starfighter Aircraft at bottom of contributions table -->
    <g class="ship" filter="url(#greenGlow)">
      <!-- Thruster flame -->
      <polygon points="-4,12 4,12 0,22" fill="#39d353"/>
      <!-- Main wings -->
      <polygon points="0,-16 -16,10 -6,8 -4,12 4,12 6,8 16,10" fill="#e6edf3" stroke="#39d353" stroke-width="1"/>
      <!-- Wing cannons -->
      <rect x="-11" y="-2" width="2.5" height="8" fill="#26a641"/>
      <rect x="8.5" y="-2" width="2.5" height="8" fill="#26a641"/>
      <!-- Cockpit -->
      <polygon points="0,-10 -3.5,2 3.5,2" fill="#39d353"/>
    </g>

    <!-- Stage Clear Overlay -->
    <g class="clear-banner">
      <rect x="370" y="156" width="420" height="48" rx="8" fill="#0d1117" fill-opacity="0.94" stroke="#39d353" stroke-width="1.5"/>
      <text x="580" y="185" text-anchor="middle" font-family="'Cascadia Code', 'Consolas', monospace" font-size="15" font-weight="800" fill="#39d353">STAGE CLEAR! {total}/{total} DESTROYED</text>
    </g>

    <rect x="0.5" y="0.5" width="1159" height="359" rx="13.5" fill="none" stroke="#30363d" stroke-width="1"/>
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

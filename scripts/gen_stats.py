#!/usr/bin/env python3
"""Build the GitHub analytics cards shown on the profile README.

The cards copy the look of the popular summary cards (dark card, purple
accents, area chart, donuts, bars) but are rendered here, so they never break
because a third-party service is down.

Run by .github/workflows/stats.yml once a day, and by hand with:
    GITHUB_TOKEN=... python3 scripts/gen_stats.py
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import math
import os
import sys
import urllib.error
import urllib.request

USER = "Rodrigues011xbx"
EMAIL = "gabrielrodrigues.dev01@gmail.com"
API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = dt.timezone(dt.timedelta(hours=-3))

BG = "#0D1117"
PANEL = "#0D1117"
BORDER = "#30363D"
TEXT = "#C9D1D9"
MUTED = "#8B949E"
PURPLE = "#A371F7"
PURPLE_DIM = "#8957E5"
GREEN = "#7EE787"
BLUE = "#79C0FF"
ORANGE = "#FFA657"

LANG_COLORS = {
    "JavaScript": "#F1E05A", "TypeScript": "#3178C6", "HTML": "#E34C26",
    "CSS": "#563D7C", "Python": "#3572A5", "Java": "#B07219", "PHP": "#4F5D95",
    "C#": "#178600", "C++": "#F34B7D", "C": "#555555", "Shell": "#89E051",
    "Vue": "#41B883", "Dart": "#00B4AB", "Kotlin": "#A97BFF", "Go": "#00ADD8",
    "Ruby": "#701516", "Swift": "#F05138", "SQL": "#E38C00", "Lua": "#000080",
    "Jupyter Notebook": "#DA5B0B", "EJS": "#A91E50", "Handlebars": "#F7931E",
    "SCSS": "#C6538C", "Dockerfile": "#384D54", "HCL": "#844FBA",
}

HEAD = """<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="t">
  <title id="t">{title}</title>
  <rect x="0.75" y="0.75" width="{w2}" height="{h2}" rx="8" fill="{bg}" stroke="{border}"/>
"""

FONT = "Inter,'Segoe UI',system-ui,-apple-system,sans-serif"
MONO = "'JetBrains Mono','SF Mono',Menlo,Consolas,monospace"


def get_json(url: str, token: str | None, payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if payload else "GET")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-analytics")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if payload:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch(token: str | None):
    user = get_json(f"{API}/users/{USER}", token)

    repos, page = [], 1
    while True:
        batch = get_json(
            f"{API}/users/{USER}/repos?per_page=100&page={page}&affiliation=owner", token
        )
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    stars = sum(r.get("stargazers_count", 0) for r in repos)

    lang_bytes: dict[str, int] = {}
    for r in repos:
        if r.get("fork"):
            continue
        try:
            langs = get_json(r["languages_url"], token)
        except urllib.error.HTTPError:
            continue
        for name, size in langs.items():
            lang_bytes[name] = lang_bytes.get(name, 0) + int(size)

    today = dt.datetime.now(dt.timezone.utc)
    start = today - dt.timedelta(days=364)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          totalPullRequestReviewContributions
          totalRepositoriesWithContributedCommits
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
          commitContributionsByRepository(maxRepositories: 100) {
            repository { nameWithOwner primaryLanguage { name color } }
            contributions(first: 100) { nodes { occurredAt commitCount } }
          }
        }
      }
    }
    """
    gql = get_json(
        f"{API}/graphql",
        token,
        {
            "query": query,
            "variables": {
                "login": USER,
                "from": start.isoformat(),
                "to": today.isoformat(),
            },
        },
    )
    if "errors" in gql:
        raise RuntimeError(gql["errors"])
    coll = gql["data"]["user"]["contributionsCollection"]

    hours = [0] * 24
    by_lang: dict[str, int] = {}
    for repo_edge in coll["commitContributionsByRepository"]:
        lang = None
        if repo_edge.get("repository", {}).get("primaryLanguage"):
            lang = repo_edge["repository"]["primaryLanguage"]["name"]
        for node in repo_edge["contributions"]["nodes"]:
            count = int(node.get("commitCount") or 0)
            when = dt.datetime.fromisoformat(node["occurredAt"].replace("Z", "+00:00"))
            hours[when.astimezone(TZ).hour] += count
            key = lang or "Other"
            by_lang[key] = by_lang.get(key, 0) + count

    days = [d for w in coll["contributionCalendar"]["weeks"] for d in w["contributionDays"]]

    return {
        "user": user,
        "stars": stars,
        "repos": user.get("public_repos", len(repos)),
        "followers": user.get("followers", 0),
        "commits": coll["totalCommitContributions"],
        "prs": coll["totalPullRequestContributions"],
        "issues": coll["totalIssueContributions"],
        "reviews": coll["totalPullRequestReviewContributions"],
        "contributed": coll["totalRepositoriesWithContributedCommits"],
        "total_contrib": coll["contributionCalendar"]["totalContributions"],
        "days": days,
        "hours": hours,
        "lang_bytes": lang_bytes,
        "lang_commits": by_lang,
        "joined": user.get("created_at", ""),
    }


def short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1000:.0f}k"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def esc(s: str) -> str:
    return (
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def card_open(w: int, h: int, title: str) -> str:
    return HEAD.format(w=w, h=h, w2=w - 2, h2=h - 2, title=title, bg=BG, border=BORDER)


def card_title(x: int, y: int, text: str) -> str:
    return (
        f'  <circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{PURPLE}" fill-opacity="0.18" stroke="{PURPLE}" stroke-opacity="0.65"/>\n'
        f'  <text x="{x + 18}" y="{y}" font-family="{FONT}" font-size="14.5" font-weight="600" fill="{TEXT}">{esc(text)}</text>\n'
    )


def donut(cx: float, cy: float, r: float, width: float, parts: list[tuple[str, int, str]], total: int) -> str:
    if total <= 0:
        return f'  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{BORDER}" stroke-width="{width}"/>\n'
    out = []
    if len(parts) == 1:
        out.append(
            f'  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{parts[0][2]}" stroke-width="{width}"/>\n'
        )
        return "".join(out)
    angle = -90.0
    for _, value, color in parts:
        sweep = 360.0 * value / total
        end = angle + sweep
        a0, a1 = math.radians(angle), math.radians(end - 0.6)
        x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
        x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
        large = 1 if (end - 0.6 - angle) > 180 else 0
        out.append(
            f'  <path d="M {x0:.2f} {y0:.2f} A {r} {r} 0 {large} 1 {x1:.2f} {y1:.2f}" '
            f'stroke="{color}" stroke-width="{width}" fill="none"/>\n'
        )
        angle = end
    return "".join(out)


def legend(x: int, y: int, parts: list[tuple[str, int, str]], total: int, step: int = 26, right: int = 466) -> str:
    out = []
    for i, (name, value, color) in enumerate(parts):
        pct = 100.0 * value / total if total else 0
        yy = y + i * step
        out.append(
            f'  <rect x="{x}" y="{yy - 9}" width="10" height="10" rx="2" fill="{color}"/>\n'
            f'  <text x="{x + 18}" y="{yy}" font-family="{FONT}" font-size="12" fill="{TEXT}">{esc(name)}</text>\n'
            f'  <text x="{right}" y="{yy}" text-anchor="end" font-family="{FONT}" font-size="12" fill="{MUTED}">{pct:.1f}%</text>\n'
        )
    return "".join(out)


def top_items(data: dict, limit: int = 6):
    total = sum(data.values())
    items = sorted(data.items(), key=lambda kv: kv[1], reverse=True)
    head = items[:limit]
    rest = sum(v for _, v in items[limit:])
    parts = [(name, value, LANG_COLORS.get(name, "#8B949E")) for name, value in head]
    if rest:
        parts.append(("Other", rest, "#484F58"))
    return parts, total


# ---------------------------------------------------------------- profile card
def card_profile(d: dict) -> str:
    w, h = 1000, 300
    out = [card_open(w, h, "GitHub profile summary")]

    name = (d["user"].get("name") or USER).strip()
    out.append(
        f'  <text x="24" y="40" font-family="{FONT}" font-size="16" font-weight="600" fill="{TEXT}">'
        f'{esc(USER)} <tspan fill="{MUTED}" font-weight="400">({esc(name)})</tspan></text>\n'
    )

    joined = d["joined"][:4] if d["joined"] else "—"
    years = max(0, dt.date.today().year - int(joined)) if joined.isdigit() else 0
    rows = [
        ("contribution", f"{short(d['total_contrib'])} Contributions on GitHub"),
        ("repo", f"{d['repos']} Public Repos"),
        ("clock", f"Joined GitHub {years} year{'s' if years != 1 else ''} ago"),
        ("mail", EMAIL),
    ]
    for i, (kind, text) in enumerate(rows):
        y = 84 + i * 34
        out.append(f'  <circle cx="32" cy="{y - 4}" r="8" fill="{PURPLE}" fill-opacity="0.10" stroke="{PURPLE}" stroke-opacity="0.35"/>\n')
        if kind == "contribution":
            out.append(f'  <path d="M28 {y - 8} v8 M28 {y - 8} h6" stroke="{PURPLE}" stroke-width="1.4" stroke-linecap="round"/>\n')
            out.append(f'  <circle cx="28" cy="{y}" r="2" fill="{PURPLE}"/>\n')
        elif kind == "repo":
            out.append(f'  <path d="M27 {y - 9} h7 a2 2 0 0 1 2 2 v12 h-9 z" stroke="{PURPLE}" stroke-width="1.2" fill="none"/>\n')
        elif kind == "clock":
            out.append(f'  <circle cx="28" cy="{y - 4}" r="5" stroke="{PURPLE}" stroke-width="1.2" fill="none"/>\n')
            out.append(f'  <path d="M28 {y - 7} v3 h2.5" stroke="{PURPLE}" stroke-width="1.2" stroke-linecap="round"/>\n')
        else:
            out.append(f'  <rect x="24" y="{y - 9}" width="9" height="7" rx="1" stroke="{PURPLE}" stroke-width="1.1" fill="none"/>\n')
            out.append(f'  <path d="M24 {y - 9} l4.5 3.5 l4.5 -3.5" stroke="{PURPLE}" stroke-width="1.1" fill="none"/>\n')
        out.append(
            f'  <text x="48" y="{y}" font-family="{FONT}" font-size="12.5" fill="{TEXT}">{esc(text)}</text>\n'
        )

    # area chart of daily contributions
    x0, x1 = 430, 972
    y0, y1 = 58, 252
    counts = [int(day["contributionCount"]) for day in d["days"]]
    n = len(counts)
    peak = max(counts) if counts else 1
    peak = max(peak, 1)
    top = math.ceil(peak / 5) * 5

    out.append(f'  <text x="430" y="38" font-family="{FONT}" font-size="11" fill="{MUTED}">contributions in the last year</text>\n')

    for i in range(4):
        gy = y1 - (y1 - y0) * i / 3
        out.append(f'  <line x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}" stroke="{BORDER}" stroke-opacity="0.55" stroke-dasharray="3 4"/>\n')
        val = top * i / 3
        out.append(
            f'  <text x="{x1 + 8}" y="{gy + 3.5:.1f}" font-family="{MONO}" font-size="9" fill="{MUTED}">{val:.0f}</text>\n'
        )

    if n > 1:
        step = (x1 - x0) / (n - 1)
        pts = [(x0 + i * step, y1 - (c / top) * (y1 - y0)) for i, c in enumerate(counts)]
        path = f"M {pts[0][0]:.2f} {y1} L {pts[0][0]:.2f} {pts[0][1]:.2f}"
        for i in range(1, n):
            cx = (pts[i - 1][0] + pts[i][0]) / 2
            path += f" C {cx:.2f} {pts[i - 1][1]:.2f}, {cx:.2f} {pts[i][1]:.2f}, {pts[i][0]:.2f} {pts[i][1]:.2f}"
        area = path + f" L {pts[-1][0]:.2f} {y1} Z"
        out.append(f'  <path d="{area}" fill="url(#areaGrad)"/>\n')
        out.append(f'  <path d="{path}" stroke="{PURPLE}" stroke-width="1.8" fill="none"/>\n')

        last_month = None
        for i, day in enumerate(d["days"]):
            month = int(day["date"][5:7])
            if last_month is None:
                last_month = month
                continue
            if month != last_month:
                lx = x0 + i * step
                if lx > x0 + 20:
                    out.append(
                        f'  <text x="{lx:.1f}" y="{y1 + 18}" text-anchor="middle" font-family="{FONT}" '
                        f'font-size="9.5" fill="{MUTED}">{calendar.month_abbr[month]}</text>\n'
                    )
                last_month = month

    out.append(
        '  <defs>\n'
        '    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0" stop-color="{PURPLE}" stop-opacity="0.55"/>\n'
        f'      <stop offset="1" stop-color="{PURPLE}" stop-opacity="0.02"/>\n'
        '    </linearGradient>\n'
        '  </defs>\n'
    )
    out.append("</svg>\n")
    return "".join(out)


# --------------------------------------------------------------- languages
def card_languages(d: dict) -> str:
    w, h = 490, 340
    out = [card_open(w, h, "Top languages by repo")]
    out.append(card_title(24, 38, "Top Languages by Repo"))

    parts, total = top_items(d["lang_bytes"], 6)
    if not parts:
        parts, total = [("Unknown", 1, "#8B949E")], 1

    out.append(donut(150, 190, 78, 26, parts, total))
    out.append(legend(252, 110, parts, total, 30, 466))
    out.append("</svg>\n")
    return "".join(out)


# ------------------------------------------------------------------- months
def card_months(d: dict) -> str:
    w, h = 490, 340
    out = [card_open(w, h, "Contributions per month")]
    out.append(card_title(24, 38, "Contributions per Month"))

    months: dict[str, int] = {}
    for day in d["days"]:
        key = day["date"][:7]
        months[key] = months.get(key, 0) + int(day["contributionCount"])
    keys = sorted(months)[-13:]
    values = [months[k] for k in keys]

    peak = max(values) if values else 1
    top = max(10, math.ceil(peak / 10) * 10)

    x0, x1 = 42, 466
    y0, y1 = 62, 278
    for i in range(3):
        gy = y1 - (y1 - y0) * i / 2
        out.append(f'  <line x1="{x0}" y1="{gy:.1f}" x2="{x1}" y2="{gy:.1f}" stroke="{BORDER}" stroke-opacity="0.55" stroke-dasharray="3 4"/>\n')
        out.append(f'  <text x="{x0 - 8}" y="{gy + 3.5:.1f}" text-anchor="end" font-family="{MONO}" font-size="8.5" fill="{MUTED}">{top * i / 2:.0f}</text>\n')

    slots = len(values) or 1
    slot_w = (x1 - x0) / slots
    bar_w = slot_w * 0.58
    for i, value in enumerate(values):
        bh = 0 if top == 0 else (value / top) * (y1 - y0)
        x = x0 + i * slot_w + (slot_w - bar_w) / 2
        color = PURPLE if value == peak else PURPLE_DIM
        out.append(
            f'  <rect x="{x:.1f}" y="{y1 - bh:.1f}" width="{bar_w:.1f}" height="{max(bh, value and 1.5):.1f}" '
            f'rx="2" fill="{color}" fill-opacity="{0.95 if value == peak else 0.7}"/>\n'
        )
        label = calendar.month_abbr[int(keys[i][5:7])]
        out.append(
            f'  <text x="{x + bar_w / 2:.1f}" y="{y1 + 17}" text-anchor="middle" '
            f'font-family="{FONT}" font-size="9" fill="{MUTED}">{label}</text>\n'
        )

    out.append("</svg>\n")
    return "".join(out)


# -------------------------------------------------------------------- stats
def icon_star(x: float, y: float) -> str:
    return (
        f'  <path d="M{x} {y - 7} l2.1 4.3 4.7 .7 -3.4 3.3 .8 4.7 -4.2 -2.2 -4.2 2.2 .8 -4.7 -3.4 -3.3 4.7 -.7 z" '
        f'fill="none" stroke="{PURPLE}" stroke-width="1.2" stroke-linejoin="round"/>\n'
    )


def card_stats(d: dict) -> str:
    w, h = 490, 300
    out = [card_open(w, h, "GitHub stats")]
    out.append(card_title(24, 38, "Stats"))

    rows = [
        ("pulse", "Total Contributions", d["total_contrib"]),
        ("commit", "Total Commits", d["commits"]),
        ("pr", "Total PRs", d["prs"]),
        ("issue", "Total Issues", d["issues"]),
        ("repo", "Contributed to", d["contributed"]),
    ]
    for i, (kind, label, value) in enumerate(rows):
        y = 82 + i * 42
        if kind == "pulse":
            out.append(f'  <path d="M24 {y - 3} h4 l2.5 -6 l4 12 l2.5 -6 h5" fill="none" stroke="{PURPLE}" stroke-width="1.3" stroke-linejoin="round" stroke-linecap="round"/>\n')
        elif kind == "commit":
            out.append(f'  <circle cx="32" cy="{y - 4}" r="6" fill="none" stroke="{PURPLE}" stroke-width="1.2"/>\n')
            out.append(f'  <circle cx="32" cy="{y - 4}" r="2" fill="{PURPLE}"/>\n')
        elif kind == "pr":
            out.append(f'  <circle cx="28" cy="{y - 8}" r="2.6" fill="none" stroke="{PURPLE}" stroke-width="1.2"/>\n')
            out.append(f'  <circle cx="28" cy="{y}" r="2.6" fill="none" stroke="{PURPLE}" stroke-width="1.2"/>\n')
            out.append(f'  <path d="M28 {y - 5} v2" stroke="{PURPLE}" stroke-width="1.2"/>\n')
            out.append(f'  <path d="M36 {y - 6} h2 a3 3 0 0 1 3 3 v1" stroke="{PURPLE}" stroke-width="1.2" fill="none"/>\n')
        elif kind == "issue":
            out.append(f'  <circle cx="32" cy="{y - 4}" r="6" fill="none" stroke="{PURPLE}" stroke-width="1.2"/>\n')
            out.append(f'  <circle cx="32" cy="{y - 4}" r="1.6" fill="{PURPLE}"/>\n')
        else:
            out.append(f'  <path d="M27 {y - 10} h9 a2 2 0 0 1 2 2 v13 h-11 z" fill="none" stroke="{PURPLE}" stroke-width="1.2"/>\n')
            out.append(f'  <path d="M30 {y - 7} h5 M30 {y - 4} h5" stroke="{PURPLE}" stroke-width="1.1"/>\n')

        out.append(f'  <text x="54" y="{y}" font-family="{FONT}" font-size="13" fill="{TEXT}">{esc(label)}</text>\n')
        out.append(
            f'  <text x="462" y="{y}" text-anchor="end" font-family="{MONO}" font-size="14" font-weight="700" fill="{PURPLE}">{short(value)}</text>\n'
        )

    out.append("</svg>\n")
    return "".join(out)


# ------------------------------------------------------------ commit langs
def card_commit_langs(d: dict) -> str:
    w, h = 490, 300
    out = [card_open(w, h, "Top languages by commit")]
    out.append(card_title(24, 38, "Top Languages by Commit"))

    parts, total = top_items(d["lang_commits"], 6)
    if not parts:
        parts, total = [("Unknown", 1, "#8B949E")], 1

    out.append(donut(140, 172, 70, 24, parts, total))
    out.append(legend(252, 92, parts, total, 28, 466))
    out.append("</svg>\n")
    return "".join(out)


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    try:
        data = fetch(token)
    except (urllib.error.URLError, RuntimeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    files = {
        "analytics-profile.svg": card_profile(data),
        "analytics-languages.svg": card_languages(data),
        "analytics-commits.svg": card_months(data),
        "analytics-stats.svg": card_stats(data),
        "analytics-contributions.svg": card_commit_langs(data),
    }
    for name, svg in files.items():
        with open(os.path.join(ROOT, name), "w", encoding="utf-8") as f:
            f.write(svg)

    print(
        f"commits={data['commits']} prs={data['prs']} issues={data['issues']} "
        f"contributions={data['total_contrib']} stars={data['stars']} "
        f"repos={data['repos']} langs={len(data['lang_bytes'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

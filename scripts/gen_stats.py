#!/usr/bin/env python3
"""Build the profile's statistics and contribution cards from the GitHub API.

Run by .github/workflows/stats.yml once a day, and by hand with:
    GITHUB_TOKEN=... python3 scripts/gen_stats.py
"""
from __future__ import annotations

import calendar
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request

USER = "Rodrigues011xbx"
API = "https://api.github.com"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BG0, BG1 = "#070C16", "#0B1220"
BORDER = "#94A3B8"
TEXT, MUTED = "#E7EEF9", "#93A1B5"
ACCENTS = ["#22D3EE", "#818CF8", "#A855F7", "#34D399", "#FBBF24", "#F472B6"]
LEVELS = ["#131A26", "#0E4E5C", "#0E7490", "#06B6D4", "#A5F3FC"]

HEAD = """<svg width="880" height="{h}" viewBox="0 0 880 {h}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="t">
  <title id="t">{title}</title>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{bg0}"/>
      <stop offset="1" stop-color="{bg1}"/>
    </linearGradient>
    <style><![CDATA[
      .live {{ animation: pulse 2.4s ease-in-out infinite; }}
      @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: .35; }} }}
    ]]></style>
  </defs>
  <rect x="1" y="1" width="878" height="{h2}" rx="14" fill="url(#bg)" stroke="{border}" stroke-opacity="0.16"/>
  <rect x="1" y="1" width="878" height="30" rx="14" fill="#0A101C"/>
  <rect x="1" y="20" width="878" height="11" fill="#0A101C"/>
  <circle cx="18" cy="16" r="4" fill="#FF5F57" fill-opacity="0.85"/>
  <circle cx="32" cy="16" r="4" fill="#FEBC2E" fill-opacity="0.85"/>
  <circle cx="46" cy="16" r="4" fill="#28C840" fill-opacity="0.85"/>
  <text x="64" y="20" font-family="'JetBrains Mono','SF Mono',Menlo,Consolas,monospace" font-size="10.5" fill="#7C8AA0">{file}</text>
  <line x1="1" y1="30" x2="879" y2="30" stroke="{border}" stroke-opacity="0.12"/>
"""


def get_json(url: str, token: str | None, payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if payload else "GET")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-stats")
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
    forks = sum(r.get("forks_count", 0) for r in repos)

    today = dt.datetime.now(dt.timezone.utc)
    start = today - dt.timedelta(days=364)
    query = """
    query($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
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

    return {
        "user": user,
        "stars": stars,
        "forks": forks,
        "repos": user.get("public_repos", len(repos)),
        "followers": user.get("followers", 0),
        "commits": coll["totalCommitContributions"],
        "prs": coll["totalPullRequestContributions"],
        "issues": coll["totalIssueContributions"],
        "calendar": coll["contributionCalendar"],
    }


def short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1000:.0f}k"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def stats_svg(d: dict) -> str:
    h = 208
    out = [HEAD.format(h=h, h2=h - 2, title="GitHub statistics", bg0=BG0, bg1=BG1,
                       border=BORDER, file="github_stats.log")]

    tiles = [
        ("Commits", d["commits"], "last 365 days", 0),
        ("Pull requests", d["prs"], "last 365 days", 1),
        ("Issues", d["issues"], "last 365 days", 2),
        ("Contributions", d["calendar"]["totalContributions"], "last 365 days", 3),
        ("Repositories", d["repos"], "public", 4),
        ("Followers", d["followers"], "and counting", 5),
    ]

    w, gap, x0, y = 128, 12, 26, 52
    for i, (label, value, note, accent_i) in enumerate(tiles):
        x = x0 + i * (w + gap)
        accent = ACCENTS[accent_i]
        out.append(
            f'  <g>\n'
            f'    <rect x="{x}" y="{y}" width="{w}" height="136" rx="12" fill="#0B1220" stroke="{BORDER}" stroke-opacity="0.14"/>\n'
            f'    <rect x="{x}" y="{y}" width="{w}" height="3" rx="1.5" fill="{accent}" opacity="0.9"/>\n'
            f'    <text x="{x + w / 2:.1f}" y="{y + 62}" text-anchor="middle" font-family="Inter,\'Segoe UI\',system-ui,sans-serif" font-size="36" font-weight="800" fill="{TEXT}">{short(value)}</text>\n'
            f'    <text x="{x + w / 2:.1f}" y="{y + 88}" text-anchor="middle" font-family="Inter,\'Segoe UI\',system-ui,sans-serif" font-size="11.5" font-weight="600" fill="{MUTED}">{label}</text>\n'
            f'    <text x="{x + w / 2:.1f}" y="{y + 108}" text-anchor="middle" font-family="\'JetBrains Mono\',\'SF Mono\',Menlo,Consolas,monospace" font-size="8.5" fill="{accent}" opacity="0.75">{note}</text>\n'
            f'  </g>\n'
        )

    out.append(
        f'  <text x="26" y="200" font-family="\'JetBrains Mono\',\'SF Mono\',Menlo,Consolas,monospace" font-size="9.5" fill="#5B6b82">'
        f'updated {dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")} · automatic</text>\n'
        f'  <circle class="live" cx="838" cy="197" r="3" fill="#34D399"/>\n'
        f'  <text x="830" y="200" text-anchor="end" font-family="\'JetBrains Mono\',\'SF Mono\',Menlo,Consolas,monospace" font-size="9.5" fill="#5B6b82">live</text>\n'
        "</svg>\n"
    )
    return "".join(out)


def activity_svg(d: dict) -> str:
    cal = d["calendar"]
    weeks = cal["weeks"]
    total = cal["totalContributions"]
    h = 232
    out = [HEAD.format(h=h, h2=h - 2, title="Contribution calendar", bg0=BG0, bg1=BG1,
                       border=BORDER, file="contributions.log")]

    cell, gap = 10, 2
    x0 = (880 - (len(weeks) * (cell + gap) - gap)) / 2 + 10
    y0 = 78

    last_month = None
    for wi, week in enumerate(weeks):
        days = week["contributionDays"]
        if days:
            month = int(days[0]["date"][5:7])
            if month != last_month and wi < len(weeks) - 2:
                label = calendar.month_abbr[month]
                out.append(
                    f'  <text x="{x0 + wi * (cell + gap):.0f}" y="{y0 - 10}" font-family="\'JetBrains Mono\',\'SF Mono\',Menlo,Consolas,monospace" font-size="9" fill="#5B6b82">{label}</text>\n'
                )
                last_month = month

        for di, day in enumerate(days):
            count = day["contributionCount"]
            if count == 0:
                level = 0
            elif count <= 2:
                level = 1
            elif count <= 5:
                level = 2
            elif count <= 9:
                level = 3
            else:
                level = 4
            x = x0 + wi * (cell + gap)
            y = y0 + di * (cell + gap)
            delay = min(wi * 0.012, 0.65)
            out.append(
                f'  <rect x="{x:.0f}" y="{y:.0f}" width="{cell}" height="{cell}" rx="2.5" fill="{LEVELS[level]}">'
                f'<title>{day["date"]}: {count} contribution{"s" if count != 1 else ""}</title></rect>\n'
            )

    for i, label in enumerate(["Mon", "Wed", "Fri"]):
        out.append(
            f'  <text x="{x0 - 14:.0f}" y="{y0 + (i * 2 + 1) * (cell + gap) + 8}" text-anchor="end" font-family="\'JetBrains Mono\',\'SF Mono\',Menlo,Consolas,monospace" font-size="8.5" fill="#5B6b82">{label}</text>\n'
        )

    legend_x = 880 - 24 - 5 * (cell + gap) - 58
    legend_y = y0 + 7 * (cell + gap) + 14
    out.append(
        f'  <text x="26" y="{legend_y + 10}" font-family="Inter,\'Segoe UI\',system-ui,sans-serif" font-size="11" fill="{MUTED}">'
        f'<tspan font-weight="700" fill="{TEXT}">{total}</tspan> contributions in the last year</text>\n'
        f'  <text x="{legend_x - 8}" y="{legend_y + 10}" text-anchor="end" font-family="\'JetBrains Mono\',\'SF Mono\',Menlo,Consolas,monospace" font-size="9" fill="#5B6b82">less</text>\n'
    )
    for i, color in enumerate(LEVELS):
        out.append(
            f'  <rect x="{legend_x + i * (cell + gap)}" y="{legend_y}" width="{cell}" height="{cell}" rx="2.5" fill="{color}"/>\n'
        )
    out.append(
        f'  <text x="{legend_x + 5 * (cell + gap) + 4}" y="{legend_y + 10}" font-family="\'JetBrains Mono\',\'SF Mono\',Menlo,Consolas,monospace" font-size="9" fill="#5B6b82">more</text>\n'
        "</svg>\n"
    )
    return "".join(out)


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    try:
        data = fetch(token)
    except (urllib.error.URLError, RuntimeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    with open(os.path.join(ROOT, "stats-card.svg"), "w", encoding="utf-8") as f:
        f.write(stats_svg(data))
    with open(os.path.join(ROOT, "activity-card.svg"), "w", encoding="utf-8") as f:
        f.write(activity_svg(data))

    print(
        f"commits={data['commits']} prs={data['prs']} issues={data['issues']} "
        f"stars={data['stars']} repos={data['repos']} followers={data['followers']} "
        f"contributions={data['calendar']['totalContributions']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

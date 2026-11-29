import argparse
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
import json
import os
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "assets/profile/github-stats.svg"
INK = "#F2EDE4"
MUTED = "#9DA6B9"
ACCENT = "#6BA3FF"
GRID = ("#161622", "#233656", "#2E5490", "#3676CE", "#6BA3FF")

QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, privacy: PUBLIC) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes { isFork stargazerCount languages(first: 15, orderBy: {field: SIZE, direction: DESC}) {
        edges { size node { name } }
      } }
    }
  }
}
"""


def request_profile(login, token, cursor):
    request = Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login, "cursor": cursor}}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "Brimx-profile-stats",
        },
    )
    with urlopen(request, timeout=30) as response:
        payload = json.load(response)
    if payload.get("errors"):
        raise SystemExit("GitHub GraphQL: " + "; ".join(error["message"] for error in payload["errors"]))
    return payload["data"]["user"]


def collect(login, token):
    cursor = None
    repositories = []
    while True:
        profile = request_profile(login, token, cursor)
        page = profile["repositories"]
        repositories.extend(page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    calendar = profile["contributionsCollection"]["contributionCalendar"]
    days = {
        date.fromisoformat(day["date"]): day["contributionCount"]
        for week in calendar["weeks"] for day in week["contributionDays"]
    }
    languages = Counter()
    for repo in repositories:
        if not repo["isFork"]:
            for edge in repo["languages"]["edges"]:
                languages[edge["node"]["name"]] += edge["size"]
    return {
        "contributions": calendar["totalContributions"],
        "stars": sum(repo["stargazerCount"] for repo in repositories if not repo["isFork"]),
        "repos": page["totalCount"],
        "days": days,
        "languages": languages,
    }


def label(x, y, value, size=21, color=INK, weight=400):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}">{escape(str(value))}</text>'


def streaks(days, today):
    longest = run = 0
    previous = None
    for day, count in sorted(days.items()):
        if day > today:
            break
        run = (run + 1 if previous == day - timedelta(days=1) else 1) if count else 0
        longest = max(longest, run)
        previous = day
    day = today if days.get(today) else today - timedelta(days=1)
    current = 0
    while days.get(day):
        current += 1
        day -= timedelta(days=1)
    return current, longest


def render(data, today):
    height = 270 if data else 112
    items = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {height}" role="img" aria-labelledby="title description">',
        '<title id="title">GitHub activity</title>',
        f'<rect x=".5" y=".5" width="999" height="{height - 1}" rx="6" fill="#080808" stroke="#3D4455"/>',
        '<path d="M1 51h998M1 52h998" stroke="#2A3040"/>',
        '<g font-family="ui-monospace, monospace">',
        label(26, 34, "GITHUB ACTIVITY", 19, INK, 700),
    ]
    if not data:
        items += [
            '<desc id="description">Waiting for the first GitHub Actions run.</desc>',
            label(27, 87, "Waiting for the first GitHub Actions run.", 20, MUTED),
        ]
    else:
        current, longest = streaks(data["days"], today)
        stars = data["stars"]
        summary = (
            f'{data["contributions"]} contributions in the last year, {stars} '
            f'{"star" if stars == 1 else "stars"}, '
            f'{data["repos"]} public repos. Current streak: {current} days. Longest: {longest} days.'
        )
        items.append(f'<desc id="description">{escape(summary)}</desc>')
        metrics = (
            ("CONTRIBUTIONS", data["contributions"]), ("PUBLIC STARS", data["stars"]),
            ("PUBLIC REPOS", data["repos"]), ("CURRENT STREAK", f"{current}d"),
            ("LONGEST STREAK", f"{longest}d"),
        )
        for index, (name, value) in enumerate(metrics):
            x = 26 + index * 194
            if index:
                items.append(f'<path d="M{x - 10} 65v68" stroke="#2A3040"/>')
            items += [label(x, 84, name, 15, MUTED), label(x, 126, value, 35, INK, 700)]
        items += [
            '<path d="M26 148h948" stroke="#2A3040"/>',
            label(26, 179, "LAST 28 DAYS", 17, MUTED),
            label(544, 179, "LANGUAGES IN PUBLIC REPOS", 17, MUTED),
        ]
        for index in range(28):
            count = data["days"].get(today - timedelta(days=27 - index), 0)
            fill = GRID[0 if count == 0 else 1 if count < 3 else 2 if count < 6 else 3 if count < 12 else 4]
            items.append(f'<rect x="{26 + index * 17}" y="194" width="13" height="25" rx="3" fill="{fill}" stroke="#3D4455"/>')
        items += [label(26, 246, "Older", 14, MUTED), label(446, 246, "Today", 14, MUTED)]
        language_items = data["languages"].most_common(3)
        total = sum(data["languages"].values()) or 1
        for index, (name, size) in enumerate(language_items):
            y = 202 + index * 25
            items += [label(544, y, name[:25], 17), label(875, y, f"{size / total:.0%}", 17, ACCENT)]
        if not language_items:
            items.append(label(544, 206, "No language data", 17, MUTED))
    return "\n".join(items + ["</g>", "</svg>", ""])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("login")
    parser.add_argument("--placeholder", action="store_true")
    args = parser.parse_args()
    today = datetime.now(UTC).date()
    data = None if args.placeholder else collect(args.login, os.environ["GH_TOKEN"])
    OUTPUT.write_text(render(data, today), encoding="utf-8")


if __name__ == "__main__":
    main()

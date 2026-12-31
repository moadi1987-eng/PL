"""Short-lived, fixture-specific reports. No key, names or raw rosters in the published data."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import re
import unicodedata

import requests

if __package__:
    from .league_learning import _utc
else:
    from league_learning import _utc


def _name(value):
    words = unicodedata.normalize("NFKD", value.lower())
    words = re.sub(r"[^a-z ]", "", words)
    name = " ".join(w for w in words.split() if w not in {"cf", "fc", "ca", "ud", "afc", "rcd", "rc"})
    return {
        "atletico de madrid": "atletico madrid", "athletic bilbao": "athletic club",
        "espanyol de barcelona": "espanyol", "celta vigo": "celta",
        "r racing club": "racing santander", "racing": "racing santander",
        "deportivo la coruna": "deportivo", "deportivo alaves": "alaves",
        "betis": "real betis", "brighton": "brighton hove albion",
        "man united": "manchester united", "man city": "manchester city",
        "tottenham": "tottenham hotspur", "newcastle": "newcastle united",
        "leeds": "leeds united", "hull": "hull city", "coventry": "coventry city",
        "ipswich": "ipswich town",
    }.get(name, name)


def _stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _report(source, losses, counts):
    return {"source": source, "at": _stamp(), "loss": [round(min(.24, x), 3) for x in losses],
            "counts": counts}


def fpl_reports(fixtures, teams, bootstrap):
    # FPL identifiers differ from Premier League schedule identifiers.
    ids = {str(t["code"]): t["id"] for t in bootstrap.get("teams", [])}
    players = defaultdict(list)
    for p in bootstrap.get("elements", []):
        players[p.get("team")].append(p)
    next_round = next((e["id"] for e in bootstrap.get("events", []) if e.get("is_next")), None)
    result = {}
    for f in fixtures:
        if not next_round or next_round != f.get("e"):
            continue
        sides = [players[ids.get(str(teams[f[side]].get("c")))] for side in ("h", "a")]
        if not all(sides):
            continue
        losses, counts = [], []
        for squad in sides:
            missing = [p for p in squad if p.get("status") in ("i", "s")
                       and p.get("chance_of_playing_next_round") == 0 and p.get("minutes", 0) > 0]
            counts.append(len(missing))
            most = max(90, max(p.get("minutes") or 0 for p in squad))
            losses.append(sum(.08 * p["minutes"] / most for p in missing))
        result[f["id"]] = _report("FPL", losses, counts)
    return result


def injury_reports(fixtures, teams, data):
    # Resolve provider IDs through the exact kickoff AND team, not an approximate club match.
    by_club = defaultdict(set)
    for item in data:
        player = item.get("player") or {}
        if player.get("type") != "Missing Fixture" or not player.get("id"):
            continue
        key = (_utc(item["fixture"]["date"]), _name(item["team"]["name"]))
        by_club[key].add(player["id"])
    result = {}
    for f in fixtures:
        counts = [len(by_club[_utc(f["ko"]), _name(teams[f[s]]["n"])]) for s in ("h", "a")]
        if any(counts):
            result[f["id"]] = _report("API-Football", [.04 * n for n in counts], counts)
    return result


def starting_xi(rosters):
    result = {}
    for side in rosters:
        starters = {player["athlete"]["id"] for player in side.get("roster", [])
                    if player.get("starter") is True and (player.get("athlete") or {}).get("id")}
        if len(starters) == 11:
            result[_name(side["team"]["displayName"])] = starters
    return result if len(result) == 2 else {}


def lineup_reports(league, due, teams, games, get):
    base = "https://site.api.espn.com/apis/site/v2/sports/soccer/" + ("eng.1" if league == "pl" else "esp.1")
    days, squads = {}, {}

    def lineups(f, future):
        day = _utc(f["ko"]).strftime("%Y%m%d")
        if day not in days:
            days[day] = get(base + "/scoreboard", params={"dates": day}, timeout=5).json()["events"]
        clubs = [_name(teams[f[s]]["n"]) for s in ("h", "a")]
        for event in days[day]:
            if _utc(event["date"]) != _utc(f["ko"]):
                continue
            comp = event["competitions"][0]
            names = {t["homeAway"]: _name(t["team"]["displayName"]) for t in comp["competitors"]}
            if names != dict(zip(("home", "away"), clubs)):
                continue
            if future and event["status"]["type"]["state"] != "pre":
                continue
            if event["id"] not in squads:
                raw = get(base + "/summary", params={"event": event["id"]}, timeout=5).json()
                if future and raw["header"]["competitions"][0]["status"]["type"]["state"] != "pre":
                    continue
                squads[event["id"]] = starting_xi(raw.get("rosters", []))
            return squads[event["id"]]
        return {}

    def one(f):
        try:
            xi = lineups(f, True)
            if not xi:
                return None
            counts = []
            for side in ("h", "a"):
                tid = f[side]
                club = _name(teams[tid]["n"])
                previous = sorted((m for m in games if m.get("fin") and m.get("ko") and tid in (m["h"], m["a"])
                                   and _utc(m["ko"]) < _utc(f["ko"])), key=lambda m: _utc(m["ko"]))
                if len(previous) < 2:
                    return None
                regulars = lineups(previous[-1], False)[club] & lineups(previous[-2], False)[club]
                counts.append(len(regulars - xi[club]))
            report = _report("ESPN XI", [.045 * n for n in counts], counts)
            if _utc(report["at"]) < _utc(f["ko"]):
                return f["id"], report
        except (KeyError, IndexError, TypeError, ValueError, requests.RequestException):
            return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(item for item in pool.map(one, due) if item)


def collect(league, pack, bootstrap, api_url, api_key, get=requests.get):
    teams = {int(k): t for k, t in pack["teams"].items()}
    now = datetime.now(timezone.utc)
    upcoming = [f for f in pack["fix"] if f.get("ko") and not f.get("st") and not f.get("fin")
                and now < _utc(f["ko"]) <= now + timedelta(days=7)]
    due = [f for f in upcoming if _utc(f["ko"]) <= now + timedelta(minutes=75)]
    reports = {}
    try:
        if league == "pl":
            reports = fpl_reports(upcoming, teams, bootstrap)
        # Batch by league while there are upcoming fixtures near the round cutoff.
        if api_key and upcoming and not reports and any(
                _utc(f["ko"]) - now <= timedelta(hours=84) for f in upcoming):
            raw = get(api_url + "/injuries", params={"league": 140 if league == "laliga" else 39,
                      "season": int(pack["season"][:4])}, headers={"x-apisports-key": api_key}, timeout=8).json()
            if raw.get("errors"):
                print(f"{league} injury reports unavailable from API-Football")
            else:
                reports = injury_reports(upcoming, teams, raw.get("response", []))
    except (KeyError, AttributeError, TypeError, ValueError, requests.RequestException) as exc:
        print(f"{league} injury feed unavailable: {type(exc).__name__}")
    lineups = lineup_reports(league, due, teams, pack["fix"], get) if due else {}
    print(f"{league} availability: {len(reports)} pre-match reports, {len(lineups)} confirmed lineups")
    return reports, lineups

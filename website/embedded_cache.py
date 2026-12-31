import json
from pathlib import Path


def load_embedded_json_variable(path, variable):
    marker = f"var {variable}="
    with open(path, "r", encoding="utf-8") as handle:
        source = handle.read()
    start = source.find(marker)
    if start < 0:
        raise ValueError(f"missing cached {variable}")
    value, _ = json.JSONDecoder().raw_decode(source[start + len(marker):])
    return value


def pl_season_data(cache, fpl, official):
    # FPL rolls forward each summer and uses different fixture and club IDs
    # from the official PL schedule. Never feed those IDs into a different season.
    cached = cache.get("data", {})
    archive = cached.get("2025-26") or fpl
    games = archive.get("fix", [])
    if not games or not archive.get("archive") or not all(
        game.get("fin") and "2025-07" <= (game.get("ko") or "") < "2026-07" for game in games
    ):
        raise ValueError("missing Premier League 2025-26 archive")
    if not official or not official.get("fix"):
        official = cached.get("2026-27")
        if not official or not official.get("fix"):
            raise ValueError("missing Premier League official schedule and cache")
        official = {**official, "teams": {int(k): v for k, v in official["teams"].items()}}
    return {"2025-26": archive, "2026-27": official}


def load_world_cup_archive(path=None):
    if path is None:
        # Final ESPN/FIFA tournament snapshot recovered from commit c46b98a0.
        archive = json.loads(Path(__file__).with_name("wc_2026_archive.json").read_text(encoding="utf-8"))
    else:
        archive = load_embedded_json_variable(path, "EMBEDDED_WC")
    teams = archive.get("teams") if isinstance(archive, dict) else None
    gameweeks = archive.get("gws") if isinstance(archive, dict) else None
    fixtures = archive.get("fix") if isinstance(archive, dict) else None
    valid = (
        isinstance(teams, dict)
        and len(teams) == 48
        and isinstance(gameweeks, list)
        and len(gameweeks) == 33
        and isinstance(fixtures, list)
        and len(fixtures) == 104
        and archive.get("archive") is True
        and all(isinstance(row, dict) and row.get("fin") is True for row in fixtures)
        and len({m["id"] for m in fixtures}) == 104
        and {m["e"] for m in fixtures} == set(range(1, 34))
        and all(str(m["h"]) in teams and str(m["a"]) in teams and
                all(isinstance(m.get(k), int) and m[k] >= 0 for k in ("hs","as")) for m in fixtures)
    )
    if not valid:
        raise ValueError("invalid cached World Cup archive")
    return archive

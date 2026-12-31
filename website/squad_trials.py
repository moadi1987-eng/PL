"""Paired tests against immutable league forecasts, never inputs to their own training."""
from collections import defaultdict
from datetime import timedelta

if __package__:
    from .league_learning import _strategy_probabilities, _utc, competition_rule, comparison_summary
    from .league_predictor import (_poisson_grid, _expected_points_pick, _percentages, _v4_pick,
                                   _reweight_score_grid, predict_league_snapshot)
else:
    from league_learning import _strategy_probabilities, _utc, competition_rule, comparison_summary
    from league_predictor import (_poisson_grid, _expected_points_pick, _percentages, _v4_pick,
                                  _reweight_score_grid, predict_league_snapshot)


def ratings(fixtures, cutoff):
    """Season Elo, with a home advantage and conservative updates."""
    cutoff = _utc(cutoff)
    played = []
    for m in fixtures:
        if not m.get("fin") or m.get("hs") is None or m.get("as") is None or not m.get("ko"):
            continue
        try:
            start = _utc(m["ko"])
            known = _utc(m["checked_at"]) if m.get("checked_at") else start + timedelta(hours=3)
        except ValueError:
            continue
        if max(start, known) < cutoff:
            played.append((start, m))
    table = defaultdict(lambda: 1500.)
    for _, m in sorted(played, key=lambda pair: (pair[0], str(pair[1]["id"]))):
        h, a = m["h"], m["a"]
        expected = 1 / (1 + 10 ** ((table[a] - table[h] - 55) / 400))
        result = 1 if m["hs"] > m["as"] else 0 if m["hs"] < m["as"] else .5
        change = 24 * (result - expected)
        table[h] += change
        table[a] -= change
    return {t: round(value, 1) for t, value in table.items()}


def adjust(base, rule, difference, home_loss=0., away_loss=0.):
    # Bound the adjustment: the base model already includes recent form.
    shift = max(-.24, min(.24, difference / 800))
    home = base["expected_home_goals"]
    away = base["expected_away_goals"]
    _, original = _poisson_grid(home, away)
    new_home = max(.3, home + shift - home_loss + .5 * away_loss)
    new_away = max(.3, away - shift - away_loss + .5 * home_loss)
    grid, revised = _poisson_grid(new_home, new_away)
    previous = _strategy_probabilities(base, base.get("active_strategy_at_lock", "baseline"))
    odds = {side: previous[side] * revised[side] / original[side] for side in revised}
    total = sum(odds.values())
    odds = {side: amount / total for side, amount in odds.items()}
    if base.get("active_strategy_at_lock") == "v4":
        draw_rate = sum(base["features"][side]["draw"] for side in ("home", "away")) / 2
        pick = _v4_pick(new_home, new_away, odds, draw_rate)
    else:
        pick = _expected_points_pick(_reweight_score_grid(grid, revised, odds), odds, rule)
    return {"pick": pick, "probabilities": _percentages(odds),
            "expected_home_goals": round(new_home, 3), "expected_away_goals": round(new_away, 3)}


def pair(row, variant, control=None):
    strategy = row["active_strategy_at_lock"]
    return {
        "locked": row["locked"] and row["lock_verified"],
        "match_key": row["match_key"],
        "rule": row["rule"],
        "fixture": {"fin": row["checked"], "hs": row["actual_home_score"], "as": row["actual_away_score"]},
        "picks": {"baseline": control["pick"] if control else row["picks"][strategy], "v4": variant["pick"]},
        "probabilities": {
            "baseline": control["probabilities"] if control else _strategy_probabilities(row, strategy),
            "v4": variant["probabilities"],
        },
    }


def paired_summary(rows):
    result = comparison_summary(rows, "baseline", "v4")
    return {"total": result["total"], "active": result["models"]["baseline"], "trial": result["models"]["v4"]}


def replay(store, season):
    """Replay at original forecast creation, never using a current roster or table."""
    rows = [r for r in store["matches"].values()
            if r.get("season") == season and r.get("lock_verified") and r.get("checked") and not r.get("elo")
            and r.get("checked_at") and r.get("probabilities") and r.get("expected_home_goals")
            and r.get("expected_away_goals") and _utc(r["created_at"]) < _utc(r["kickoff_time"])]
    fixtures = [{"id": r["match_id"], "h": r["home_id"], "a": r["away_id"],
                 "hs": r["actual_home_score"], "as": r["actual_away_score"],
                 "ko": r["kickoff_time"], "checked_at": r["checked_at"], "fin": True} for r in rows]
    results = []
    for row in rows:
        table = ratings(fixtures, row["created_at"])
        diff = table.get(row["home_id"], 1500) - table.get(row["away_id"], 1500)
        control = {"pick": row["picks"][row["active_strategy_at_lock"]],
                   "probabilities": _strategy_probabilities(row, row["active_strategy_at_lock"])}
        results.append(pair(row, adjust(row, row["rule"], diff) if diff else control))
    return paired_summary(results)


def forecast_builder(league, fixtures, teams, now, reports):
    table = ratings(fixtures, now)

    def build(fixture, model):
        row = predict_league_snapshot(fixture, fixtures, teams, model, league)
        h, a = fixture["h"], fixture["a"]
        rule = competition_rule(league, fixture)
        active = model.get("active_strategy", "baseline")
        row["before_elo"] = {"pick": row["picks"][active], "probabilities": row["probabilities"]}
        row["elo"] = [table.get(h, 1500), table.get(a, 1500)]
        difference = row["elo"][0] - row["elo"][1]
        if difference:
            revised = adjust(row, rule, difference)
            row["picks"]["baseline"] = revised.pop("pick")
            row.update(revised)
            probs = _strategy_probabilities(row, "baseline")
            draw_rate = sum(row["features"][side]["draw"] for side in ("home", "away")) / 2
            row["picks"]["v4"] = _v4_pick(row["expected_home_goals"], row["expected_away_goals"], probs, draw_rate)
        report = reports.get(fixture["id"])
        if report and not _utc(report["at"]) <= _utc(now) < _utc(fixture["ko"]):
            report = None
        row["missing"]["squad_availability"] = not report
        if report:
            base = dict(row, active_strategy_at_lock=active)
            row["absence_test"] = {**report, **adjust(base, rule, 0, *report["loss"])}
        return row
    return build


def track_trials(season, fixtures, lineups, absences=None):
    by_id = {f["id"]: f for f in fixtures}

    def transform(previous, history, store):
        groups = {"strength": [], "absences": [], "late_absences": [], "lineups": []}
        # XI is an independent timestamped test. Never edit a locked snapshot.
        late = store.setdefault("lineup_trials", {})
        updates = store.setdefault("absence_updates", {})
        for row in store["matches"].values():
            if row.get("season") != season or not row.get("lock_verified") or not row.get("probabilities"):
                continue
            key = row["match_key"]
            fixture = by_id.get(row["match_id"])
            if not row["checked"]:
                if (not fixture or fixture.get("st") or fixture.get("fin") or not fixture.get("ko")
                        or row["home_id"] != fixture["h"] or row["away_id"] != fixture["a"]
                        or _utc(fixture["ko"]) != _utc(row["kickoff_time"])):
                    continue
                for reports, ledger in ((lineups, late), (absences or {}, updates)):
                    info = reports.get(row["match_id"])
                    if not info or key in ledger or ledger is updates and row.get("absence_test"):
                        continue
                    if _utc(row.get("lock_at", row["created_at"])) <= _utc(info["at"]) < _utc(fixture["ko"]):
                        rule = competition_rule(row["league"], fixture)
                        ledger[key] = {**info, **adjust(row, rule, 0, *info["loss"])}
                continue
            if row.get("before_elo"):
                current = {"pick": row["picks"][row["active_strategy_at_lock"]], "probabilities": row["probabilities"]}
                groups["strength"].append(pair(row, current, row["before_elo"]))
            if row.get("absence_test"):
                groups["absences"].append(pair(row, row["absence_test"]))
            if key in updates and _utc(updates[key]["at"]) < _utc(row["kickoff_time"]):
                groups["late_absences"].append(pair(row, updates[key]))
            if key in late and _utc(late[key]["at"]) < _utc(row["kickoff_time"]):
                groups["lineups"].append(pair(row, late[key]))
        history["signal_tests"] = {season: {k: paired_summary(v) for k, v in groups.items()}}
        return history
    return transform


if __name__ == "__main__":
    import json
    from pathlib import Path
    for name in ("ai_predictions", "ai_predictions_laliga"):
        store = json.loads((Path(__file__).resolve().parents[1] / (name + ".json")).read_text(encoding="utf-8"))
        report = replay(store, "2026-27")
        print(store["league"], report["total"])
        for label in ("active", "trial"):
            print(label, {k: report[label][k] for k in
                          ("winner_correct", "exact_correct", "points", "outcome_brier")})

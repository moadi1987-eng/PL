import json

if __package__:
    from .league_learning import duplicate_fpl_keys
else:
    from league_learning import duplicate_fpl_keys


def league_forecasts(store):
    result = {}
    duplicates = duplicate_fpl_keys(store)
    previews = store.get("previews", {})
    for row in [*store.get("matches", {}).values(), *previews.values()]:
        key = row.get("match_key")
        if key in duplicates or not row.get("probabilities"):
            continue
        if key not in previews and not (row.get("locked") and row.get("lock_verified")):
            continue
        strategy = row["active_strategy_at_lock"]
        pick = row["picks"][strategy]
        probs = row["probabilities"]
        probs = probs.get(strategy, probs)
        scale = 100 if sum(probs.values()) <= 1.01 else 1
        features = row.get("features", {})
        result[row["match_key"]] = {
            "h": row["home_id"], "a": row["away_id"], "gw": row["round"],
            "rec": pick["winner"], "rh": pick["home_score"], "ra": pick["away_score"],
            "hp": round(probs["home"] * scale, 1), "dp": round(probs["draw"] * scale, 1),
            "ap": round(probs["away"] * scale, 1),
            "phg": round(row["expected_home_goals"], 1), "pag": round(row["expected_away_goals"], 1),
            "rank": row.get("shortlist_rank", 0), "slate": bool(row.get("round_locked_at")),
            "at": row.get("lock_at", row["created_at"]), "strategy": strategy,
            "form": [round(features[side]["form"] * 100) for side in ("home", "away")],
            "conflict": row.get("form_conflict", 0),
        }
        if row.get("elo"):
            result[key]["elo"] = row["elo"]
        tests = {"absence": row.get("absence_test") or store.get("absence_updates", {}).get(key),
                 "xi": store.get("lineup_trials", {}).get(key)}
        for label, test in tests.items():
            if test:
                result[key][label] = {"counts": test["counts"], "source": test["source"],
                                      "score": [test["pick"]["home_score"], test["pick"]["away_score"]],
                                      "at": test["at"]}
        if key in previews:
            result[key].update(preview=True, at=row["created_at"], lockAt=row["lock_at"],
                               slate=row["round_preview"])
    return result


def _script_json(value):
    encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return (
        encoded.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def embed_learning_runtime(template, models, history, runtime_source):
    history_marker = "/*__LEARNING_HISTORY__*/"
    runtime_marker = "/*__LEARNING_RUNTIME__*/"
    if template.count(history_marker) != 1 or template.count(runtime_marker) != 1:
        raise ValueError("learning runtime markers must each appear exactly once")
    rendered = template.replace(history_marker, "var LEARNING_HISTORY=" + _script_json(history) + ";")
    return rendered.replace(
        runtime_marker,
        "var EMBEDDED_MODELS=" + _script_json(models) + ";\n" + runtime_source,
    )

import unittest
from datetime import datetime, timedelta, timezone

from website import league_predictor as predictor
from website import league_learning as learning
from website import learning_embed
from website import embedded_cache


class RoundForecastTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.games = [
            {"id": n, "h": n * 2, "a": n * 2 + 1, "e": 19, "season": "2026-27",
             "ko": (self.now + timedelta(hours=hours)).isoformat()}
            for n, hours in enumerate([10, 50, 72, 600], 1)
        ]

    def run_round(self, games, state=None, hours=0, league="pl"):
        store, model = state[:2] if state else ({"matches": {}}, predictor.default_model_state(league))
        return learning.evolve_competition_state(
            league=league, fixtures=games, store=store, model=model,
            snapshot_builder=lambda f, m: predictor.predict_league_snapshot(f, games, {}, m, league),
            model_trainer=predictor.train_factor_model, now=self.now + timedelta(hours=hours),
        )

    def test_round_lock_before_first_kickoff_and_no_rewrites(self):
        for league in ("pl", "laliga"):
            self.assertFalse(self.run_round(self.games, hours=-27, league=league)[0]["matches"])
            state = self.run_round(self.games, league=league)
            self.assertEqual(set(state[0]["matches"]), {"1", "2", "3"})
            again = self.run_round(list(reversed(self.games)), state, 17, league)
            self.assertEqual(state[0]["matches"], again[0]["matches"])
            delayed = self.run_round(self.games, again, 590, league)
            self.assertIsNone(delayed[0]["matches"]["4"].get("shortlist_rank"))

    def test_late_build_does_not_publish_a_retrospective_shortlist(self):
        games = [dict(self.games[0], fin=True, hs=2, **{"as": 1}), *self.games[1:]]
        state = self.run_round(games, hours=20)
        self.assertNotIn("1", state[0]["matches"])
        self.assertTrue(all(not row.get("shortlist_rank") for row in state[0]["matches"].values()))

    def test_draw_history_and_conflicting_form_change_risk(self):
        game = self.games[0]
        def played(n, home, away, hs, score):
            return {"h": home, "a": away, "hs": hs, "as": score, "fin": True,
                    "ko": (self.now - timedelta(days=15-n)).isoformat()}
        draws = [played(i, 2, 3, 1, 1) for i in range(6)]
        tied = predictor.predict_league_snapshot(game, draws, {}, {}, "pl")
        self.assertEqual(tied["picks"]["baseline"]["winner"], "draw")
        form = [played(i, 2, 3, 2, 0) for i in range(6)] + [played(i, 2, 3, 0, 1) for i in range(6, 11)]
        upset = predictor.predict_league_snapshot(game, form, {}, {}, "pl")
        self.assertGreater(upset["form_conflict"], 0)
        self.assertLess(upset["trial_probabilities"]["away"], upset["probabilities"]["away"])

    def test_trial_and_shown_prediction_are_scored_once_on_same_games(self):
        state = self.run_round(self.games)
        first = state[0]["matches"]["1"]
        self.assertIn("trial", first["picks"])
        self.assertAlmostEqual(sum(first["trial_probabilities"].values()), 100)
        shown = first["picks"][first["active_strategy_at_lock"]]
        games = [dict(self.games[0], fin=True, hs=shown["home_score"], **{"as": shown["away_score"]})]
        done = self.run_round(games, state, 20)
        self.assertEqual(done[3]["trained"], 1)
        report = done[2]["trial_by_season"]["2026-27"]
        self.assertEqual(report["total"], 1)
        self.assertEqual(report["active"]["exact_correct"], 1)
        self.assertEqual(report["trial"]["sample_size"], 1)
        self.assertIsNotNone(report["trial"]["outcome_brier"])
        again = self.run_round(games, done, 21)
        self.assertEqual(again[2]["trial_by_season"]["2026-27"], report)
        self.assertEqual(again[3]["trained"], 0)
        learning.validate_prediction_store(again[0], "pl")

    def test_goalkeeper_rate_is_not_multiplied_by_defenders(self):
        players = [{"team": 2, "element_type": role, "expected_goals_conceded": xgc, "minutes": minutes}
                   for role, xgc, minutes in [(1, 1, 60), (1, 0.5, 30), (2, 1.5, 90), (2, 1.5, 90)]]
        self.assertEqual(predictor.team_concession_rates(players), {2: 1.5})
        self.assertEqual(predictor.team_concession_rates(players[2:]), {})

    def test_fewer_than_five_and_draws_use_the_same_cutoff(self):
        def row(i, pct):
            return {"match_key": str(i), "active_strategy_at_lock": "baseline",
                    "picks": {"baseline": {"winner": "draw"}},
                    "probabilities": {"home": 20, "draw": pct, "away": 80-pct}}
        rows = [row(i, pct) for i, pct in enumerate([40, 56, 63, 51])]
        learning.rank_round(rows)
        self.assertEqual([r.get("shortlist_rank") for r in rows], [None, 2, 1, None])
        many = [row(i, 60) for i in reversed(range(8))]
        learning.rank_round(many)
        self.assertEqual([r.get("shortlist_rank") for r in many], [None, None, None, 5, 4, 3, 2, 1])

    def test_xgc_source_and_trial_probabilities(self):
        def predict(teams):
            return predictor.predict_league_snapshot(self.games[0], [], teams, {}, "pl")
        base = predict({})
        self.assertEqual(base, predict({2: {"xgc": 11.65}}))
        self.assertLess(predict({2: {"xgc": 0.6, "xgc_source": "keeper90"}})["expected_away_goals"],
                        base["expected_away_goals"])
        self.assertNotEqual(base["probabilities"], base["trial_probabilities"])
        self.assertEqual(base["picks"]["trial"]["winner"], max(base["trial_probabilities"], key=base["trial_probabilities"].get))

    def test_published_forecast_matches_active_strategy_at_lock(self):
        store = self.run_round(self.games)[0]
        row = store["matches"]["1"]
        row["active_strategy_at_lock"] = "v4"
        row["shortlist_rank"] = 1
        shown = learning_embed.league_forecasts(store)[row["match_key"]]
        self.assertEqual(shown["rh"], row["picks"]["v4"]["home_score"])
        self.assertEqual(shown["ra"], row["picks"]["v4"]["away_score"])
        self.assertEqual(shown["dp"], row["probabilities"]["draw"])
        self.assertEqual(shown["rank"], 1)
        self.assertNotIn("trial", shown)
        row["lock_verified"] = False
        self.assertNotIn(row["match_key"], learning_embed.league_forecasts(store))

    def test_fpl_feed_cannot_overwrite_prior_season_or_change_learning_ids(self):
        current = {"season": "2026-27", "fix": self.games, "teams": {"2": {"id": 2}}}
        archive = {"season": "2025-26", "archive": True, "fix": [{"fin": True, "ko": "2025-08-02T12:00Z"}]}
        cache = {"data": {"2025-26": archive, "2026-27": current}}
        fallback = embedded_cache.pl_season_data(cache, {"fix": self.games}, None)
        self.assertEqual(fallback["2025-26"], archive)
        self.assertEqual(fallback["2026-27"]["fix"], self.games)
        self.assertIn(2, fallback["2026-27"]["teams"])
        with self.assertRaises(ValueError):
            embedded_cache.pl_season_data({}, {"fix": self.games}, None)

    def test_mislabeled_fpl_duplicate_stays_in_store_but_not_in_metrics(self):
        game = {**self.games[0], "id": 129108}
        state = self.run_round([game])
        done = self.run_round([{**game, "fin": True, "hs": 1, "as": 0}], state, 15)
        store, model = done[:2]
        duplicate = {**store["matches"]["129108"], "season": "2025-26", "source_fixture_id": 42,
                     "match_id": 42, "match_key": "pl:2025-26:42"}
        store["matches"]["42"] = duplicate
        model["applied_match_keys"].append(duplicate["match_key"])
        model["training_stats"]["calibration_evidence"]["matches"] = 2
        cleaned = self.run_round([], done, 20)
        self.assertEqual(len(cleaned[0]["matches"]), 2)
        self.assertEqual(cleaned[2]["model_comparison"]["total"], 1)
        self.assertEqual(cleaned[2]["total_evaluated"], 1)
        self.assertEqual(cleaned[1]["training_stats"]["calibration_evidence"]["matches"], 1)
        again = self.run_round([], cleaned, 21)
        self.assertEqual(again[1], cleaned[1])
        self.assertNotIn(duplicate["match_key"], learning_embed.league_forecasts(store))

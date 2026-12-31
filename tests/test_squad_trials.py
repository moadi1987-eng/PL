import unittest
from copy import deepcopy

from website import squad_trials as trials
from website import squad_sources as sources
from website import league_learning as learning
from website import league_predictor as predictor
from website.learning_embed import league_forecasts
from website.league_predictor import competition_rule


class SquadTests(unittest.TestCase):
    def setUp(self):
        self.games = [
            {"id": i, "ko": f"2026-09-0{i}T15:00Z", "fin": True, "h": 1, "a": 2, "hs": 3, "as": 0}
            for i in range(1, 5)
        ]
        self.fixture = {"h": 1, "a": 2, "ko": "2026-09-12T15:00Z", "id": 12}
        self.base = {"probabilities": {"home": 40, "draw": 25, "away": 35},
                     "expected_home_goals": 1.3, "expected_away_goals": 1.2}

    def test_strength_uses_only_available_results(self):
        rated = trials.ratings(self.games, "2026-09-05T00:00Z")
        self.assertGreater(rated[1], rated[2])
        self.games.append(dict(self.games[-1], ko="2026-09-06T00:00Z", hs=0, **{"as": 6}))
        self.assertEqual(rated, trials.ratings(self.games, "2026-09-05T00:00Z"))
        self.assertEqual({}, trials.ratings(self.games, "2026-09-01T16:00Z"))
        self.assertEqual({}, trials.ratings([dict(self.games[0], fin=False)], "2026-09-05T00:00Z"))

    def test_comparable_strength_and_squad_variants(self):
        for league in ("pl", "laliga"):
            rule = competition_rule(league, self.fixture)
            power = trials.adjust(self.base, rule, 120)
            hurt = trials.adjust(self.base, rule, 120, .15, 0)
            self.assertGreater(power["probabilities"]["home"], 40)
            self.assertLess(hurt["probabilities"]["home"], power["probabilities"]["home"])
            self.assertAlmostEqual(sum(hurt["probabilities"].values()), 100)
            self.assertEqual(40, self.base["probabilities"]["home"])
            self.assertIn("winner", hurt["pick"])

    def test_earn_credit_only_once_for_reports_seen_before_kickoff(self):
        for league in ("pl", "laliga"):
            f = dict(self.fixture, e=5, season="2026-27")
            games = self.games + [f]
            data = {"loss": [.12, 0], "counts": [2, 0], "source": "test", "at": "2026-09-10T10:00Z"}
            model = predictor.default_model_state(league)
            store = {"matches": {}}

            def update(now):
                nonlocal store, model
                store, model, history, _ = learning.evolve_competition_state(
                    league=league, fixtures=[f], store=store, model=model, now=now,
                    snapshot_builder=trials.forecast_builder(league, games, {}, now, {12: data}),
                    model_trainer=predictor.train_factor_model)
                return history

            update("2026-09-10T11:00Z")
            self.assertTrue(next(iter(store["previews"].values()))["absence_test"])
            history = update("2026-09-11T11:00Z")
            row = store["matches"]["12"]
            self.assertGreater(row["elo"][0], row["elo"][1])
            locked = deepcopy(row)
            late = dict(data, at=f["ko"])
            trials.track_trials("2026-27", [f], {12: late})({}, history, store)
            self.assertFalse(store["lineup_trials"])
            valid = dict(data, at="2026-09-12T14:30Z")
            track = trials.track_trials("2026-27", [f], {12: valid})
            track({}, history, store)
            self.assertEqual(locked, row)
            self.assertEqual(valid["at"], league_forecasts(store)[row["match_key"]]["xi"]["at"])
            f.update(fin=True, hs=2, **{"as": 0})
            for time in ("2026-09-12T20:00Z", "2026-09-13T00:00Z"):
                history = track({}, update(time), store)
                for name, result in history["signal_tests"]["2026-27"].items():
                    self.assertEqual(result["total"], 0 if name == "late_absences" else 1)

    def test_fpl_is_limited_to_matching_codes_round_and_unavailable_players(self):
        bs = {"teams": [{"id": 8, "code": 71}, {"id": 7, "code": 45}],
              "events": [{"id": 4, "is_next": True}],
              "elements": [{"team": 7, "minutes": 800, "status": "i", "chance_of_playing_next_round": 0},
                           {"team": 8, "minutes": 780, "status": "i", "chance_of_playing_next_round": 50}]}
        games = [dict(self.fixture, e=4), dict(self.fixture, id=13, e=5)]
        reports = sources.fpl_reports(games, {1: {"c":"71"}, 2:{"c":45}}, bs)
        self.assertEqual([12], list(reports))
        self.assertEqual([0, 1], reports[12]["counts"])

    def test_injuries_exclude_doubtful_duplicates_and_wrong_fixture(self):
        item = {"player": {"id": 23, "type": "Missing Fixture"}, "team": {"name": "Barcelona"},
                "fixture": {"date": self.fixture["ko"]}}
        data = [item, item, dict(item, player={"id":24, "type":"Questionable"}),
                dict(item, player={"id":26, "type":"Missing Fixture"}, fixture={"date":"2026-09-11T15:00Z"})]
        result = sources.injury_reports([self.fixture], {1:{"n":"FC Barcelona"},2:{"n":"Real Madrid"}}, data)
        self.assertEqual([1, 0], result[12]["counts"])
        self.assertEqual({}, sources.injury_reports([], {}, []))

    def test_incomplete_or_duplicate_starters_not_accepted(self):
        lineup = [{"team":{"displayName":club}, "roster":[
            {"starter":True,"athlete":{"id":str(i+1)}} for i in range(11)
        ]} for club in ("Arsenal","Ipswich")]
        self.assertEqual(2, len(sources.starting_xi(lineup)))
        lineup[0]["roster"][0] = lineup[0]["roster"][1]
        self.assertEqual({}, sources.starting_xi(lineup))

    def test_estimated_absences_require_a_return_after_kickoff(self):
        def row(pid, until):
            return (f'<tr><td><table><tr><td><a href="/x/profil/spieler/{pid}"></a></td></tr></table></td>'
                    '<td><a title="Athletic Bilbao" href="/a/startseite/verein/621"></a></td>'
                    f'<td>Injury</td><td>{until}</td><td></td></tr>')
        page = ('<table class="items">' + row(1, "13/09/2026") * 2 + row(2, "12/09/2026")
                + row(3, "?") + row(4, "03/09/2026") + '</table>')
        clubs = {1: {"n": "Athletic Club"}, 2: {"n": "Sevilla"}}
        report = sources.estimated_reports([self.fixture], clubs, page)[12]
        self.assertEqual([1, 0], report["counts"])
        self.assertEqual({}, sources.estimated_reports([self.fixture], clubs, "No data"))

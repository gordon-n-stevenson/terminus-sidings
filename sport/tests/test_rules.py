"""Offline tests for the Sport screen's rules. Run: python3 -m unittest discover -s ~/trmnl-sport/tests"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sportlib import common, rules, sources, espn, logos  # noqa: E402


def yc(name, m):
    return dict(k="yc", name=name, m=m)


def rc(name, m):
    return dict(k="rc", name=name, m=m)


class CardState(unittest.TestCase):
    def test_rugby_yellow_shows_for_ten_minutes(self):
        b, cards = rules.card_state([yc("Gorgadze", 33)], "rugby", "in", False, 41)
        self.assertEqual(b, [dict(k="yc", name="Gorgadze", back="43'")])
        self.assertEqual(cards[0]["mins"], "33' · back 43'")

    def test_rugby_yellow_gone_after_ten_minutes(self):
        b, cards = rules.card_state([yc("Gorgadze", 33)], "rugby", "in", False, 43)
        self.assertEqual((b, cards), ([], []))

    def test_rugby_yellow_upgraded_to_red_shows_red_only(self):
        b, cards = rules.card_state([yc("Paul", 50), rc("Paul", 55)], "rugby", "in", False, 56)
        self.assertEqual([c["k"] for c in cards], ["rc"])
        self.assertEqual(b[0]["k"], "rc")

    def test_rugby_full_time_keeps_reds_only(self):
        _, cards = rules.card_state([yc("A", 75), rc("B", 60)], "rugby", "post", False, 80)
        self.assertEqual([c["name"] for c in cards], ["B"])

    def test_half_time_no_sin_bin_badge_but_card_still_listed(self):
        b, cards = rules.card_state([yc("Delhommel", 41)], "rugby", "in", True, 41)
        self.assertEqual(b, [])
        self.assertEqual(len(cards), 1)

    def test_football_yellows_stay_all_match(self):
        b, cards = rules.card_state([yc("Findlay", 5)], "soccer", "post", False, 90)
        self.assertEqual(b, [])
        self.assertEqual(cards[0]["mins"], "5'")


class GuardScores(unittest.TestCase):
    def setUp(self):
        common.log = lambda *a: None
        rules.log = common.log

    def card(self, a, b):
        return dict(id="rugby:1", sport="rugby", state="in", a=dict(score=a), b=dict(score=b))

    def test_stale_drop_is_held(self):
        st = {}
        rules.guard_scores(st, self.card("19", "5"), False, 1000)
        c = self.card("14", "5")
        rules.guard_scores(st, c, False, 1060)
        self.assertEqual(c["a"]["score"], "19")

    def test_drop_accepted_after_four_minutes(self):
        st = {}
        rules.guard_scores(st, self.card("19", "5"), False, 1000)
        rules.guard_scores(st, self.card("14", "5"), False, 1060)
        c = self.card("14", "5")
        rules.guard_scores(st, c, False, 1060 + 240)
        self.assertEqual(c["a"]["score"], "14")

    def test_official_source_drop_accepted_at_once(self):
        st = {}
        rules.guard_scores(st, self.card("19", "5"), False, 1000)
        c = self.card("14", "5")
        rules.guard_scores(st, c, True, 1010)
        self.assertEqual(c["a"]["score"], "14")

    def test_cricket_untouched(self):
        st, c = {}, dict(id="cricket:1", sport="cricket", state="in", a=dict(score="379"), b=dict(score="12/1"))
        rules.guard_scores(st, c, False, 0)
        self.assertEqual(st, {})


class Impact(unittest.TestCase):
    def card(self, sport, a, b):
        return dict(sport=sport, comp="X", a=dict(name="Leinster", score=a, mine=True, id="1"),
                    b=dict(name="Pau", score=b, mine=False, id="2"))

    def test_union_win_with_try_bonus_and_table(self):
        out = rules.rugby_impact(self.card("rugby", "43", "12"), {"a": 7}, {"1": dict(group="Pool 1", rank="1", pts="10")})
        self.assertEqual(out, ["Leinster 5 pts (win + try bonus) · Pool 1: 1st on 10 pts"])

    def test_union_losing_bonus(self):
        self.assertEqual(rules.rugby_impact(self.card("rugby", "20", "25"), {"a": 2}, {}), ["Leinster 1 pt (loss + losing bonus)"])

    def test_league_and_football_points(self):
        self.assertEqual(rules.rugby_impact(self.card("rugby-league", "22", "12"), {}, {}), ["Leinster 2 pts"])
        self.assertEqual(rules.rugby_impact(self.card("soccer", "1", "1"), {}, {}), ["Leinster 1 pt"])


class StatsBand(unittest.TestCase):
    def test_fraction_and_percent_inputs(self):
        rows = rules.stats_band({"possession": 0.67}, {"possession": 0.33})
        self.assertEqual((rows[0]["a"], rows[0]["b"], rows[0]["share"]), ("67%", "33%", 67))
        rows = rules.stats_band({"Possession": 52}, {"Possession": 48}, [("Possession", "Possession", "pct")])
        self.assertEqual(rows[0]["a"], "52%")

    def test_missing_stat_skipped(self):
        self.assertEqual(rules.stats_band({"metres": 300}, {}), [])


class Cricket(unittest.TestCase):
    def test_formats(self):
        k = common.cricket_kind
        self.assertEqual([k(dict(fmt=f)) for f in ("Test", "First-class", "T20I", "Twenty20", "ODI", "")],
                         ["multi", "multi", "t20", "t20", "od", "od"])

    def test_womens_dropped(self):
        ev = dict(fmt="Women T20", comp="", label="", teams=[dict(name="NZ-W")])
        self.assertTrue(espn.is_womens(ev, dict(competitions=[dict(competitors=[])])))


class Decoders(unittest.TestCase):
    def test_nuxt_devalue(self):
        data = [{"data": 1}, {"match-1": 2}, {"data": 3}, {"minute": 4, "teams": 5}, 41, [6, 7], "Leinster", "Pau"]
        html = f'<script id="__NUXT_DATA__" type="application/json">{json.dumps(data)}</script>'
        out = sources.nuxt_data(html)
        self.assertEqual(out["match-1"]["data"], {"minute": 41, "teams": ["Leinster", "Pau"]})

    def test_football_formation_lines(self):
        self.assertEqual(espn._soccer_line("G")[0], 0)
        self.assertEqual(espn._soccer_line("CD-L"), (1, 0))
        self.assertEqual(espn._soccer_line("CF-R"), (5, 2))

    def test_logo_overrides(self):
        self.assertEqual(logos.logo_tone("https://a.espncdn.com/combiner/i?img=/i/teamlogos/soccer/500/257.png&w=160", {}), "dark")


if __name__ == "__main__":
    unittest.main()

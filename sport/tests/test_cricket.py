"""Offline tests for the cricket match detail. Run: python3 -m unittest discover -s sport/tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sportlib import cricket  # noqa: E402


def ball(over_no, kind="run", runs=0, day=1, session=1, period=1, bat="Smith", bowler="Starc",
         complete=False, extras=None, out_text=""):
    """A play-by-play item shaped like ESPN's (only the fields the code reads)."""
    inn = dict(totalRuns=runs, wides=0, noBalls=0, byes=0, legByes=0, day=day, session=session)
    inn.update(extras or {})
    return dict(playType=dict(description=kind), period=period, innings=inn, scoreValue=runs,
                over=dict(number=over_no, complete=complete),
                bowler=dict(athlete=dict(displayName=f"Mitchell {bowler}", lastName=bowler)),
                batsman=dict(athlete=dict(displayName=f"Steve {bat}", lastName=bat),
                             runs=0 if extras else runs),
                dismissal=dict(dismissal=bool(out_text), text=out_text))


class BallChips(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(cricket.ball_chip(ball(1, "no run")), dict(t="", k="dot"))
        self.assertEqual(cricket.ball_chip(ball(1, "run", 2)), dict(t="2", k="run"))
        self.assertEqual(cricket.ball_chip(ball(1, "four", 4)), dict(t="4", k="four"))
        self.assertEqual(cricket.ball_chip(ball(1, "six", 6)), dict(t="6", k="six"))
        self.assertEqual(cricket.ball_chip(ball(1, "out", out_text="X b Y 3 (4b)")), dict(t="Out", k="w"))

    def test_extras(self):
        self.assertEqual(cricket.ball_chip(ball(1, "wide", 1, extras=dict(wides=1))), dict(t="W", k="x"))
        self.assertEqual(cricket.ball_chip(ball(1, "wide", 5, extras=dict(wides=5))), dict(t="5W", k="x"))
        self.assertEqual(cricket.ball_chip(ball(1, "no ball", 1, extras=dict(noBalls=1))), dict(t="NB", k="x"))
        self.assertEqual(cricket.ball_chip(ball(1, "leg bye", 4, extras=dict(legByes=4))), dict(t="4LB", k="lb"))
        self.assertEqual(cricket.ball_chip(ball(1, "bye", 1, extras=dict(byes=1))), dict(t="B", k="lb"))

    def test_run_of_four_is_not_a_boundary(self):   # all-run four: a plain run, not the boundary chip
        self.assertEqual(cricket.ball_chip(ball(1, "run", 4)), dict(t="4", k="run"))


class LastOvers(unittest.TestCase):
    def test_newest_first_and_current_innings_only(self):
        items = [ball(9, "four", 4, period=1)] + [ball(1, "run", 1, complete=i == 5) for i in range(6)] + [
            ball(2, "no run", bowler="Cummins"), ball(2, "out", out_text="A b B 0 (1b)", bowler="Cummins")]
        for x in items[1:]:
            x["period"] = 2
        ov = cricket.last_overs(items, n=5)
        self.assertEqual([o["no"] for o in ov], [2, 1])
        self.assertEqual(ov[0]["bowler"], "Cummins")
        self.assertEqual((ov[0]["runs"], ov[0]["wkts"], ov[0]["done"]), (0, 1, False))
        self.assertEqual((ov[1]["runs"], ov[1]["done"]), (6, True))

    def test_keeps_only_n(self):
        items = [ball(n, "run", 1) for n in range(1, 10)]
        self.assertEqual([o["no"] for o in cricket.last_overs(items, n=3)], [9, 8, 7])


class Chart(unittest.TestCase):
    def test_manhattan_scale(self):
        overs = [dict(no=2, runs=12, wkts=1), dict(no=1, runs=3, wkts=0)]
        self.assertEqual([b["h"] for b in cricket.manhattan(overs)], [25, 100])
        self.assertEqual(cricket.chart_top([dict(runs=13)]), 14)   # even, so the halfway label is whole
        self.assertEqual(cricket.chart_top([dict(runs=2)]), 6)


class Session(unittest.TestCase):
    def test_latest_session_totals_and_best(self):
        items = [ball(1, "six", 6, session=1)]   # previous session: ignored
        items += [ball(2, "four", 4, session=2, bat="Head") for _ in range(3)]
        items += [ball(3, "run", 1, session=2, bat="Labuschagne"),
                  ball(3, "wide", 1, session=2, extras=dict(wides=1)),
                  ball(3, "out", session=2, bat="Labuschagne", bowler="Henry", out_text="L b Henry 1 (2b)"),
                  ball(3, "out", session=2, bat="Carey", bowler="Henry", out_text="Carey run out (Latham) 0 (1b)")]
        s = cricket.session_summary(items)
        self.assertEqual((s["session"], s["runs"], s["wkts"], s["overs"]), (2, 14, 2, "1"))
        self.assertEqual(s["bat"], "Head 12 (3)")
        self.assertEqual(s["bowl"], "Henry 1/0")   # the run out isn't the bowler's wicket

    def test_scoring_mix(self):
        items = [ball(1, "no run"), ball(1, "no run"), ball(1, "four", 4), ball(1, "wide", 1, extras=dict(wides=1))]
        mix = {m["k"]: m["pct"] for m in cricket.session_summary(items)["mix"]}
        self.assertEqual(mix, dict(dot=50, four=25, extra=25))

    def test_empty(self):
        self.assertIsNone(cricket.session_summary([]))


class Intervals(unittest.TestCase):
    NOTES = [dict(type="matchnote", text="Drinks: New Zealand - 173/3 in 71.0 overs (HM Nicholls 87)"),
             dict(type="matchnote", text="New Zealand: 200 runs in 82.1 overs (494 balls), Extras 9"),
             dict(type="matchnote", text="Lunch: New Zealand - 207/4 in 85.0 overs (HM Nicholls 115, DJ Mitchell 1)")]

    def test_lunch_while_score_unchanged(self):
        self.assertEqual(cricket.interval_from_notes(self.NOTES, "New Zealand", 207, 4), "Lunch")

    def test_play_resumed(self):
        self.assertIsNone(cricket.interval_from_notes(self.NOTES, "New Zealand", 209, 4))

    def test_drinks_is_not_an_interval(self):
        notes = self.NOTES + [dict(type="matchnote", text="Drinks: New Zealand - 238/4 in 97.0 overs (x)")]
        self.assertIsNone(cricket.interval_from_notes(notes, "New Zealand", 238, 4))

    def test_innings_break_until_the_chase_starts(self):
        notes = [dict(type="matchnote", text="Innings Break: Australia - 379/10 in 112.5 overs (SM Boland 0)")]
        self.assertEqual(cricket.interval_from_notes(notes, "New Zealand", 0, 0, fresh=True), "Innings break")
        self.assertIsNone(cricket.interval_from_notes(notes, "New Zealand", 4, 0, fresh=False))

    def test_stumps(self):
        notes = [dict(type="matchnote", text="End Of Day: New Zealand - 383/7 in 144.0 overs (TA Blundell 58)")]
        self.assertEqual(cricket.interval_from_notes(notes, "New Zealand", 383, 7), "Stumps")


class Lines(unittest.TestCase):
    def test_last_wicket_with_how_out(self):
        fow = [dict(athlete=dict(lastName="Phillips"), runsScored=79, ballsFaced=154)]
        items = [ball(144, "out", out_text="GD Phillips  b Rocchiccioli 79 (154b 6x4 0x6) SR: 51.29")]
        self.assertEqual(cricket.last_wicket(fow, items), "Phillips b Rocchiccioli 79 (154)")
        items = [ball(144, "out", out_text="TA Blundell c PJ Cummins b MA Starc 70 (140b 4x4) SR: 50")]
        fow = [dict(athlete=dict(lastName="Blundell"), runsScored=70, ballsFaced=140)]
        self.assertEqual(cricket.last_wicket(fow, items), "Blundell c Cummins b Starc 70 (140)")
        items = [ball(99, "out", out_text="DJ Mitchell st &dagger;AT Carey b Rocchiccioli 24 (62b 1x4 1x6) SR: 38.7")]
        fow = [dict(athlete=dict(lastName="Mitchell"), runsScored=24, ballsFaced=62)]
        self.assertEqual(cricket.last_wicket(fow, items), "Mitchell st Carey b Rocchiccioli 24 (62)")

    def test_last_wicket_without_ball_by_ball(self):
        fow = [dict(athlete=dict(lastName="Head"), runsScored=3, ballsFaced=12)]
        self.assertEqual(cricket.last_wicket(fow, []), "Head 3 (12)")

    def test_chase_rate(self):
        bits = cricket.situation("t20", dict(runRate="8.10", remainingOvers="5.0"), "180", 150, "India need 30 runs")
        self.assertEqual(bits[:3], ["India need 30 runs", "need 6.00 an over", "RR 8.10"])

    def test_break_lines(self):
        done = dict(period=1, team="Australia", runs=179, wkts=6, ov="20", limit="20")
        self.assertEqual(cricket.break_line(done, "t20"), "Target 180 from 20 overs, 9.00 an over")
        done = dict(period=1, team="Australia", runs=379, wkts=10, ov="112.5", limit="")
        self.assertEqual(cricket.break_line(done, "multi"), "Australia 379 all out in 112.5 overs")


class Bowling(unittest.TestCase):
    def test_card_in_bowling_order(self):
        cards = [dict(headline="Bowling", playerDetails=[
            dict(playerName="MA Starc", overs="27.0", maidens="7", conceded="56", wickets="2"),
            dict(playerName="PJ Cummins", overs="28.0", maidens="5", conceded="83", wickets="0"),
            dict(playerName="TM Head", overs="", maidens="", conceded="", wickets="")])]
        self.assertEqual(cricket.bowling_card(cards), [dict(name="Starc", o="27", m="7", r="56", w="2"),
                                                       dict(name="Cummins", o="28", m="5", r="83", w="0")])


class Apply(unittest.TestCase):
    def test_scores_and_tops_at_innings_break(self):
        card = dict(state="in", a=dict(id="2", score="379", sub=""), b=dict(id="5", score="", sub=""))
        cd = dict(teams={"2": dict(inns=[dict(score="379", ov="112.5")]), "5": dict(inns=[])},
                  batting="", kind="multi", period=2, status="Day 2  Session 2", interval="Innings break",
                  crease=[], attack=[], tops=dict(bat=[dict(name="Clayton", r=144, b=250)], bowl=[]))
        cricket.apply_cricket(card, cd)
        self.assertEqual(card["a"]["sub"], "112.5 ov")
        self.assertTrue(card["cr"]["tops_shown"])
        self.assertEqual(card["cr"]["crease"][0]["name"], "Clayton")
        self.assertEqual((card["cr"]["day"], card["cr"]["session"]), ("2", "2"))


if __name__ == "__main__":
    unittest.main()

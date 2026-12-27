import pytest

from builders import batting, down, pitching, player, snapshot, up
from ootp_assistant.config import Rules
from ootp_assistant.models import BattingLine, LeagueTotals, PitchingLine
from ootp_assistant.recommend import Report, recommend, role, score, trend
from ootp_assistant.store import Recent

R = Rules()
S = snapshot()


def pairs(report):
    return [(s.down.id, s.up.id) for s in report.swaps]


def run(*players, recents=None):
    return recommend(snapshot(*players), recents or {}, R)


def test_batter_scores():
    assert score(down("1B", 17, .180), S, R) == pytest.approx(.667, abs=.001)
    assert score(up("1B", 45, 1.050), S, R) == pytest.approx(.717, abs=.001)


def test_pitcher_scores():
    assert score(player("P", pitching(12, 9.0)), S, R) == pytest.approx(5.79, abs=.01)
    assert score(player("P", pitching(14 + 2 / 3, 0.0), first=False), S, R) == pytest.approx(3.48, abs=.01)


def test_farm_score_is_relative_to_farm_average():
    hot_league = snapshot(farm=LeagueTotals(batting(1000, .900), pitching(1000, 6.0)))
    assert score(up("1B", 100, .900), hot_league, R) == pytest.approx(.750 * .85)


def test_roles():
    assert role(player("P", pitching(10, 4, g=4, gs=2))) == "SP"
    assert role(player("P", pitching(10, 4, g=4, gs=1))) == "RP"
    assert role(player("P", None)) == "RP"
    assert role(up("SS")) == "SS"


def test_recommends_better_farm_player():
    d, u = down("1B", 17, .180), up("1B", 45, 1.050)
    swap, = run(d, u).swaps
    assert (swap.down, swap.up, swap.check_position, swap.small_sample) == (d, u, False, True)
    assert swap.gap == pytest.approx(.049, abs=.001)


def test_small_gap_is_not_recommended():
    assert run(down("1B", 100, .750), up("1B", 100, 1.000)).swaps == ()  # .750 대 .744


def test_big_samples_are_not_marked_small():
    assert run(down("1B", 50), up("1B", 50)).swaps[0].small_sample is False


def test_recent_never_changes_swaps():
    d, u = down("1B"), up("1B")
    recents = {d.id: Recent(batting(40, 1.500), 14), u.id: Recent(batting(40, .100), 14)}
    assert run(d, u).swaps == run(d, u, recents=recents).swaps


def test_good_season_bad_recent_is_only_caution():
    p = down("CF", 200, .900)
    report = run(p, recents={p.id: Recent(batting(40, .500), 14)})
    assert (report.swaps, report.cautions) == ((), (p,))
    assert run(p, recents={p.id: Recent(batting(40, .850), 14)}).cautions == ()


def test_trend_needs_enough_recent_playing_time():
    p = down("CF", 200, .800)
    assert trend(p, Recent(batting(20, .700), 14), R) == -1
    assert trend(p, Recent(batting(19, .100), 14), R) == 0
    assert trend(p, Recent(batting(20, .900), 14), R) == 1
    assert trend(p, None, R) == 0
    arm = player("P", pitching(30, 3.0))
    assert trend(arm, Recent(pitching(5, 4.5), 14), R) == -1
    assert trend(arm, Recent(pitching(5, 1.5), 14), R) == 1


def test_same_position_wins_over_same_group():
    d2, dss, u2 = down("2B", ops=.500), down("SS", ops=.300), up("2B")
    swap, = run(d2, dss, u2).swaps
    assert (swap.down, swap.check_position) == (d2, False)


def test_group_match_needs_position_check():
    d, u = down("2B"), up("SS")
    swap, = run(d, u).swaps
    assert (swap.down, swap.up, swap.check_position) == (d, u, True)


def test_infield_does_not_match_outfield_but_dh_matches_both():
    assert run(down("2B"), up("CF")).swaps == ()
    assert run(down("DH"), up("CF")).swaps[0].check_position is True
    assert len(run(down("3B"), up("DH")).swaps) == 1


def test_catcher_only_pairs_with_catcher():
    assert run(down("C"), up("1B"), up("DH")).swaps == ()
    assert len(run(down("C"), up("C")).swaps) == 1


def test_starter_never_pairs_with_reliever():
    d = player("P", pitching(20, 9.0, g=4, gs=4))
    assert run(d, player("P", pitching(20, 0.0, g=9), first=False)).swaps == ()
    u = player("P", pitching(20, 0.0, g=4, gs=4), first=False)
    assert pairs(run(d, u)) == [(d.id, u.id)]


def test_player_appears_once_and_max_five():
    downs = [down("LF", ops=.300 + i / 100) for i in range(7)]
    ups = [up("LF", ops=1.200 - i / 100) for i in range(7)]
    got = pairs(run(*downs, *ups))
    assert got == [(d.id, u.id) for d, u in zip(downs[:5], ups[:5])]


def test_sorts_batters_and_pitchers_by_relative_gap():
    arm_d, arm_u = player("P", pitching(100, 9.0)), player("P", pitching(100, 0.5), first=False)
    bat_d, bat_u = down("1B", ops=.600), up("1B")
    assert pairs(run(bat_d, bat_u, arm_d, arm_u))[0] == (arm_d.id, arm_u.id)


def test_19_pa_goes_to_watch_not_swaps():
    d, u19, u20 = down("1B"), up("1B", pa=19, ops=3.0), up("1B", pa=20, ops=3.0)
    assert run(d, u19).swaps == () and run(d, u19).watch == (u19,)
    assert len(run(d, u20).swaps) == 1 and run(d, u20).watch == ()


def test_watch_only_has_good_players():
    assert run(up("1B", pa=10, ops=.700)).watch == ()


def test_injured_and_inactive_are_excluded():
    d, u = down("1B"), up("1B")
    hurt = up("1B", injured=True)
    assert run(d, hurt).swaps == ()
    assert run(up("1B", pa=10, injured=True)).watch == ()
    assert run(down("1B", active=False), u).swaps == ()
    assert run(down("1B", injured=True), u).swaps == ()


def test_zero_pa_and_zero_ip_are_excluded():
    empty = [player("1B", BattingLine()), player("1B", BattingLine(pa=2, bb=2)), player("P", PitchingLine(g=1, er=3)),
             player("1B", None)]
    report = run(*empty, up("1B"), player("P", pitching(20, 0.0), first=False))
    assert report == Report((), (), ())


def test_no_league_stats_returns_empty_report():
    none = LeagueTotals(BattingLine(), PitchingLine())
    assert recommend(snapshot(down("1B"), up("1B", 10), first=none, farm=none), {}, R) == Report((), (), ())

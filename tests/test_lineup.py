import itertools
import time
from dataclasses import replace

import pytest

from builders import player, snapshot
from ootp_assistant.config import Rules
from ootp_assistant.lineup import Batter, Rates, best_order, expected_runs, pick_nine, profile, rates, solve, traffic, woba
from ootp_assistant.models import BattingLine, LeagueTotals, PitchingLine

RULES = Rules()
OUT = Batter(Rates(0, 0, 0, 0, 0, 0))
LEAGUE = BattingLine(pa=10000, ab=8800, h=2400, d=430, t=40, hr=230, bb=950, k=1800, hp=130, sf=70)


def hitter(bb=.09, hp=.01, s=.16, d=.045, t=.004, hr=.02):
    return Batter(Rates(bb, hp, s, d, t, hr))


def line(pa, bb=0, s=0, d=0, t=0, hr=0, hp=0):
    return BattingLine(pa=pa, ab=pa - bb - hp, h=s + d + t + hr, d=d, t=t, hr=hr, bb=bb, hp=hp)


def snap(*players, league=LEAGUE):
    totals = LeagueTotals(league, PitchingLine())
    return snapshot(*(replace(p, club_id=1) for p in players), first=totals, farm=totals)


def nine(**kw):
    """포지션마다 한 명과 후보 한 명."""
    good = line(300, bb=30, s=50, d=14, t=1, hr=8)
    return [player(pos, good, name=pos) for pos in ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")]


def test_nobody_reaches_base_means_no_runs():
    assert expected_runs([OUT] * 9) == 0


def test_home_run_or_out_lineup_matches_closed_form():
    p = .1  # 홈런 아니면 아웃: 이닝당 3*p/(1-p)점
    assert expected_runs([Batter(Rates(0, 0, 0, 0, 0, p))] * 9) == pytest.approx(27 * p / (1 - p), rel=1e-4)


def test_walk_or_out_lineup_matches_closed_form():
    p = .3  # 볼넷만 있으면 이닝의 네 번째 출루부터 1점씩
    from math import comb
    inning = sum((n - 3) * comb(n + 2, 2) * p**n * (1 - p)**3 for n in range(4, 200))
    assert expected_runs([Batter(Rates(p, 0, 0, 0, 0, 0))] * 9) == pytest.approx(9 * inning, rel=1e-4)


def test_single_scores_runner_from_second():
    order = [Batter(Rates(0, 0, 0, 1, 0, 0)), Batter(Rates(0, 0, 1, 0, 0, 0))] + [OUT] * 7
    # 1회: 2루타, 단타(61%로 1점), 아웃 3개. 이후 3이닝마다 아웃 7개로 한 바퀴를 돈다
    assert expected_runs(order) == pytest.approx(4 * .61, abs=.001)


def test_best_order_matches_full_search_for_few_kinds():
    star, weak, average = hitter(bb=.14, hr=.05), hitter(s=.10, hr=.005), hitter()
    players = [average] * 7 + [star, weak]
    top = max(expected_runs(_place(average, star, a, weak, b)) for a, b in itertools.permutations(range(9), 2))
    assert expected_runs([players[i] for i in best_order(players)]) == pytest.approx(top, abs=1e-6)


def _place(average, star, a, weak, b):
    order = [average] * 9
    order[a], order[b] = star, weak
    return order


def test_best_order_is_a_permutation_and_fast_enough():
    players = [hitter(bb=.05 + i / 100, s=.18 - i / 200, hr=.005 + (i * 5 % 9) / 200) for i in range(9)]
    start = time.perf_counter()
    order = best_order(players)
    assert sorted(order) == list(range(9))
    assert time.perf_counter() - start < 6
    assert expected_runs([players[i] for i in order]) >= expected_runs(players)


def test_rates_regress_home_runs_faster_than_doubles():
    p = player("LF", line(100, hr=10, d=10))
    r = rates(p, snap(p), RULES)
    assert r.hr == pytest.approx((10 + 73 * .023) / 173)
    assert r.d == pytest.approx((10 + 690 * .043) / 790)
    assert (r.d - .043) / (.1 - .043) < (r.hr - .023) / (.1 - .023)


def test_farm_record_is_discounted_and_counts_when_first_team_record_is_short():
    p = replace(player("LF", None), farm=line(200, s=20, bb=10))
    r = rates(p, snap(p), RULES)
    assert r.bb == pytest.approx((10 * .85 + 51 * .095) / 251)
    assert rates(replace(p, farm=None), snap(p), RULES).bb == pytest.approx(.095)


def test_no_league_record_or_pitcher_gives_nothing():
    p = player("LF", line(10, s=3))
    assert rates(p, snap(p, league=BattingLine()), RULES) is None
    assert solve(snap(*nine(), league=BattingLine()), RULES, {}) is None


def test_woba_uses_run_values():
    assert woba(Rates(.1, .01, .15, .05, .005, .03)) == pytest.approx(
        .690 * .1 + .722 * .01 + .888 * .15 + 1.271 * .05 + 1.616 * .005 + 2.101 * .03)


def test_picks_best_healthy_player_at_each_position_and_best_rest_as_dh():
    team = nine()
    star = line(300, bb=50, s=50, d=15, hr=25)
    better, hurt = player("2B", star, name="강타자"), player("SS", star, name="부상자", injured=True)
    farm = player("LF", star, first=False, name="이군")
    arm = player("P", PitchingLine(outs=90))
    spots = {s.position: s for s in pick_nine(snap(*team, better, hurt, farm, arm), RULES, {})}
    assert len(spots) == 9 and spots["2B"].player.name == "강타자"
    assert "부상자" not in {s.player.name for s in spots.values()} and spots["SS"].player.name == "SS"
    assert not any(s.check for s in spots.values())


def test_missing_position_is_filled_from_same_group_and_flagged():
    team = [p for p in nine() if p.name != "CF"]
    extra = player("LF", line(200, bb=20, s=30, d=8, hr=4), name="LF2")
    spots = {s.position: s for s in pick_nine(snap(*team, extra), RULES, {})}
    assert spots["CF"].player.name in ("LF", "LF2") and spots["CF"].check is True


def test_too_few_hitters_gives_nothing():
    assert pick_nine(snap(*nine()[:8]), RULES, {}) == ()
    assert solve(snap(*nine()[:8]), RULES, {}) is None


def test_user_pick_is_used_until_player_is_unavailable():
    team = nine()
    bench = player("SS", line(100, s=10), name="벤치")
    s = snap(*team, bench)
    spots = {x.position: x for x in pick_nine(s, RULES, {"2B": bench.id})}
    assert (spots["2B"].player.name, spots["2B"].check, spots["2B"].picked) == ("벤치", True, True)
    assert len({x.player.id for x in spots.values()}) == 9
    gone = replace(s, players=tuple(replace(p, on_first_team=False) if p.name == "벤치" else p for p in s.players))
    assert {x.position: x for x in pick_nine(gone, RULES, {"2B": bench.id})}["2B"].player.name == "2B"


def test_solution_has_everything_the_screen_needs():
    team = nine()
    team[0] = replace(team[0], first=line(300, bb=50, s=50, d=15, hr=25))
    bench = player("RF", line(80, s=10), name="벤치")
    r = solve(snap(*team, bench), RULES, {})
    assert [s.slot for s in r.spots] == list(range(1, 10))
    assert r.runs >= r.by_woba > 0
    assert [p.name for p in r.bench] == ["벤치"]
    assert r.spots[0].appearances > r.spots[8].appearances
    assert all(len(s.close) == len(set(s.close)) and s.slot not in s.close for s in r.spots)


def test_traffic_of_first_batter_has_fewest_runners():
    order = [hitter()] * 9
    appearances, runners = traffic(order)
    assert appearances == sorted(appearances, reverse=True)
    assert min(runners) == runners[0]


def platoon(bats, pa=0, left=.300, right=.300):
    def split(n, avg):
        return BattingLine(pa=n, ab=n, h=round(n * avg)) if n else None
    return replace(player("LF", line(300, bb=30, s=50, d=14, hr=8)), bats=bats, vs_left=split(pa, left),
                   vs_right=split(pa * 3, right))


def ratio(p, against):
    s = snap(p)
    return woba(rates(p, s, RULES, against)) / woba(rates(p, s, RULES))


def test_platoon_without_record_uses_average_split():
    assert ratio(platoon("L"), "L") == pytest.approx(1 - .086 * .75)
    assert ratio(platoon("L"), "R") == pytest.approx(1 + .086 * .25)
    assert ratio(platoon("R"), "L") == pytest.approx(1 + .061 * .75)
    assert ratio(platoon("R"), "R") == pytest.approx(1 - .061 * .25)
    assert ratio(platoon("S"), "L") == ratio(platoon(""), "R") == 1


def test_own_platoon_record_counts_little():
    extreme = platoon("L", pa=100, left=.100, right=.400)
    # 관측 차이: (.4-.1)/.325, 100타석 / (100 + 1000)만큼만 믿는다
    skill = ((.300 / .325) * 100 + .086 * 1000) / 1100
    assert ratio(extreme, "L") == pytest.approx(1 - skill * .75, rel=1e-3)


def test_player_who_started_elsewhere_can_take_that_position():
    team = [p for p in nine() if p.name != "2B"]
    star = replace(player("LF", line(300, bb=50, s=50, d=15, hr=25), name="오소리오"), starts=((4, 7), (7, 10)))
    once = replace(player("SS", line(300, bb=50, s=50, d=15, hr=25), name="한번"), starts=((4, 1),))
    spots = {s.position: s for s in pick_nine(snap(*team, star, once), RULES, {})}
    assert (spots["2B"].player.name, spots["2B"].check) == ("오소리오", False)


def test_solve_against_left_changes_values():
    team = [replace(p, bats="L" if i % 2 else "R") for i, p in enumerate(nine())]
    s = snap(*team)
    left, right = solve(s, RULES, {}, "L"), solve(s, RULES, {}, "R")
    assert left.against == "L" and left.runs != right.runs


WALK, SINGLE = Rates(1, 0, 0, 0, 0, 0), Rates(0, 0, 1, 0, 0, 0)


def nine_of(*first):
    return [*first] + [OUT] * (9 - len(first))


def test_sure_steal_scores_on_single():
    # 볼넷 뒤 도루에 성공하면 단타에 61%로 득점한다. 1번 타자는 1·3·5·8회에 나온다
    order = nine_of(Batter(WALK, steal=1, success=1), Batter(SINGLE))
    assert expected_runs(order) == pytest.approx(4 * .61, abs=.001)
    assert expected_runs(nine_of(Batter(WALK), Batter(SINGLE))) == 0


def test_caught_stealing_costs_an_out():
    free, caught = Batter(Rates(.3, 0, 0, 0, 0, .1)), Batter(Rates(.3, 0, 0, 0, 0, .1), steal=1, success=0)
    # 볼넷이 곧 아웃이 되므로 홈런 아니면 아웃인 타선과 같다. 단, 2루가 비어 있을 때만 뛰므로 늘 1루에서 잡힌다
    assert expected_runs([caught] * 9) == pytest.approx(27 * .1 / .9, rel=1e-3)
    assert expected_runs([free] * 9) > expected_runs([caught] * 9)


def test_double_play_ends_inning_only_with_runner_on_first():
    bases = Rates(.3, 0, .1, 0, 0, .05)
    never, always = [Batter(bases)] * 9, [Batter(bases, gdp=1)] * 9
    assert expected_runs(always) < expected_runs(never)
    solo = [Batter(Rates(0, 0, 0, 0, 0, .1), gdp=1)] * 9  # 1루 주자가 없으면 병살도 없다
    assert expected_runs(solo) == pytest.approx(27 * .1 / .9, rel=1e-4)


def running(pa=100, **kw):
    base = line(pa, bb=pa // 10, s=pa // 5)
    return replace(player("LF", base), first=replace(base, **kw))


def test_steal_and_double_play_records_are_regressed():
    league = replace(LEAGUE, sb=130, cs=50, gdp=200)
    p = running(sb=10, cs=2, gdp=0)
    b = profile(p, snap(p, league=league), RULES)
    on_first = LEAGUE.bb + LEAGUE.hp + LEAGUE.h - LEAGUE.d - LEAGUE.t - LEAGUE.hr
    plain = profile(running(), snap(p, league=league), RULES)
    assert b.steal > plain.steal > 0
    assert b.success == pytest.approx((10 + 94 * 130 / 180) / (12 + 94))
    # 1루에 30번 나가 12번 시도했다: (12 + 39 * 리그 시도율) / (30 + 39)
    assert b.steal / plain.steal == pytest.approx((12 + 39 * 180 / on_first) / (39 * 180 / on_first), rel=1e-6)
    assert b.gdp == plain.gdp and 0 < b.gdp < .5


def test_no_league_steals_means_no_attempts():
    b = profile(running(), snap(running()), RULES)
    assert (b.steal, b.gdp) == (0, 0)

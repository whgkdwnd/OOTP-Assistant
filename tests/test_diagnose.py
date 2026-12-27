from dataclasses import replace
from datetime import date

import pytest

from builders import AVERAGE, batting, player
from ootp_assistant.config import Rules
from ootp_assistant.diagnose import Market, diagnose, kind
from ootp_assistant.models import BattingLine, LeagueTotals, PitchingLine, Snapshot
from ootp_assistant.store import LeagueRecent

RULES = Rules()
ME = 1


def hits(pa, h):
    """진짜 합산이 되는 타격 기록. OPS = 2 * h / pa."""
    return BattingLine(pa=pa, ab=pa, h=h)


def bat(pa, ops):
    return hits(pa, round(pa * ops / 2))


def regulars(pos="2B", mine=60, others=range(70, 160, 10), pa=200):
    """우리(1)와 상대 9개 구단(2~10)의 주전. 값은 안타 수라 클수록 좋다."""
    return [replace(player(pos, hits(pa, h)), club_id=club) for club, h in enumerate([mine, *others], 1)]


def farmhand(club, ops, pos="2B", pa=100, **kw):
    return replace(player(pos, batting(pa, ops), first=False, **kw), club_id=club)


def snap(*players, first=AVERAGE):
    clubs = tuple((c, f"팀{c}") for c in sorted({p.club_id for p in players}))
    return Snapshot("A.lg", date(2026, 5, 20), ME, "KIA", tuple(p for p in players if p.club_id == ME),
                    first, AVERAGE, tuple(p for p in players if p.club_id != ME), clubs)


def recent(players, values, pa=50, days=14):
    """values: 구단 순서대로 최근 안타 수."""
    return LeagueRecent({p.id: hits(pa, h) for p, h in zip(players, values)}, days)


def only(result):
    assert len(result.weaknesses) == 1
    return result.weaknesses[0]


@pytest.mark.parametrize("now, season, expected", [
    (8, 8, "진짜 약점"), (10, 10, "진짜 약점"), (8, 7, "일시 부진"), (8, None, "일시 부진"),
    (7, 10, None), (None, 8, "시즌 약점"), (None, 7, None), (None, None, None)])
def test_kinds(now, season, expected):
    assert kind(now, season, 10, 10, RULES) == expected


def test_real_weakness_has_both_ranks():
    team = regulars()
    w = only(diagnose(snap(*team), recent(team, [5, *range(10, 19)]), RULES))
    assert (w.role, w.kind, w.recent.rank, w.season.rank, w.season.clubs) == ("2B", "진짜 약점", 10, 10, 10)
    assert w.recent.line == hits(50, 5)


def test_season_only_while_collecting():
    d = diagnose(snap(*regulars()), None, RULES)
    assert (only(d).kind, only(d).recent, d.days, d.strengths) == ("시즌 약점", None, 0, ())


def test_strength_is_recent_top_three():
    team = regulars(mine=60)
    d = diagnose(snap(*team), recent(team, [15, 16, 17, 5, 6, 7, 8, 9, 10, 11]), RULES)
    assert [(s.role, s.recent.rank, s.season.rank) for s in d.strengths] == [("2B", 3, 10)]
    d = diagnose(snap(*team), recent(team, [15, 16, 17, 18, 6, 7, 8, 9, 10, 11]), RULES)
    assert (d.weaknesses, d.strengths) == ((), ())


def test_order_is_real_then_season_then_slump_then_worst_rank():
    slump, real9, real10, season = (regulars("C", mine=200), regulars("1B", mine=75), regulars("2B"), regulars("3B"))
    low, ninth = [5, *range(10, 19)], [10, 5, *range(11, 19)]
    lines = {}
    for team, values in ((slump, low), (real9, ninth), (real10, low)):
        lines |= recent(team, values).lines
    d = diagnose(snap(*slump, *real9, *real10, *season), LeagueRecent(lines, 14), RULES)
    assert [(w.role, w.kind) for w in d.weaknesses] == [
        ("2B", "진짜 약점"), ("1B", "진짜 약점"), ("3B", "시즌 약점"), ("C", "일시 부진")]


def test_position_is_skipped_when_we_or_five_clubs_lack_records():
    def short(clubs):
        return [replace(p, first=hits(19, 5)) if p.club_id in clubs else p for p in regulars()]
    assert diagnose(snap(*short({1})), None, RULES).weaknesses == ()
    assert diagnose(snap(*short({2, 3, 4, 5, 6})), None, RULES).weaknesses == ()
    w = only(diagnose(snap(*short({2, 3, 4, 5})), None, RULES))
    assert (w.season.rank, w.season.clubs) == (6, 6)


def test_club_with_nobody_at_position_counts_as_lacking():
    fillers = regulars("CF", mine=200)
    assert diagnose(snap(*fillers, *regulars()[:5]), None, RULES).weaknesses == ()


def test_club_record_sums_players_including_demoted():
    team = regulars(mine=60)
    demoted = replace(player("2B", batting(50, .7), first=False), club_id=ME, first=hits(100, 90))
    d = diagnose(snap(*team, demoted), None, RULES)
    assert d.weaknesses == ()  # 150안타/300타석이면 최하위가 아니다


def test_era_ranks_low_as_good():
    team = [replace(player("P", PitchingLine(outs=300, er=er, g=10, gs=10)), club_id=c)
            for c, er in enumerate([80, *range(20, 65, 5)], 1)]
    assert (only(diagnose(snap(*team), None, RULES)).role) == "SP"
    best = [replace(p, first=replace(p.first, er=5)) if p.club_id == ME else p for p in team]
    assert diagnose(snap(*best), None, RULES).weaknesses == ()


def test_rival_farm_has_its_own_three_slots():
    team = regulars()
    first = [replace(player("2B", bat(150, 1.0 + i / 100)), club_id=2 + i) for i in range(5)]
    farm = [farmhand(2 + i, 1.5 + i / 100) for i in range(5)]
    w = only(diagnose(snap(*team, *first, *farm), None, RULES))
    assert (len(w.rival_first), len(w.rival_farm)) == (3, 3)
    assert all(t.player.on_first_team for t in w.rival_first)
    assert not any(t.player.on_first_team for t in w.rival_farm)


def test_gap_is_measured_against_our_most_used_first_team_player():
    backup = replace(player("2B", hits(30, 5)), club_id=ME)
    good = farmhand(ME, 1.100)
    w = only(diagnose(snap(*regulars(mine=60), backup, good), None, RULES))
    ours = (200 * .600 + 100 * .750) / 300
    theirs = (100 * 1.100 + 100 * .750) / 200 * .85
    assert [t.player.id for t in w.own_farm] == [good.id]
    assert w.own_farm[0].gap == pytest.approx(theirs - ours, abs=1e-5)


def test_farm_target_is_discounted():
    team = regulars(mine=75, others=[76] * 9)
    same = bat(100, .900)
    first = replace(player("2B", same), club_id=2)
    w = only(diagnose(snap(*team, first, farmhand(3, .900)), None, RULES))
    assert first.id in {t.player.id for t in w.rival_first}
    assert w.rival_farm == ()


def test_available_players_come_first():
    team = regulars(others=[65] * 9)  # 상대 주전은 모두 기준 미달
    alone = replace(player("2B", bat(150, 1.3)), club_id=2)
    pair = [replace(player("2B", bat(150, 1.0 + i / 10)), club_id=3) for i in range(2)]
    w = only(diagnose(snap(*team, alone, *pair), None, RULES))
    assert [(t.player.id, t.peers) for t in w.rival_first] == [(pair[1].id, 2), (pair[0].id, 2), (alone.id, 1)]


def test_blocked_means_better_first_teamer_at_same_role():
    team = regulars(others=[65] * 9)
    star = replace(player("2B", bat(300, 1.4)), club_id=3)
    other_position = replace(player("C", bat(300, 1.4)), club_id=2)
    free, blocked = farmhand(2, 1.5), farmhand(3, 1.3)
    w = only(diagnose(snap(*team, star, other_position, free, blocked), None, RULES))
    assert [(t.player.id, t.blocked) for t in w.rival_farm] == [(blocked.id, True), (free.id, False)]


def test_injured_and_small_samples_are_never_targets():
    bad = [farmhand(ME, 2., injured=True), farmhand(2, 2., injured=True), farmhand(3, 2., pa=19),
           replace(player("2B", bat(150, 2.), injured=True), club_id=4),
           replace(player("2B", bat(19, 2.)), club_id=5)]
    w = only(diagnose(snap(*regulars(others=[65] * 9), *bad), None, RULES))
    assert (w.own_farm, w.rival_first, w.rival_farm) == ((), (), ())


def test_slump_only_has_own_farm():
    team = regulars(mine=100, others=[65] * 9)
    mine, theirs = farmhand(ME, 2.), farmhand(2, 2.)
    w = only(diagnose(snap(*team, mine, theirs), recent(team, [5, *range(10, 19)]), RULES))
    assert w.kind == "일시 부진"
    assert ([t.player.id for t in w.own_farm], w.rival_first, w.rival_farm) == ([mine.id], (), ())


def test_no_regular_means_no_targets():
    team = regulars()
    team[0] = replace(team[0], on_first_team=False, active=False, farm=None)  # 유일한 2루수가 2군에 있다
    w = only(diagnose(snap(*team, farmhand(ME, 2.), farmhand(2, 2.)), None, RULES))
    assert (w.own_farm, w.rival_first, w.rival_farm) == ((), (), ())


def test_empty_league_returns_empty_diagnosis():
    none = LeagueTotals(BattingLine(), PitchingLine())
    d = diagnose(snap(player("2B", None, name="신인"), first=none), LeagueRecent({}, 3), RULES)
    assert (d.weaknesses, d.strengths) == ((), ())


def test_tells_whether_anything_was_ranked():
    assert diagnose(snap(*regulars(mine=200)), None, RULES).ranked is True
    assert diagnose(snap(*regulars()[:3]), None, RULES).ranked is False


@pytest.mark.parametrize("rank, clubs, expected", [
    (4, 6, None), (5, 6, None), (6, 6, "시즌 약점"), (7, 8, "시즌 약점"), (6, 8, None), (8, 10, "시즌 약점")])
def test_weak_range_shrinks_when_few_clubs_are_ranked(rank, clubs, expected):
    assert kind(None, rank, 0, clubs, RULES) == expected


def test_blocked_ignores_tiny_samples_and_injured_first_teamers():
    team = regulars(others=[65] * 9)
    tiny = replace(player("2B", hits(1, 0)), club_id=2)
    hurt = replace(player("2B", bat(300, 1.4), injured=True), club_id=3)
    a, b = farmhand(2, 1.1), farmhand(3, 1.1)
    w = only(diagnose(snap(*team, tiny, hurt, a, b), None, RULES))
    assert {t.player.id: t.blocked for t in w.rival_farm} == {a.id: False, b.id: False}


def test_missing_regular_is_reported():
    team = regulars()
    assert only(diagnose(snap(*team), None, RULES)).has_regular is True
    team[0] = replace(team[0], on_first_team=False, active=False, farm=None)
    assert only(diagnose(snap(*team), None, RULES)).has_regular is False


def test_middle_positions_are_listed_worst_first():
    team = [*regulars("C", mine=95), *regulars("1B", mine=115), *regulars("2B")]
    d = diagnose(snap(*team), None, RULES)
    assert [w.role for w in d.weaknesses] == ["2B"]
    assert [(o.role, o.recent, o.season.rank) for o in d.others] == [("C", None, 7), ("1B", None, 5)]


def test_market_lists_our_first_team_by_playing_time():
    team = regulars(mine=60)
    backup = replace(player("2B", hits(30, 5), injured=True), club_id=ME)
    market = Market(snap(*team, backup, farmhand(ME, 1.1), replace(player("2B", None), club_id=ME)), RULES)
    assert [p.id for p in market.regulars("2B")] == [team[0].id, backup.id]
    assert market.regulars("SS") == ()


def test_market_targets_depend_on_base_player():
    team = regulars(mine=90, others=[65] * 9)  # 주전은 OPS .900
    weak = replace(player("2B", bat(150, .400)), club_id=ME)
    middle = replace(player("2B", bat(200, .900)), club_id=4)
    market = Market(snap(*team, weak, middle), RULES)
    assert market.targets("2B", team[0])[1] == ()
    assert [t.player.id for t in market.targets("2B", weak)[1]][0] == middle.id

from dataclasses import replace

from builders import down, pitching, player, snapshot, up
from ootp_assistant.models import PitchTools, Tools
from ootp_assistant.tools import AXES, PITCH_AXES, compare, fielding_pool, pool_name


def tools(v=100, **kw):
    return Tools(**(dict(contact=v, power=v, speed=v, infield=v, infield_arm=v, outfield=v, outfield_arm=v, catcher=v,
                         catcher_arm=v) | kw))


def league():
    """능력치가 10~200인 상대 1군 내야수 20명."""
    return tuple(replace(down("SS"), club_id=3, tools=tools(i * 10)) for i in range(1, 21))


def snap(*players):
    return replace(snapshot(*players), rivals=league())


def test_percentile_among_first_team_batters():
    a = replace(up("2B"), tools=tools(105, power=500))
    b = replace(up("2B"), tools=tools(1))
    got = compare(snap(a, b), "2B", a, b)
    assert [x.name for x in got] == list(AXES)
    assert [(x.a, x.b) for x in got] == [(50, 0), (100, 0), (50, 0), (50, 0), (50, 0)]


def test_fielding_uses_values_for_the_position():
    a = replace(up("LF"), tools=tools(105, outfield=500, outfield_arm=500, infield=1, infield_arm=1))
    assert [x.a for x in compare(snap(a), "LF", a, a)][3:] == [100, 100]
    assert [x.a for x in compare(snap(a), "2B", a, a)][3:] == [0, 0]
    assert [x.a for x in compare(snap(a), "DH", a, a)][3:] == [100, 100]  # 지명타자는 각자의 주 포지션으로 본다


def test_missing_report_or_pitcher_gives_nothing():
    a, b = replace(up("2B"), tools=tools()), up("2B")
    assert compare(snap(a, b), "2B", a, b) is None
    assert compare(snap(a), "SP", a, a) is None


def arm(v, starter, club=1, **kw):
    line = pitching(40, 4., g=8, gs=8 if starter else 0)
    values = dict(stuff=v, movement=v, control=v, stamina=v, velocity=v) | kw
    return replace(player("P", line), club_id=club, tools=PitchTools(**values))


def test_pitchers_are_compared_within_their_role():
    starters = tuple(arm(i * 10, True, 3) for i in range(1, 21))
    relievers = tuple(arm(i, False, 3) for i in range(1, 21))
    a, b = arm(105, True), arm(55, True, control=500)
    s = replace(snapshot(up("2B")), rivals=starters + relievers)
    got = compare(s, "SP", a, b)
    assert [x.name for x in got] == list(PITCH_AXES)
    assert [(x.a, x.b) for x in got] == [(50, 25), (50, 25), (50, 100), (50, 25), (50, 25)]
    assert [x.a for x in compare(s, "RP", a, b)] == [100] * 5
    assert (pool_name(s, "SP"), pool_name(s, "RP"), pool_name(s, "2B")) == ("KBO 1군 선발", "KBO 1군 불펜", "KBO 1군 타자")


def test_few_pitchers_in_role_are_compared_with_all_pitchers():
    s = replace(snapshot(up("2B")), rivals=tuple(arm(i * 10, False, 3) for i in range(1, 21)))
    assert [x.a for x in compare(s, "SP", arm(105, True), arm(1, True))] == [50] * 5
    assert pool_name(s, "SP") == "KBO 1군 투수"


def test_batter_and_pitcher_cannot_be_compared():
    a = replace(up("2B"), tools=tools())
    assert compare(snap(a), "2B", a, arm(1, True)) is None
    assert compare(snap(a), "SP", a, arm(1, True)) is None


def fielders(position, values, **kw):
    return tuple(replace(down(position), club_id=3, tools=tools(infield=v, infield_arm=v), **kw) for v in values)


def test_fielding_is_compared_with_same_position():
    first_basemen, shortstops = fielders("1B", range(10, 110, 10)), fielders("SS", range(200, 300, 10))
    a = replace(up("1B"), tools=tools(infield=105, infield_arm=55))
    s = replace(snapshot(a), rivals=first_basemen + shortstops)
    assert [x.a for x in compare(s, "1B", a, a)][3:] == [100, 50]
    assert [x.a for x in compare(s, "SS", a, a)][3:] == [0, 0]
    assert (fielding_pool(s, "1B"), fielding_pool(s, "SS")) == ("1B", "SS")


def test_players_who_started_there_count_as_same_position():
    regulars = fielders("2B", range(10, 100, 10))  # 9명
    moved = fielders("SS", [500], starts=((4, 3),))
    a = replace(up("2B"), tools=tools(infield=95))
    assert fielding_pool(replace(snapshot(a), rivals=regulars + fielders("SS", [500])), "2B") == "infield"
    s = replace(snapshot(a), rivals=regulars + moved)
    assert fielding_pool(s, "2B") == "2B"
    assert compare(s, "2B", a, a)[3].a == 90


def test_too_few_in_group_uses_all_batters():
    a = replace(up("C"), tools=tools())
    assert fielding_pool(snap(a), "C") == ""

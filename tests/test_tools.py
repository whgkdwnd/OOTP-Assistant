from dataclasses import replace

from builders import down, snapshot, up
from ootp_assistant.models import Tools
from ootp_assistant.tools import AXES, compare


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

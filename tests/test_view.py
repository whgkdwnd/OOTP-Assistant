from dataclasses import replace

import pytest

from builders import batting, down, pitching, player, snapshot, up
from ootp_assistant.config import Rules
from ootp_assistant.recommend import recommend
from ootp_assistant.store import Recent
from ootp_assistant.ui.view import build_view

R = Rules()


def view(*players, recents=None, demoted=None, **kw):
    snap = snapshot(*players)
    return build_view(snap, recommend(snap, recents or {}, replace(R, max_swaps=1000)), recents or {}, demoted or {}, R, **kw)


def pair():
    return down("1B", 17, .180, name="최태완"), up("1B", 45, 1.050, name="정해원")


def cards(v):
    return v.now + v.later


def test_swap_card_text():
    c, = view(*pair()).later
    assert (c.position, c.stat, c.gap, c.check) == ("1루", "OPS", "+.049", False)
    assert (c.down.name, c.down.amount, c.down.season, c.down.recent) == ("최태완", "17", ".180", "–")
    assert (c.up.name, c.up.amount, c.up.season, c.up.origin) == ("정해원", "45", "1.050", "2군 1루수")
    assert (c.down.origin, c.unit) == ("1군 1루수", "타석")
    assert c.notes == ("기록이 적어 아직 믿기 어렵습니다",)


def test_adjusted_values_explain_the_gap():
    c, = cards(view(down("1B", 300, .600), up("1B", 300, 1.100)))
    assert round(float(c.up.adjusted) - float(c.down.adjusted), 3) == pytest.approx(float(c.gap), abs=.0011)


def test_small_samples_go_to_later():
    v = view(down("1B", 49, .100), up("1B", 200, 1.200), down("C", 50, .100), up("C", 50, 1.200))
    assert ([c.position for c in v.now], [c.position for c in v.later]) == (["포수"], ["1루"])
    assert v.empty == ""


def test_only_small_samples_says_not_yet():
    assert view(*pair()).empty == "아직 확실한 교체는 없습니다. 아래 선수는 기록이 더 쌓이면 다시 보세요."


def test_certain_swaps_are_not_pushed_out_by_small_samples():
    small = [p for _ in range(6) for p in (down("LF", 49, .000), up("LF", 49, 3.000))]
    v = view(*small, down("C", 100, .600), up("C", 100, 1.000))
    assert ([c.position for c in v.now], len(v.later)) == (["포수"], 4)


def test_pitcher_text():
    d = player("P", pitching(12 + 1 / 3, 9.0, g=3, gs=3), name="황동하")
    u = player("P", pitching(60, 0.0, g=9, gs=9), first=False, name="홍민규")
    c, = cards(view(d, u))
    assert (c.position, c.stat, c.unit, c.down.amount, c.down.season) == ("선발", "ERA", "이닝", "12.1", "9.00")
    assert c.up.origin == "2군 선발" and c.gap.startswith("-")


def test_recent_text():
    d, u = pair()
    assert view(d, u).days == 0
    recents = {d.id: Recent(batting(20, .050), 6), u.id: Recent(batting(0, None), 6)}
    v = view(d, u, recents=recents)
    c, = cards(v)
    assert v.days == 6
    assert (c.down.recent, c.up.recent) == (".050 ▼", "출전 없음")


def test_demoted_note():
    d, u = pair()
    assert "5일 전 2군으로 내려갔습니다" in cards(view(d, u, demoted={u.id: 5}))[0].notes


def test_position_check_and_other_league_reference():
    d = down("2B", name="윤도현")
    u = replace(up("SS", name="박민"), first=batting(3, .000))
    c, = cards(view(d, u))
    assert (c.position, c.check) == ("2루", True)
    assert c.notes == ("박민의 주 포지션은 유격수입니다. 수비가 되는지 확인하세요", "박민 1군 3타석 OPS .000")


def test_group_filter():
    arm = [player("P", pitching(60, 9.0, g=9, gs=9)), player("P", pitching(60, 0.0, g=9, gs=9), first=False)]
    everyone = [*arm, down("DH"), up("DH"), *pair()]
    positions = lambda g: {c.position for c in cards(view(*everyone, group=g))}
    assert positions("전체") == {"선발", "지명", "1루"}
    assert positions("선발") == {"선발"}
    assert positions("내야") == {"1루"}
    assert positions("외야") == positions("포수") == positions("불펜") == set()


def test_filter_shows_candidates_beyond_top_five():
    many = [p for i in range(6) for p in (down("LF", ops=.100), up("LF", ops=1.500))]
    c = [down("C", ops=.500), up("C", ops=1.000)]
    snap = snapshot(*many, *c)
    report = recommend(snap, {}, replace(R, max_swaps=1000))
    assert len(cards(build_view(snap, report, {}, {}, R))) == 5
    assert len(cards(build_view(snap, report, {}, {}, R, group="포수"))) == 1


def test_empty_text():
    assert view(down("1B")).empty == "지금 바꿀 만한 선수가 없습니다"


def test_caution_and_watch_lines():
    p, w = down("CF", 200, .900, name="김호령"), up("RF", 8, 1.200, name="김지용")
    v = view(p, w, recents={p.id: Recent(batting(40, .500), 14)}, demoted={w.id: 3})
    c, = v.cautions
    assert (c.position, c.name, c.amount, c.season, c.recent, c.note) == ("중견", "김호령", "200타석", ".900", ".500 ▼", "")
    o, = v.watch
    assert (o.position, o.name, o.amount, o.season, o.recent, o.note) == (
        "우익", "김지용", "8타석", "1.200", "–", "3일 전 내려감")

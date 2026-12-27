from dataclasses import replace

from builders import batting, down, pitching, player, snapshot, up
from ootp_assistant.config import Rules
from ootp_assistant.recommend import recommend
from ootp_assistant.store import Recent
from ootp_assistant.ui.view import Row, build_view

R = Rules()


def view(*players, recents=None, demoted=None, **kw):
    snap = snapshot(*players)
    return build_view(snap, recommend(snap, recents or {}, replace(R, max_swaps=1000)), recents or {}, demoted or {}, R, **kw)


def pair():
    return down("1B", 17, .180, name="최태완"), up("1B", 45, 1.050, name="정해원")


def cards(v):
    return v.now + v.later


def test_swap_card_text():
    v = view(*pair())
    c, = v.later
    assert (c.position, c.gap, c.note) == ("1B", "OPS +.049", "")
    assert c.down == Row("최태완", "17타석", "OPS .180", "–")
    assert c.up == Row("정해원", "45타석", "OPS 1.050", "–")
    assert v.title == "KIA 엔트리 점검 · 2026-04-17 · 1군 1명"


def test_small_samples_go_to_later():
    v = view(down("1B", 49, .100), up("1B", 200, 1.200), down("C", 50, .100), up("C", 50, 1.200))
    assert ([c.position for c in v.now], [c.position for c in v.later]) == (["C"], ["1B"])
    assert v.empty == ""


def test_only_small_samples_says_not_yet():
    assert view(*pair()).empty == "아직 확실한 교체는 없습니다. 아래 선수는 기록이 더 쌓이면 다시 보세요."


def test_certain_swaps_are_not_pushed_out_by_small_samples():
    small = [p for _ in range(6) for p in (down("LF", 49, .000), up("LF", 49, 3.000))]
    v = view(*small, down("C", 100, .600), up("C", 100, 1.000))
    assert ([c.position for c in v.now], len(v.later)) == (["C"], 4)


def test_pitcher_text():
    d = player("P", pitching(12 + 1 / 3, 9.0, g=3, gs=3), name="황동하")
    u = player("P", pitching(60, 0.0, g=9, gs=9), first=False, name="홍민규")
    c, = cards(view(d, u))
    assert (c.position, c.down) == ("선발", Row("황동하", "12.1이닝", "ERA 9.00", "–"))
    assert c.gap.startswith("ERA -")


def test_recent_text():
    d, u = pair()
    assert (view(d, u).period, view(d, u).collecting) == ("최근", True)
    recents = {d.id: Recent(batting(20, .050), 6), u.id: Recent(batting(0, None), 6)}
    v = view(d, u, recents=recents)
    c, = cards(v)
    assert (v.period, v.collecting) == ("최근 6일", False)
    assert (c.down.recent, c.up.recent) == ("OPS .050 ▼", "출전 없음")


def test_demoted_text():
    d, u = pair()
    assert cards(view(d, u, demoted={u.id: 5}))[0].note == "정해원 5일 전 내려감"


def test_position_check_and_other_league_reference():
    d = down("2B", name="윤도현")
    u = replace(up("SS", name="박민"), first=batting(3, .000))
    c, = cards(view(d, u))
    assert c.position == "SS→2B"
    assert c.note == "주의: 포지션 확인 필요 · 참고: 박민 1군 3타석 OPS .000"


def test_group_filter():
    arm = [player("P", pitching(60, 9.0, g=9, gs=9)), player("P", pitching(60, 0.0, g=9, gs=9), first=False)]
    everyone = [*arm, down("DH"), up("DH"), *pair()]
    positions = lambda g: {c.position for c in cards(view(*everyone, group=g))}
    assert positions("전체") == {"선발", "DH", "1B"}
    assert positions("선발") == {"선발"}
    assert positions("내야") == {"1B"}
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
    v = view(p, w, recents={p.id: Recent(batting(40, .500), 14)})
    assert v.cautions == ("CF 김호령  200타석 OPS .900  최근 14일 OPS .500 ▼",)
    assert v.watch == ("RF 김지용  8타석 OPS 1.200",)

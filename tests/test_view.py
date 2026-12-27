from dataclasses import replace

from builders import batting, down, pitching, player, snapshot, up
from ootp_assistant.config import Rules
from ootp_assistant.recommend import recommend
from ootp_assistant.store import Recent
from ootp_assistant.ui.view import build_view

R = Rules()


def view(*players, recents=None, demoted=None, **kw):
    snap = snapshot(*players)
    return build_view(snap, recommend(snap, recents or {}, R), recents or {}, demoted or {}, R, **kw)


def pair():
    return down("1B", 17, .180, name="최태완"), up("1B", 45, 1.050, name="정해원")


def test_swap_card_text():
    v = view(*pair())
    c, = v.swaps
    assert c.position == "1B"
    assert c.down == "↓ 최태완  17타석 OPS .180  최근 수집 중"
    assert c.up == "↑ 정해원  45타석 OPS 1.050  최근 수집 중"
    assert c.detail == "차이: 보정 OPS +.049 · 주의: 표본 적음"
    assert v.title == "KIA 엔트리 점검 · 2026-04-17 · 1군 1명"
    assert v.empty == ""


def test_pitcher_text():
    d = player("P", pitching(12 + 1 / 3, 9.0, g=3, gs=3), name="황동하")
    u = player("P", pitching(60, 0.0, g=9, gs=9), first=False, name="홍민규")
    c, = view(d, u).swaps
    assert (c.position, c.down) == ("선발", "↓ 황동하  12.1이닝 ERA 9.00  최근 수집 중")
    assert c.detail.startswith("차이: 보정 ERA -")


def test_recent_text():
    d, u = pair()
    recents = {d.id: Recent(batting(20, .050), 6), u.id: Recent(batting(0, None), 6)}
    c, = view(d, u, recents=recents).swaps
    assert c.down.endswith("  최근 6일 OPS .050 ▼")
    assert c.up.endswith("  최근 6일 출전 없음")


def test_demoted_text():
    d, u = pair()
    assert view(d, u, demoted={u.id: 5}).swaps[0].up.endswith("  5일 전 내려감")


def test_position_check_and_other_league_reference():
    d = down("2B", name="윤도현")
    u = replace(up("SS", name="박민"), first=batting(3, .000))
    c, = view(d, u).swaps
    assert c.position == "SS→2B"
    assert "포지션 확인 필요" in c.detail
    assert c.detail.endswith("참고: 박민 1군 3타석 OPS .000")


def test_group_filter():
    arm = [player("P", pitching(60, 9.0, g=9, gs=9)), player("P", pitching(60, 0.0, g=9, gs=9), first=False)]
    everyone = [*arm, down("DH"), up("DH"), *pair()]
    positions = lambda g: {c.position for c in view(*everyone, group=g).swaps}
    assert positions("전체") == {"선발", "DH", "1B"}
    assert positions("선발") == {"선발"}
    assert positions("내야") == {"1B"}
    assert positions("외야") == positions("포수") == positions("불펜") == set()


def test_filter_shows_candidates_beyond_top_five():
    many = [p for i in range(6) for p in (down("LF", ops=.100), up("LF", ops=1.500))]
    c = [down("C", ops=.500), up("C", ops=1.000)]
    snap = snapshot(*many, *c)
    report = recommend(snap, {}, replace(R, max_swaps=1000))
    assert len(build_view(snap, report, {}, {}, R).swaps) == 5
    assert len(build_view(snap, report, {}, {}, R, group="포수").swaps) == 1


def test_empty_text():
    assert view(down("1B")).empty == "지금 바꿀 만한 선수가 없습니다"


def test_caution_and_watch_lines():
    p, w = down("CF", 200, .900, name="김호령"), up("RF", 8, 1.200, name="김지용")
    v = view(p, w, recents={p.id: Recent(batting(40, .500), 14)})
    assert v.cautions == ("CF 김호령  200타석 OPS .900  최근 14일 OPS .500 ▼",)
    assert v.watch == ("RF 김지용  8타석 OPS 1.200  최근 수집 중",)

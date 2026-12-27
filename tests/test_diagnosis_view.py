from dataclasses import replace

import pytest

from builders import batting, down, pitching, player, snapshot, up
from ootp_assistant.diagnose import Diagnosis, Ranked, Standing, Target, Weakness
from ootp_assistant.ui.view import build_diagnosis

SNAP = replace(snapshot(down("2B")), clubs=((1, "KIA"), (3, "두산"), (4, "LG")))


def standing(ops, rank):
    return Standing(batting(100, ops), rank, 10)


def target(p, club, peers=0, blocked=False):
    return Target(replace(p, club_id=club), .1, peers, blocked)


MINE = target(up("2B", 88, .910, name="박OO"), 1, blocked=True)
FIRST = target(down("2B", 150, .860, name="김OO"), 3, peers=2)
FARM = target(up("2B", 95, .980, name="이OO"), 4, blocked=True)
WEAK = Weakness("2B", "진짜 약점", standing(.520, 9), standing(.610, 8), (MINE,), (FIRST,), (FARM,))
DIAGNOSIS = Diagnosis((WEAK,), (Ranked("3B", standing(1.010, 1), standing(.950, 1)), Ranked("SS", standing(.900, 2), None)), 14, True,
                      (Ranked("C", standing(.700, 5), standing(.700, 6)),))


def rows(diagnosis, snap=SNAP):
    return build_diagnosis(snap, diagnosis).rows


def only_weak(w, **kw):
    return rows(replace(DIAGNOSIS, weaknesses=(w,), strengths=(), others=(), **kw))[0]


def groups(row):
    return {name: [(c.name, c.club, c.amount, c.season, c.note) for c in found] for name, found in row.groups}


def test_all_positions_from_weak_to_strong():
    assert [(r.role, r.tag, r.rank, r.season_rank) for r in rows(DIAGNOSIS)] == [
        ("2루", "진짜 약점", "9위", "8위"), ("포수", "", "5위", "6위"), ("유격", "강점", "2위", "–"),
        ("3루", "강점", "1위", "1위")]


def test_weakness_detail():
    r = rows(DIAGNOSIS)[0]
    assert r.summary == "최근 OPS .520 9위 · 시즌 OPS .610 8위"
    assert groups(r) == {
        "우리 2군": [("박OO", "", "88타석", ".910", "")],
        "상대 1군": [("김OO", "두산", "150타석", ".860", "같은 자리에 좋은 선수 2명")],
        "상대 2군": [("이OO", "LG", "95타석", ".980", "1군에 더 나은 선수 있음")]}


def test_lone_rival_has_no_note():
    assert groups(only_weak(replace(WEAK, rival_first=(replace(FIRST, peers=1),))))["상대 1군"][0][4] == ""


def test_empty_group_says_none():
    r = only_weak(replace(WEAK, rival_farm=()))
    assert (groups(r)["상대 2군"], r.none) == ([], "기준을 넘는 선수가 없습니다")


def test_slump_hides_rival_groups():
    r = only_weak(replace(WEAK, kind="일시 부진", rival_first=(), rival_farm=()))
    assert list(groups(r)) == ["우리 2군"]


def test_bar_uses_recent_rank_and_season_rank_while_collecting():
    assert rows(DIAGNOSIS)[0].fill == pytest.approx(.2)  # 10개 구단 중 9위
    line = pitching(60, 6.0)
    r = only_weak(Weakness("RP", "시즌 약점", None, Standing(line, 10, 10), (), (), ()), days=0)
    assert (r.role, r.summary, r.rank, r.season_rank, r.fill) == ("불펜", "시즌 ERA 6.00 10위", "10위", "", pytest.approx(.1))


def test_position_without_recent_rank_keeps_columns_honest():
    r = only_weak(replace(WEAK, kind="시즌 약점", recent=None))
    assert (r.rank, r.season_rank, r.fill) == ("–", "8위", 0)


def test_other_positions_explain_missing_candidates():
    r = rows(DIAGNOSIS)[1]
    assert (r.groups, r.none) == ((), "약점이 아니라서 보강 후보를 찾지 않았습니다.")


def test_period_and_empty_text():
    assert build_diagnosis(SNAP, DIAGNOSIS).days == 14
    assert build_diagnosis(SNAP, DIAGNOSIS).empty == ""
    assert build_diagnosis(SNAP, Diagnosis()).empty == "순위를 매길 기록이 아직 부족합니다"


def test_rank_tells_when_only_some_clubs_are_ranked():
    r = only_weak(replace(WEAK, recent=None, season=Standing(batting(100, .610), 6, 6)))
    assert (r.season_rank, r.summary) == ("6/6위", "시즌 OPS .610 6개 구단 중 6위")


def test_missing_regular_text():
    r = only_weak(replace(WEAK, own_farm=(), rival_first=(), rival_farm=(), has_regular=False))
    assert r.none == "비교할 우리 1군 선수가 없습니다"


def test_unreadable_rivals_text():
    v = build_diagnosis(replace(SNAP, rivals_ok=False), Diagnosis())
    assert v.empty == "다른 구단의 기록을 올바르게 읽지 못해 진단하지 않습니다"


def squad():
    """2루 주전(좋음)과 백업(나쁨), 그 사이 성적의 상대 선수."""
    main = replace(down("2B", 200, .900, name="주전이"), club_id=1)
    sub = replace(down("2B", 100, .300, name="백업이", injured=True), club_id=1)
    rival = replace(down("2B", 200, .850, name="상대이"), club_id=3)
    return main, sub, replace(SNAP, players=(sub, main), rivals=(rival,))


def one(snap, kind=None, bases=None):
    s = standing(.900, 5)
    d = (Diagnosis((replace(WEAK, kind=kind),), (), 14, True) if kind else
         Diagnosis((), (), 14, True, (Ranked("2B", s, s),)))
    return build_diagnosis(snap, d, bases=bases or {}).rows[0]


def test_shows_our_regular_and_backups():
    main, sub, snap = squad()
    r = one(snap, "진짜 약점")
    assert [(p.id, p.name, p.regular, p.injured, p.amount, p.season) for p in r.players] == [
        (main.id, "주전이", True, False, "200타석", ".900"), (sub.id, "백업이", False, True, "100타석", ".300")]
    assert (r.regular, r.base) == ("주전이", main.id)


def test_pitchers_have_no_single_regular():
    arms = tuple(replace(player("P", pitching(ip, 4., g=9, gs=9), name=f"투수{ip}"), club_id=1) for ip in (60, 40))
    s = standing(.9, 5)
    r = build_diagnosis(replace(SNAP, players=arms), Diagnosis((), (), 14, True, (Ranked("SP", s, s),))).rows[0]
    assert (r.regular, [p.regular for p in r.players]) == ("2명", [False, False])


def test_choosing_base_player_finds_candidates_even_when_not_weak():
    main, sub, snap = squad()
    r = one(snap)
    assert (r.base, r.groups) == (None, ()) and "선수를 누르면" in r.none
    r = one(snap, bases={"2B": sub.id})
    assert r.base == sub.id
    assert [c.name for c in dict(r.groups)["상대 1군"]] == ["상대이"]
    r = one(snap, bases={"2B": main.id})
    assert dict(r.groups)["상대 1군"] == () and r.none == "주전이보다 뚜렷하게 나은 선수가 없습니다"


def test_choosing_base_player_in_slump_also_looks_at_rivals():
    main, sub, snap = squad()
    assert [name for name, _ in one(snap, "일시 부진").groups] == ["우리 2군"]
    assert len(one(snap, "일시 부진", {"2B": sub.id}).groups) == 3


def test_unknown_base_player_falls_back_to_default():
    main, _, snap = squad()
    assert one(snap, "진짜 약점", {"2B": 99999}).base == main.id

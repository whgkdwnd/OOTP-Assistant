from dataclasses import replace

import pytest

from builders import batting, down, pitching, player, snapshot, up
from ootp_assistant.diagnose import Diagnosis, Ranked, Standing, Target, Weakness
from ootp_assistant.ui.view import build_comparison, build_diagnosis, search_players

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


def crowd():
    """2루 주전, 유격수가 주 포지션인 우리 선수, 우리 2군, 상대 선수들."""
    main, sub, snap = squad()
    short = replace(down("SS", 150, .700, name="김유격"), club_id=1)
    farm = replace(up("SS", 80, .950, name="김이군"), club_id=1)
    rival = replace(down("3B", 200, 1.100, name="김상대"), club_id=3)
    arm = replace(player("P", pitching(60, 3.), name="김투수"), club_id=3)
    rookie = replace(player("CF", None, name="김신인"), club_id=4)
    snap = replace(snap, players=(main, sub, short, farm), rivals=(rival, arm, rookie))
    return main, short, farm, rival, arm, rookie, snap


def with_added(snap, *players, bases=None, weak=False):
    s = standing(.9, 5)
    d = (Diagnosis((WEAK,), (), 14, True) if weak else Diagnosis((), (), 14, True, (Ranked("2B", s, s),)))
    return build_diagnosis(snap, d, bases=bases or {}, added={"2B": tuple(p.id for p in players)}).rows[0]


def test_search_finds_same_kind_of_player_by_part_of_name():
    main, short, farm, rival, arm, rookie, snap = crowd()
    found = search_players(snap, "2B", " 김 ", exclude=(short.id,))
    assert [(f.name, f.where, f.position) for f in found] == [
        ("김상대", "두산 1군", "3루"), ("김이군", "우리 2군", "유격"), ("김신인", "LG 1군", "중견")]
    assert [f.name for f in search_players(snap, "SP", "김")] == ["김투수"]
    assert search_players(snap, "2B", "  ") == ()
    assert len(search_players(snap, "2B", "김", limit=2)) == 2


def test_search_ignores_spaces_in_names():
    *_, rival, _, _, snap = crowd()
    snap = replace(snap, rivals=(replace(rival, name="로드리게스 데이비슨"),))
    assert len(search_players(snap, "2B", "로드리게스데이")) == 1


def test_added_rival_and_farm_player_are_compared_with_base():
    main, short, farm, rival, arm, rookie, snap = crowd()
    r = with_added(snap, rival, rookie)
    assert [(a.id, a.name, a.where) for a in r.added] == [
        (rival.id, "김상대", "두산 1군"), (rookie.id, "김신인", "LG 1군")]
    assert r.added[0].note.startswith("주전이보다 보정 OPS +.") and r.added[0].better is True
    assert (r.added[1].note, r.added[1].better) == ("올해 기록이 없어 비교할 수 없습니다", None)
    assert with_added(snap, farm).added[0].where == "우리 2군"


def test_added_note_warns_about_small_sample_and_injury():
    main, *_, rival, _, _, snap = crowd()
    poor = replace(rival, first=batting(15, .100), injured=True)
    a, = with_added(replace(snap, rivals=(poor,)), poor).added
    assert a.better is False and "보정 OPS -." in a.note
    assert a.note.endswith("기록 적음 · 부상")


def test_added_pitcher_note_uses_era_direction():
    ours = replace(player("P", pitching(60, 6.0, g=9, gs=9), name="우리투"), club_id=1)
    good = replace(player("P", pitching(60, 2.0, g=9, gs=9), name="좋은투"), club_id=3)
    s = standing(.9, 5)
    r = build_diagnosis(replace(SNAP, players=(ours,), rivals=(good,)),
                        Diagnosis((), (), 14, True, (Ranked("SP", s, s),)), added={"SP": (good.id,)}).rows[0]
    assert r.added[0].note.startswith("우리투보다 보정 ERA -") and r.added[0].better is True


def test_added_first_team_player_of_ours_can_be_base():
    main, short, farm, rival, *_, snap = crowd()
    r = with_added(snap, short)
    assert r.added == ()
    assert [(p.name, p.regular, p.added) for p in r.players] == [
        ("주전이", True, False), ("백업이", False, False), ("김유격", False, True)]
    r = with_added(snap, short, bases={"2B": short.id})
    assert r.base == short.id and r.none.startswith("김유격보다")


def test_added_player_is_base_when_nobody_plays_the_position():
    main, short, *_, snap = crowd()
    r = with_added(replace(snap, players=(short,)), short, weak=True)
    assert r.base == short.id and r.regular == "–"


def test_missing_added_player_is_skipped():
    *_, snap = crowd()
    assert build_diagnosis(snap, DIAGNOSIS, added={"2B": (99999,)}).rows[0].added == ()


def test_regular_is_who_starts_most_at_the_position():
    main, sub, snap = squad()
    other = replace(down("LF", 300, .800, name="오소리오"), club_id=1, starts=((4, 9), (7, 3)))
    main, sub = replace(main, starts=((4, 7),)), replace(sub, starts=((4, 2),))
    snap = replace(snap, players=(main, sub, other))
    r = one(snap)
    assert r.regular == "오소리오"
    assert [(p.name, p.regular, p.amount) for p in r.players] == [
        ("오소리오", True, "선발 9"), ("주전이", False, "선발 7"), ("백업이", False, "선발 2")]


def test_tool_comparison_view():
    from test_tools import tools
    main, sub, snap = squad()
    main, rival = replace(main, tools=tools(100, power=50)), replace(snap.rivals[0], tools=tools(100))
    snap = replace(snap, players=(main,), rivals=(rival,))
    c = build_comparison(snap, "2B", main.id, rival.id)
    assert (c.a, c.b) == ("주전이", "상대이")
    assert [(x.name, x.diff) for x in c.tools][1] == ("파워", "+50")
    none = build_comparison(replace(snap, players=(replace(main, tools=None),)), "2B", main.id, rival.id)
    assert none.tools == () and "스카우트 보고서" in none.empty


def test_pitcher_comparison_view():
    from test_tools import arm
    a, b = arm(100, True), arm(50, True, club=3)
    c = build_comparison(replace(SNAP, players=(a,), rivals=(b,)), "SP", a.id, b.id)
    assert [x.name for x in c.tools] == ["구위", "무브먼트", "제구", "스태미나", "구속"]
    assert c.pool == "KBO 1군 투수" and "수비" not in c.note


def test_comparison_note_tells_fielding_pool():
    from test_tools import fielders, tools
    main, sub, snap = squad()
    main, rival = replace(main, tools=tools()), replace(snap.rivals[0], tools=tools())
    few = replace(snap, players=(main,), rivals=(rival,))
    many = replace(few, rivals=(rival, *fielders("2B", range(10, 100, 10))))
    group = replace(few, rivals=(rival, *fielders("SS", range(10, 100, 10))))
    note = lambda s, code="2B": build_comparison(s, code, main.id, rival.id).note
    assert note(many) == "수비와 송구는 KBO 1군 2루수 중 백분위입니다."
    assert note(group) == "수비와 송구는 KBO 1군 내야수 중 백분위입니다. 2루수가 10명보다 적어 묶어서 봤습니다."
    assert note(few) == "수비와 송구는 KBO 1군 타자 중 백분위입니다. 2루수가 10명보다 적어 묶어서 봤습니다."
    assert note(many, "DH") == "수비와 송구는 각자의 주 포지션 선수들과 비교한 백분위입니다."

from dataclasses import replace

from builders import batting, down, player, pitching, snapshot, up
from ootp_assistant.diagnose import Diagnosis, Standing, Strength, Target, Weakness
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
DIAGNOSIS = Diagnosis((WEAK,), (Strength("3B", standing(1.010, 1), standing(.950, 1)),), 14, True)


def test_weakness_text():
    c, = build_diagnosis(SNAP, DIAGNOSIS).weaknesses
    assert (c.role, c.kind) == ("2루", "진짜 약점")
    assert c.summary == "최근 OPS .520 9위 · 시즌 OPS .610 8위"
    assert c.groups == (
        ("우리 2군", ("박OO  88타석 OPS .910",)),
        ("상대 1군", ("김OO (두산)  150타석 OPS .860  같은 자리에 좋은 선수 2명",)),
        ("상대 2군", ("이OO (LG)  95타석 OPS .980  1군에 더 나은 선수 있음",)))


def test_lone_rival_has_no_note():
    w = replace(WEAK, rival_first=(replace(FIRST, peers=1),))
    c, = build_diagnosis(SNAP, replace(DIAGNOSIS, weaknesses=(w,))).weaknesses
    assert dict(c.groups)["상대 1군"] == ("김OO (두산)  150타석 OPS .860",)


def test_empty_group_says_none():
    w = replace(WEAK, rival_farm=())
    c, = build_diagnosis(SNAP, replace(DIAGNOSIS, weaknesses=(w,))).weaknesses
    assert dict(c.groups)["상대 2군"] == ("기준을 넘는 선수가 없습니다",)


def test_slump_hides_rival_groups():
    w = replace(WEAK, kind="일시 부진", rival_first=(), rival_farm=())
    c, = build_diagnosis(SNAP, replace(DIAGNOSIS, weaknesses=(w,))).weaknesses
    assert [name for name, _ in c.groups] == ["우리 2군"]


def test_pitcher_season_only_text():
    line = pitching(60, 6.0)
    w = Weakness("RP", "시즌 약점", None, Standing(line, 10, 10), (), (), ())
    c, = build_diagnosis(SNAP, Diagnosis((w,), (), 0, True)).weaknesses
    assert (c.role, c.summary) == ("불펜", "시즌 ERA 6.00 10위")


def test_strength_text():
    assert build_diagnosis(SNAP, DIAGNOSIS).strengths == ("3루  최근 OPS 1.010 1위 · 시즌 OPS .950 1위",)


def test_period_text():
    v = build_diagnosis(SNAP, DIAGNOSIS)
    assert (v.title, v.period) == ("KIA 팀 진단 · 2026-04-17", "최근 14일")
    assert build_diagnosis(SNAP, replace(DIAGNOSIS, days=0)).period == "최근 수집 중 · 시즌 순위로 표시"


def test_no_weakness_text():
    assert build_diagnosis(SNAP, DIAGNOSIS).empty == ""
    assert build_diagnosis(SNAP, Diagnosis((), (), 14, True)).empty == "뚜렷한 약점이 없습니다"
    assert build_diagnosis(SNAP, Diagnosis()).empty == "순위를 매길 기록이 아직 부족합니다"


def test_rank_tells_when_only_some_clubs_are_ranked():
    w = replace(WEAK, recent=None, season=Standing(batting(100, .610), 6, 6))
    c, = build_diagnosis(SNAP, replace(DIAGNOSIS, weaknesses=(w,))).weaknesses
    assert c.summary == "시즌 OPS .610 6개 구단 중 6위"


def test_missing_regular_text():
    w = replace(WEAK, own_farm=(), rival_first=(), rival_farm=(), has_regular=False)
    c, = build_diagnosis(SNAP, replace(DIAGNOSIS, weaknesses=(w,))).weaknesses
    assert {line for _, lines in c.groups for line in lines} == {"비교할 우리 1군 선수가 없습니다"}


def test_unreadable_rivals_text():
    v = build_diagnosis(replace(SNAP, rivals_ok=False), Diagnosis())
    assert v.empty == "다른 구단의 기록을 올바르게 읽지 못해 진단하지 않습니다"

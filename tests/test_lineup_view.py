from dataclasses import replace

import pytest

from builders import player
from ootp_assistant.config import Rules
from ootp_assistant.lineup import solve
from ootp_assistant.ui.view import build_lineup
from test_lineup import line, nine, snap

RULES = Rules()


def team():
    players = nine()
    players[3] = replace(players[3], name="최강타", first=line(400, bb=70, s=60, d=20, hr=30))
    return snap(*players, player("SS", line(80, s=10), name="벤치"))


def view(picks=None):
    s = team()
    ids = {p.name: p.id for p in s.players}
    lineup = solve(s, RULES, {k: ids[v] for k, v in (picks or {}).items()})
    return build_lineup(s, lineup, RULES), lineup


def test_rows_and_summary():
    v, lineup = view()
    assert [r.slot for r in v.rows] == list(range(1, 10))
    star = next(r for r in v.rows if r.name == "최강타")
    assert (star.position, star.check, star.picked) == ("3루", False, False)
    assert star.slot in (1, 2, 3, 4)
    assert v.runs == f"{lineup.runs:.2f}"
    assert v.gain == f"wOBA 순서보다 경기당 +{lineup.runs - lineup.by_woba:.2f}점 · 144경기 +{(lineup.runs - lineup.by_woba) * 144:.0f}점"


def test_reasons_come_from_numbers():
    v, _ = view()
    star = next(r for r in v.rows if r.name == "최강타")
    assert "9명 중 출루율 1위 · 장타율 1위" in star.reasons
    first = v.rows[0].reasons
    assert any(x.startswith("경기당 ") and "타석" in x and "주자 평균" in x for x in first)


def test_similar_slots_are_mentioned():
    v, lineup = view()
    for row, slot in zip(v.rows, lineup.spots):
        said = [x for x in row.reasons if "거의 같습니다" in x]
        assert bool(said) == bool(slot.close)


def test_small_sample_is_mentioned():
    s = team()
    s = replace(s, players=tuple(replace(p, first=line(12, s=9)) if p.name == "CF" else p for p in s.players))
    v = build_lineup(s, solve(s, RULES, {}), RULES)
    assert any("기록이 적어" in x for x in next(r for r in v.rows if r.name == "CF").reasons)


def test_bench_and_pick():
    v, _ = view({"2B": "벤치"})
    row = next(r for r in v.rows if r.code == "2B")
    assert (row.name, row.check, row.picked) == ("벤치", True, True)
    assert len(v.bench) == 1


def test_platoon_and_other_position_reasons():
    s = team()
    s = replace(s, players=tuple(replace(p, bats="L", starts=((4, 6),)) if p.name == "2B" else p for p in s.players))
    s = replace(s, players=tuple(replace(p, position=7) if p.name == "2B" else p for p in s.players))
    v = build_lineup(s, solve(s, RULES, {}, "L"), RULES)
    said = next(r for r in v.rows if r.name == "2B" and r.code == "2B").reasons
    assert "주 포지션은 좌익수지만 올해 이 자리에 6번 선발로 나왔습니다" in said
    assert "좌타자라 좌완 상대 wOBA를 6% 낮춰 봤습니다" in said


def test_no_lineup_message():
    assert "9명" in build_lineup(team(), None, RULES).empty


def test_running_record_is_shown():
    s = team()
    s = replace(s, players=tuple(replace(p, first=replace(p.first, sb=5, cs=1, gdp=3)) if p.name == "CF" else p
                                 for p in s.players))
    v = build_lineup(s, solve(s, RULES, {}), RULES)
    assert "올해 도루 5 · 도루 실패 1 · 병살 3" in next(r for r in v.rows if r.name == "CF").reasons
    assert not any("도루" in x for x in next(r for r in v.rows if r.name == "LF").reasons)

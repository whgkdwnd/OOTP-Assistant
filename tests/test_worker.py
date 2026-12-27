import sqlite3
from dataclasses import replace

import pytest

from fake_game import bat
from ootp_assistant.config import Rules
from ootp_assistant.game.reader import GameError
from ootp_assistant.store import Store
from ootp_assistant.worker import Poller, Result


@pytest.fixture
def poller(game, tmp_path):
    """게임 내용을 바꾼 뒤 restart()하면 새 프로세스처럼 연결된다."""
    p = Poller(lambda: (*game.build(), 77), Store(tmp_path / "h.db"), Rules(), wait=lambda s: None)
    p.restart = lambda: setattr(p, "_link", None)
    return p


def test_poll_skips_same_date_unless_forced(poller):
    assert isinstance(poller.poll(), Result)
    assert poller.poll() is None
    assert isinstance(poller.poll(force=True), Result)
    assert poller.pid == 77


def test_recent_appears_after_days_pass(poller, game):
    game.add_player(5, 1, 4, "김", "하나", active=1, stats=[bat(2026, 1, 221, pa=30, ab=30, h=9)])
    assert poller.poll().recents == {}
    game.date = (2026, 4, 20)
    game.players[-1]["stats"] = [bat(2026, 1, 221, pa=42, ab=42, h=12)]
    poller.restart()
    recent = poller.poll().recents[5]
    assert (recent.line.pa, recent.days) == (12, 3)


def test_busy_is_retried_once(game, tmp_path):
    waits = []
    p = Poller(lambda: (*game.build(), 77), Store(tmp_path / "h.db"), Rules(), wait=waits.append)
    game.change_date = True  # 첫 읽기에서만 날짜가 바뀌고, 다음 읽기는 바뀐 날짜로 안정된다
    assert isinstance(p.poll(), Result)
    assert len(waits) == 1


def test_game_exit_then_restart_reports_again(poller, game):
    poller.poll()
    game.running = False
    error = poller.poll()
    assert isinstance(error, GameError) and error.kind == "not_running" and poller.pid == 0
    game.running = True
    assert isinstance(poller.poll(), Result)  # 날짜가 같아도 다시 보여준다


def test_unknown_save_keeps_no_history_until_named(poller, game):
    game.save_path = ""
    assert poller.poll().needs_name is True
    game.date = (2026, 4, 20)
    poller.restart()
    result = poller.poll()
    assert (result.needs_name, result.recents) == (True, {})
    poller.name_save("  내 KIA ")
    result = poller.poll(force=True)
    assert (result.needs_name, result.snap.save_key) == (False, "이름:내 KIA")


def test_name_must_be_confirmed_again_when_save_may_have_changed(poller, game):
    game.save_path = ""
    poller.name_save("A")
    poller.poll()
    poller.name_save("A")
    assert poller.poll(force=True).needs_name is False
    game.date = (2026, 4, 10)  # 날짜가 되돌아감: 다른 세이브일 수 있다
    mem, base = game.build()
    poller._link = (mem, base, 77)
    assert poller.poll().needs_name is True


def test_name_must_be_confirmed_again_after_game_restart(poller, game):
    game.save_path = ""
    poller.poll()
    poller.name_save("A")
    assert poller.poll(force=True).needs_name is False
    game.running = False; poller.poll(); game.running = True
    assert poller.poll().needs_name is True


def test_history_failure_does_not_hide_recommendations(poller, monkeypatch):
    def broken(*a):
        raise sqlite3.OperationalError("disk full")
    monkeypatch.setattr(poller._store, "record", broken)
    result = poller.poll()
    assert isinstance(result, Result) and result.recents == {}


def later_history(poller, game):
    """이름 'A'로 4월 20일까지 기록한 뒤 게임을 다시 켜고 4월 10일 세이브를 연다."""
    game.save_path = ""
    poller.poll()
    poller.name_save("A")
    game.date = (2026, 4, 20)
    poller._link = (*game.build(), 77)
    poller.poll(force=True)
    game.running = False; poller.poll(); game.running = True
    game.date = (2026, 4, 10)
    poller.poll()


def saved_days(poller):
    return [d for d, in poller._store._db.execute("SELECT DISTINCT game_date FROM history ORDER BY 1")]


def test_later_history_is_not_deleted_without_second_confirmation(poller, game):
    later_history(poller, game)
    poller.name_save("A")
    result = poller.poll(force=True)
    assert result.needs_name and "2026-04-20" in result.name_note
    assert saved_days(poller) == ["2026-04-20"]
    poller.name_save("A")  # 이전 세이브를 불러온 것이 맞다고 한 번 더 확인
    result = poller.poll(force=True)
    assert (result.needs_name, result.name_note) == (False, "")
    assert saved_days(poller) == ["2026-04-10"]


def test_choosing_another_name_keeps_later_history(poller, game):
    later_history(poller, game)
    poller.name_save("A"); poller.poll(force=True)
    poller.name_save("B")
    assert poller.poll(force=True).needs_name is False
    assert saved_days(poller) == ["2026-04-10", "2026-04-20"]


def test_name_is_forgotten_when_save_is_closed(poller, game):
    game.save_path = ""
    poller.name_save("A")
    assert poller.poll().needs_name is False
    good = poller._link
    game.has_database = False
    poller._link = (*game.build(), 77)
    assert poller.poll().kind == "no_save"
    game.has_database = True
    poller._link = (*game.build(), 77)
    assert poller.poll().needs_name is True


def test_name_is_forgotten_when_game_loads_another_save(poller, game):
    game.save_path = ""
    poller.name_save("A")
    poller.poll()
    game.reload((2026, 4, 25))
    assert poller.poll().needs_name is True


def test_same_date_save_switch_is_noticed(poller, game):
    poller.poll()
    game.reload((2026, 4, 17))
    assert isinstance(poller.poll(), Result)


def test_hotkey_target_is_known_even_without_access(tmp_path):
    def denied():
        raise GameError("no_access", "권한 없음", pid=88)
    p = Poller(denied, Store(tmp_path / "h.db"), Rules())
    assert p.poll().kind == "no_access"
    assert p.pid == 88


def fill_league(game):
    """10개 구단의 2루수. 우리 팀이 시즌 최하위다."""
    for club in range(1, 11):
        if club > 1:
            game.add_team(club + 10, f"팀{club}", 221)
        team = 1 if club == 1 else club + 10
        game.add_player(1000 + club, team, 4, "김", f"이{club}", active=club > 1,
                        stats=[bat(2026, team, 221, pa=100, ab=100, h=20 + club)])


def test_unnamed_save_still_gets_season_diagnosis(poller, game):
    fill_league(game)
    game.save_path = ""
    r = poller.poll()
    assert r.needs_name is True
    assert [(w.role, w.kind) for w in r.diagnosis.weaknesses] == [("2B", "시즌 약점")]
    assert r.diagnosis.days == 0


def test_diagnosis_uses_recent_league_records(poller, game):
    fill_league(game)
    poller.poll()
    game.date = (2026, 4, 24)
    for p in game.players[-10:]:
        kind, year, team, league, split, v = p["stats"][0]
        gain = 2 if p["id"] == 1001 else 10
        p["stats"] = [(kind, year, team, league, split, dict(pa=130, ab=130, h=v["h"] + gain))]
    poller.restart()
    d = poller.poll().diagnosis
    assert d.days == 7
    assert [(w.role, w.kind, w.recent.line.h) for w in d.weaknesses] == [("2B", "진짜 약점", 2)]


@pytest.mark.parametrize("keep, recent, expected", [(5, 3, 5), (2, 6, 7)])
def test_keep_days_never_cuts_recent_period(game, tmp_path, keep, recent, expected):
    p = Poller(lambda: (*game.build(), 77), Store(tmp_path / "h.db"), Rules(keep_days=keep, recent_days=recent),
               wait=lambda s: None)
    for day in range(1, 10):
        game.date = (2026, 4, day)
        p._link = None
        p.poll()
    assert len(saved_days(p)) == expected


def test_poller_writes_probe_or_explains(poller, game):
    assert "[타자]" in poller.probe()
    game.running = False
    assert "실행" in poller.probe()

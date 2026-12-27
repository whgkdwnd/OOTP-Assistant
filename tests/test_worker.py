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

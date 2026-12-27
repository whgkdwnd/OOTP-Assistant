from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from ootp_assistant.ui.window import OverlayWindow


def test_toggle_and_escape(qapp):
    w = OverlayWindow()
    events = []
    w.opened.connect(lambda: events.append("open"))
    w.closed.connect(lambda: events.append("close"))
    w.toggle(); assert w.isVisible()
    w.toggle(); assert not w.isVisible()
    w.toggle(); QTest.keyClick(w, Qt.Key.Key_Escape); assert not w.isVisible()
    assert events == ["open", "close", "open", "close"]


def test_stays_on_top_without_frame(qapp):
    flags = OverlayWindow().windowFlags()
    assert flags & Qt.WindowType.WindowStaysOnTopHint and flags & Qt.WindowType.FramelessWindowHint


def test_shows_message(qapp):
    w = OverlayWindow()
    w.show_message("OOTP 27이 실행 중이 아닙니다.")
    assert "실행 중이 아닙니다" in w.message.text()


def make_result(needs_name=False):
    from builders import down, snapshot, up
    from ootp_assistant.config import Rules
    from ootp_assistant.recommend import recommend
    from ootp_assistant.worker import Result
    snap = snapshot(down("1B"), up("1B"), down("CF"), up("CF"))
    return Result(snap, recommend(snap, {}, Rules()), {}, {}, needs_name)


def test_game_exit_hides_old_recommendations(qapp):
    from ootp_assistant.game.reader import GameError
    w = OverlayWindow()
    w.show_result(make_result())
    assert w.visible_swaps() == 2
    w.show_error(GameError("not_running", "OOTP 27이 실행 중이 아닙니다."))
    assert w.visible_swaps() == 0
    assert "실행 중이 아닙니다" in w.message.text()
    w.choose_group("내야")
    assert w.visible_swaps() == 0  # 필터를 눌러도 오래된 추천이 되살아나지 않는다


def test_filter_buttons(qapp):
    w = OverlayWindow()
    w.show_result(make_result())
    w.choose_group("내야")
    assert w.visible_swaps() == 1


def test_asks_for_save_name_only_when_needed(qapp):
    w = OverlayWindow()
    names = []
    w.name_given.connect(names.append)
    w.show_result(make_result())
    assert w.name_bar.isHidden()
    w.show_result(make_result(needs_name=True))
    assert not w.name_bar.isHidden()
    w.name_edit.setText("  ")
    w.name_button.click()
    w.name_edit.setText("내 KIA")
    w.name_button.click()
    assert names == ["내 KIA"]


def test_shows_save_name_and_lets_user_change_it(qapp):
    from dataclasses import replace
    w = OverlayWindow()
    names = []
    w.name_given.connect(names.append)
    r = make_result()
    w.show_result(r)
    assert w.change_button.isHidden()  # 경로로 구분된 세이브는 바꿀 필요가 없다
    w.show_result(replace(r, snap=replace(r.snap, save_key="이름:내 KIA")))
    assert "내 KIA" in w.status.text() and not w.change_button.isHidden()
    w.change_button.click()
    assert names == [""]


def test_shows_name_warning(qapp):
    from dataclasses import replace
    w = OverlayWindow()
    w.show_result(replace(make_result(needs_name=True), name_note="마지막 기록은 2026-04-20입니다."))
    assert "2026-04-20" in w.name_label.text()

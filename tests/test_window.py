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

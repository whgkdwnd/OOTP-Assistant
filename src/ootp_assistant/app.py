"""앱 시작점. (Task 2: F2 창과 읽기 확인용 임시 화면)"""
import os
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QStyle, QSystemTrayIcon, QMenu

from .game.process import open_game
from .game.reader import GameError, read_snapshot
from .ui.hotkey import FocusHotkey, WindowsDesktop, vk_code
from .ui.window import OverlayWindow


class App:
    def __init__(self, qt: QApplication):
        self.game = None
        self.window = OverlayWindow()
        self.desktop = WindowsDesktop()
        self.hotkey = FocusHotkey(self.desktop, vk_code("F2"), self.pids, self.window.toggle)
        self.window.opened.connect(self.refresh)
        self.window.closed.connect(lambda: self.game and self.desktop.focus_game(self.game[2]))

        self.tray = QSystemTrayIcon(qt.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self.tray.setToolTip("OOTP Assistant")
        self.menu = QMenu()
        self.menu.addAction("열기", lambda: self.window.isVisible() or self.window.toggle())
        self.menu.addAction("종료", qt.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.timers = []
        for interval, action in ((200, self.hotkey.tick), (3000, self.connect)):
            timer = QTimer()
            timer.timeout.connect(action)
            timer.start(interval)
            self.timers.append(timer)
        self.connect()

    def pids(self) -> set[int]:
        return {os.getpid()} | ({self.game[2]} if self.game else set())

    def connect(self) -> None:
        if self.game and not self.game[0].alive():
            self.game[0].close()
            self.game = None
        if not self.game:
            try:
                self.game = open_game()
            except GameError as e:
                self.window.show_message(e.message)

    def refresh(self) -> None:
        if not self.game:
            return
        mem, base, pid = self.game
        self.desktop.center_over_game(int(self.window.winId()), pid)
        started = time.perf_counter()
        try:
            s = read_snapshot(mem, base)
        except GameError as e:
            self.window.show_message(e.message)
            return
        first = [p for p in s.players if p.on_first_team]
        self.window.show_message(
            f"{s.team_name} · {s.date}\n1군 {len(first)}명 (활성 {sum(p.active for p in first)}명)\n"
            f"2군 {len(s.players) - len(first)}명\n세이브: {s.save_key}\n"
            f"읽는 데 {time.perf_counter() - started:.1f}초\n\nF2 또는 ESC로 닫기")


def main() -> int:
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    if sys.platform != "win32":
        print("Windows에서만 실행할 수 있습니다.")
        return 1
    app = App(qt)  # noqa: F841 창과 타이머가 살아 있어야 한다
    return qt.exec()

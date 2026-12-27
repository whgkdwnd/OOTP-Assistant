"""앱 시작점: 트레이, 단축키, 읽기 스레드, 창을 연결한다."""
import logging
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QThread, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QStyle, QSystemTrayIcon

from .config import load_settings
from .game.process import open_game
from .game.reader import GameError
from .lineup import solve
from .store import Store
from .ui import placement
from .ui.hotkey import FocusHotkey, WindowsDesktop, vk_code
from .ui.picks import Picks
from .ui.window import OverlayWindow
from .worker import Poller

NAME = "OOTP Assistant"
CONNECTED_MS, SEARCHING_MS = 10_000, 3_000
log = logging.getLogger(__name__)


class Reader(QObject):
    """Poller를 별도 스레드에서 돌린다."""
    done = Signal(object)
    probed = Signal(str)

    def __init__(self, poller: Poller):
        super().__init__()
        self.poller = poller

    @Slot(bool)
    def poll(self, force: bool) -> None:
        try:
            self.done.emit(self.poller.poll(force))
        except Exception:
            log.exception("예상하지 못한 오류")
            self.done.emit(GameError("layout", "읽는 중 오류가 났습니다. 기록 폴더의 app.log를 확인해 주세요."))

    @Slot()
    def probe(self) -> None:
        self.probed.emit(self.poller.probe())

    @Slot(str)
    def name_save(self, name: str) -> None:
        self.poller.name_save(name)
        self.poll(True)


class Solver(QObject):
    """타순을 별도 스레드에서 계산해 창과 읽기를 멈추지 않게 한다."""
    done = Signal(object, object)

    @Slot(object)
    def solve(self, request) -> None:
        try:
            lineup = solve(request.snap, request.rules, request.picks, request.against)
        except Exception:
            log.exception("타순 계산 실패")
            lineup = None
        self.done.emit(request, lineup)


class App(QObject):
    ask = Signal(bool)
    ask_probe = Signal()

    def __init__(self, qt: QApplication, folder: Path):
        super().__init__()
        self._qt, self._settings_file, self._name_file = qt, folder / "settings.toml", folder / "save_name.txt"
        settings, warning = load_settings(self._settings_file)
        warnings = [warning] if warning else []
        try:
            store = Store(folder / "history.db")
        except sqlite3.Error:
            log.exception("기록 파일 열기 실패")
            store = Store(":memory:")
            warnings.append("기록 파일을 열지 못해 최근 성적이 이번 실행 동안만 쌓입니다.")

        self.window = OverlayWindow(settings.rules, settings.hotkey, Picks(folder / "added.json"))
        if self._name_file.exists():
            self.window.suggest_name(self._name_file.read_text(encoding="utf-8", errors="ignore").strip())
        self._place_file = folder / "window.json"
        placement.restore(self._place_file, self.window)
        self.desktop = WindowsDesktop()
        self.poller = Poller(open_game, store, settings.rules)
        self.hotkey = FocusHotkey(self.desktop, vk_code(settings.hotkey),
                                  lambda: {os.getpid(), self.poller.pid} - {0}, self.window.toggle)
        self._hotkey_name, self._warned = settings.hotkey, False
        self._denied = False

        self._thread = QThread()
        self.reader = Reader(self.poller)
        self.reader.moveToThread(self._thread)
        self.ask.connect(self.reader.poll)
        self.reader.done.connect(self._show)
        self.ask_probe.connect(self.reader.probe)
        self.reader.probed.connect(self._write_probe)
        self._probe_file = folder / "읽기확인.txt"
        self.window.name_given.connect(self.reader.name_save)
        self.window.name_given.connect(self._remember_name)
        self.window.opened.connect(self._opened)
        self.window.closed.connect(lambda: placement.save(self._place_file, self.window))
        self.window.closed.connect(lambda: self.desktop.focus_game(self.poller.pid))
        self._thread.start()

        self._solver_thread = QThread()
        self.solver = Solver()
        self.solver.moveToThread(self._solver_thread)
        self.window.lineup_wanted.connect(self.solver.solve)
        self.solver.done.connect(self.window.show_lineup)
        self._solver_thread.start()

        self.tray = QSystemTrayIcon(qt.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self.tray.setToolTip(NAME)
        self._menu = QMenu()
        self._menu.addAction("열기", lambda: self.window.isVisible() or self.window.toggle())
        self._menu.addAction("설정 파일 열기", lambda: subprocess.Popen(["notepad.exe", str(self._settings_file)]))
        self._menu.addAction("읽기 확인 파일 만들기", self.ask_probe.emit)
        self._menu.addAction("종료", self._quit)
        self.tray.setContextMenu(self._menu)
        self.tray.show()
        for text in warnings:
            self.tray.showMessage(NAME, text)

        self._ticker = QTimer(self, interval=200)
        self._ticker.timeout.connect(self._tick)
        self._ticker.start()
        self._next = QTimer(self, singleShot=True)
        self._next.timeout.connect(lambda: self.ask.emit(False))
        self.ask.emit(False)

    def _tick(self) -> None:
        self.hotkey.tick()
        if self.hotkey.failed and not self._warned:
            self._warned = True
            self.tray.showMessage(NAME, f"다른 프로그램이 {self._hotkey_name}을 쓰고 있습니다. 설정 파일에서 단축키를 바꿔주세요.")

    def _opened(self) -> None:
        if not (self.window.placed and placement.on_screen(self.window)):
            self.window.placed = False
            self.desktop.center_over_game(int(self.window.winId()), self.poller.pid)
        self.ask.emit(True)

    @Slot(object)
    def _show(self, outcome) -> None:
        if isinstance(outcome, GameError):
            self.window.show_error(outcome)
            if outcome.kind == "no_access" and not self._denied:
                self._denied = True
                self.tray.showMessage(NAME, outcome.message)
        elif outcome:
            self.window.show_result(outcome)
        self._next.start(SEARCHING_MS if isinstance(outcome, GameError) else CONNECTED_MS)

    @Slot(str)
    def _write_probe(self, text: str) -> None:
        try:
            self._probe_file.write_text(text, encoding="utf-8")
            subprocess.Popen(["notepad.exe", str(self._probe_file)])
        except OSError:
            log.exception("읽기 확인 파일 저장 실패")
            self.tray.showMessage(NAME, "읽기 확인 파일을 만들지 못했습니다.")

    def _remember_name(self, name: str) -> None:
        if not name:
            return
        try:
            self._name_file.write_text(name, encoding="utf-8")
        except OSError:
            log.exception("세이브 이름 저장 실패")

    def _quit(self) -> None:
        placement.save(self._place_file, self.window)
        self._ticker.stop()
        self._next.stop()
        for thread in (self._thread, self._solver_thread):
            thread.quit()
            thread.wait(5000)
        self.tray.hide()
        self._qt.quit()


def main() -> int:
    if sys.platform != "win32":
        print("Windows에서만 실행할 수 있습니다.")
        return 1
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    folder = Path(os.environ["LOCALAPPDATA"]) / "OOTP-Assistant"
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=folder / "app.log", encoding="utf-8", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    sys.excepthook = lambda *error: log.error("처리하지 못한 오류", exc_info=error)
    lock = QLockFile(str(folder / "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, NAME, "이미 실행 중입니다. 시계 옆 트레이 아이콘을 확인해 주세요.")
        return 0
    app = App(qt, folder)  # noqa: F841 창과 타이머가 살아 있어야 한다
    return qt.exec()

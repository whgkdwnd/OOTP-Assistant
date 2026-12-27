"""창의 위치와 크기를 기억한다."""
import json
import logging
from pathlib import Path

from PySide6.QtCore import QPoint
from PySide6.QtGui import QGuiApplication

log = logging.getLogger(__name__)


def on_screen(window) -> bool:
    """끌어 옮길 수 있는 위쪽 부분이 화면 안에 있는지."""
    return QGuiApplication.screenAt(window.pos() + QPoint(window.width() // 2, 16)) is not None


def save(file: Path, window) -> None:
    place = {"width": window.width(), "height": window.height()}
    if window.placed:
        place |= {"x": window.x(), "y": window.y()}
    try:
        file.write_text(json.dumps(place), encoding="utf-8")
    except OSError:
        log.exception("창 위치 저장 실패")


def restore(file: Path, window) -> None:
    try:
        place = json.loads(file.read_text(encoding="utf-8"))
        window.resize(int(place["width"]), int(place["height"]))
        if "x" in place:
            window.move(int(place["x"]), int(place["y"]))
            window.placed = on_screen(window)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        log.warning("창 위치 파일을 읽지 못해 기본 위치를 씁니다")

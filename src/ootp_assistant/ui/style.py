"""글꼴, 색, 글자 위젯. 크기는 12·14·20px, 굵기는 보통과 SemiBold만 쓴다."""
from functools import cache
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
from PySide6.QtWidgets import QLabel

SMALL, BODY, LARGE = 12, 14, 20
LINE_HEIGHT = {SMALL: 16, BODY: 20, LARGE: 28}
TEXT, MUTED, FAINT = "#e8ecf2", "#9aa7b8", "#8592a5"
BLUE, ORANGE = "#5aa9ff", "#ffb454"  # 두 선수를 비교할 때
YELLOW, GREEN, RED, GRAY = "#ffd166", "#7ddc9a", "#ff8f8f", "#6f7d90"
BACKGROUND, PANEL, SELECTED, TRACK, ACCENT = "#14181f", "#1e2530", "#2a3a52", "#2a323f", "#3d6fb6"

SHEET = f"""
OverlayWindow {{ background: {BACKGROUND}; border: 1px solid #3a4454; }}
QWidget {{ color: {TEXT}; }}
QScrollArea, #body {{ background: transparent; border: none; }}
#panel {{ background: {PANEL}; border-radius: 8px; }}
#row, #base {{ border-radius: 6px; }}
#row[selected="true"], #base[selected="true"] {{ background: {SELECTED}; }}
#row[selected="false"]:hover {{ background: {PANEL}; }}
#base[selected="false"]:hover {{ background: {TRACK}; }}
QPushButton {{ background: {PANEL}; color: {MUTED}; border: none; border-radius: 6px; padding: 0 14px; }}
#filter {{ padding: 0 8px; }}
#action {{ background: {ACCENT}; color: {TEXT}; }}
#remove {{ background: transparent; padding: 0; }}
#remove:hover {{ color: {RED}; }}
#add, #undo, #back {{ background: {TRACK}; }}
#plain {{ background: transparent; padding: 0 4px; }}
QPushButton:hover {{ background: {SELECTED}; color: {TEXT}; }}
QPushButton:checked {{ background: {ACCENT}; color: {TEXT}; }}
QLineEdit {{ background: #0d1015; border: 1px solid #3a4454; border-radius: 6px; padding: 4px 8px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #3a4454; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


@cache
def _load() -> None:
    for file in sorted((Path(__file__).parent / "fonts").glob("*.otf")):
        QFontDatabase.addApplicationFont(str(file))


def font(size: int = BODY, strong: bool = False) -> QFont:
    _load()
    made = QFont(["Pretendard", "Malgun Gothic"])
    made.setPixelSize(size)
    made.setWeight(QFont.Weight.DemiBold if strong else QFont.Weight.Normal)
    made.setFeature(QFont.Tag("tnum"), 1)  # 숫자 폭을 같게 해 위아래 자릿수를 맞춘다
    return made


def label(text: str, size: int = BODY, *, strong: bool = False, color: str = TEXT, width: int = 0,
          right: bool = False, wrap: bool = False) -> QLabel:
    """width를 주면 넘치는 글자를 …로 줄이고 전체 글자는 마우스를 올렸을 때 보여준다."""
    made = QLabel()
    made.setTextFormat(Qt.TextFormat.PlainText)
    made.setFont(font(size, strong))
    made.setStyleSheet(f"color: {color}; background: transparent;")
    made.setAlignment((Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                      | Qt.AlignmentFlag.AlignVCenter)
    if wrap:
        made.setWordWrap(True)
    else:
        made.setFixedHeight(LINE_HEIGHT[size])
    if width:
        made.setFixedWidth(width)
        short = QFontMetrics(made.font()).elidedText(text, Qt.TextElideMode.ElideRight, width)
        if short != text:
            made.setToolTip(text)
        text = short
    made.setText(text)
    return made

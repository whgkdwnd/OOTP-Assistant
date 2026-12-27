"""왼쪽 목록의 줄과 오른쪽 상세 화면."""
from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLayout, QVBoxLayout, QWidget

from ..diagnose import REAL, SEASON, SLUMP
from .style import (BODY, FAINT, GRAY, GREEN, LARGE, MUTED, RED, SMALL, TEXT, TRACK, YELLOW, label)
from .view import OurPlayer, PlayerLine, PositionRow, SwapCard

TRADE_NOTE = "상대 선수는 성적만 본 결과입니다. 연봉과 상대 팀 의사는 반영하지 않았습니다."
ADJUST_NOTE = "보정 성적은 기록이 적으면 리그 평균에 가깝게, 2군 기록은 낮춰서 본 값입니다."
TAG_COLORS = {REAL: RED, SEASON: RED, SLUMP: YELLOW, "강점": GREEN}


def line(*items, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QHBoxLayout:
    """가로 한 줄. None은 남는 공간이다."""
    row = QHBoxLayout()
    row.setSpacing(spacing)
    row.setContentsMargins(*margins)
    for item in items:
        if item is None:
            row.addStretch()
        elif isinstance(item, QLayout):
            row.addLayout(item)
        else:
            row.addWidget(item)
    return row


class ListRow(QFrame):
    """고를 수 있는 목록 한 줄."""
    clicked = Signal()

    def __init__(self, content: QLayout, height: int):
        super().__init__(objectName="row")
        self.setLayout(content)
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.select(False)

    def select(self, on: bool) -> None:
        self.setProperty("selected", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()


class Bar(QWidget):
    """순위가 높을수록 긴 막대."""

    def __init__(self, fill: float, color: str):
        super().__init__()
        self._fill, self._color = fill, color
        self.setFixedSize(QSize(88, 8))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for width, color in ((self.width(), TRACK), (round(self.width() * self._fill), self._color)):
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(0, 0, width, self.height(), 4, 4)


def heading(text: str, note: str = "", right: str = "") -> QHBoxLayout:
    return line(label(text, strong=True), label(note, SMALL, color=FAINT), None, label(right, SMALL, color=FAINT),
                margins=(12, 0, 12, 0))


def swap_row(card: SwapCard, certain: bool) -> ListRow:
    text, position = (TEXT, YELLOW) if certain else (MUTED, MUTED)
    names = QGridLayout()
    names.setContentsMargins(0, 0, 0, 0)
    names.setHorizontalSpacing(4)
    names.setVerticalSpacing(2)
    for i, (arrow, player, color) in enumerate((("↑", card.up, GREEN), ("↓", card.down, RED))):
        up = i == 0
        names.addWidget(label(arrow, strong=True, color=color if certain else MUTED, width=16), i, 0)
        names.addWidget(label(player.name, strong=up, color=text if up else MUTED, width=136), i, 1)
        names.addWidget(label(player.season, color=text if up else MUTED, width=48, right=True), i, 2)
    left = QVBoxLayout()
    left.setSpacing(0)
    left.addStretch()
    left.addWidget(label(card.position, strong=True, color=position, width=64))
    if card.check:
        left.addWidget(label("포지션 확인", SMALL, color=YELLOW if certain else MUTED, width=64))
    left.addStretch()
    gap = label(card.gap, LARGE, strong=True, color=GREEN if certain else MUTED, right=True)
    return ListRow(line(left, names, None, gap, margins=(12, 0, 12, 0)), 52)


def player_line(p: PlayerLine) -> QHBoxLayout:
    return line(label(p.position, color=MUTED, width=36), label(p.name, width=112), label(p.note, SMALL, color=FAINT),
                None, label(p.amount, SMALL, color=FAINT), label(p.season, width=44, right=True),
                label(p.recent, width=64, right=True), margins=(12, 2, 12, 2))


def position_header(collecting: bool, days: int) -> QHBoxLayout:
    return line(label("포지션", SMALL, color=FAINT, width=44),
                label("시즌 순위" if collecting else f"최근 {days}일 순위", SMALL, color=FAINT, width=132),
                label("" if collecting else "시즌", SMALL, color=FAINT, width=44, right=True),
                label("주전", SMALL, color=FAINT), None, spacing=8, margins=(12, 0, 12, 0))


def position_row(row: PositionRow) -> ListRow:
    color = TAG_COLORS.get(row.tag, GRAY)
    rank = line(Bar(row.fill, color), label(row.rank, width=36, right=True))
    return ListRow(line(label(row.role, strong=True, width=44), rank,
                        label(row.season_rank, color=MUTED, width=44, right=True),
                        label(row.regular, color=MUTED, width=72), None,
                        label(row.tag, SMALL, strong=True, color=color), spacing=8, margins=(12, 0, 12, 0)), 36)


def swap_detail(card: SwapCard, days: int, column: QVBoxLayout) -> None:
    column.addWidget(label(f"{card.position} 교체", strong=True, color=YELLOW))
    column.addSpacing(12)
    for arrow, player, color in (("↑", card.up, GREEN), ("↓", card.down, RED)):
        column.addLayout(line(label(arrow, strong=True, color=color, width=16),
                              label(player.name, strong=True, color=color, width=140), None,
                              label(player.origin, SMALL, color=MUTED), spacing=4))
        column.addSpacing(4)
    column.addSpacing(12)
    table = QGridLayout()
    table.setContentsMargins(0, 0, 0, 0)
    table.setHorizontalSpacing(8)
    table.setVerticalSpacing(8)
    table.setColumnStretch(0, 1)
    recent = f"최근 {days}일" if days else "최근"
    for i, (name, up, down) in enumerate((
            ("", "올릴 선수", "내릴 선수"), (f"시즌 {card.stat}", card.up.season, card.down.season),
            (recent, card.up.recent, card.down.recent), (card.unit, card.up.amount, card.down.amount),
            (f"보정 {card.stat}", card.up.adjusted, card.down.adjusted))):
        table.addWidget(label(name, SMALL, color=FAINT), i, 0)
        for j, value in enumerate((up, down), 1):
            table.addWidget(label(value, SMALL if i == 0 else BODY, color=FAINT if i == 0 else TEXT, width=72,
                                  right=True), i, j)
    column.addLayout(table)
    column.addSpacing(16)
    if card.notes:
        column.addWidget(label("확인할 점", SMALL, strong=True, color=MUTED))
        for note in card.notes:
            column.addSpacing(4)
            column.addWidget(label(note, SMALL, wrap=True))
        column.addSpacing(16)
    column.addWidget(label(ADJUST_NOTE, SMALL, color=FAINT, wrap=True))


def our_player_row(p: OurPlayer, selected: bool) -> ListRow:
    tags = [label(text, SMALL, strong=True, color=color)
            for on, text, color in ((p.regular, "주전", YELLOW), (p.injured, "부상", RED)) if on]
    row = ListRow(line(label(p.name, width=(116, 84, 60)[len(tags)]), *tags, None,
                       label(p.amount, SMALL, color=FAINT), label(p.season, strong=True, width=44, right=True),
                       spacing=4, margins=(8, 0, 8, 0)), 28)
    row.select(selected)
    return row


def position_detail(row: PositionRow, choose: Callable[[int], None], column: QVBoxLayout) -> None:
    """choose: 비교 기준 선수를 눌렀을 때 부른다."""
    column.addLayout(line(label(row.role, strong=True, color=YELLOW),
                          label(row.tag, SMALL, strong=True, color=TAG_COLORS.get(row.tag, GRAY)), None))
    column.addSpacing(4)
    column.addWidget(label(row.summary, SMALL, color=MUTED, wrap=True))
    column.addSpacing(16)
    if row.players:
        column.addLayout(line(label("우리 1군", SMALL, strong=True, color=MUTED),
                              label("누르면 비교 기준이 됩니다", SMALL, color=FAINT), None))
        column.addSpacing(4)
        for p in row.players:
            ours = our_player_row(p, p.id == row.base)
            ours.setObjectName("base")
            ours.clicked.connect(lambda id=p.id: choose(id))
            column.addWidget(ours)
        column.addSpacing(16)
    if not row.groups:
        column.addWidget(label(row.none, SMALL, color=MUTED, wrap=True))
    for name, players in row.groups:
        column.addWidget(label(name, SMALL, strong=True, color=MUTED))
        column.addSpacing(4)
        if not players:
            column.addWidget(label(row.none, SMALL, color=FAINT, wrap=True))
        for p in players:
            column.addLayout(line(label(p.name, width=116), None,
                                  label(f"{p.club} · {p.amount}" if p.club else p.amount, SMALL, color=FAINT),
                                  label(p.season, strong=True, width=44, right=True), spacing=4))
            if p.note:
                column.addWidget(label(p.note, SMALL, color=FAINT))
            column.addSpacing(4)
        column.addSpacing(12)
    if len(row.groups) > 1:
        column.addWidget(label(TRADE_NOTE, SMALL, color=FAINT, wrap=True))

"""왼쪽 목록의 줄과 오른쪽 상세 화면."""
import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..diagnose import REAL, SEASON, SLUMP
from .style import (BLUE, BODY, FAINT, GRAY, GREEN, LARGE, MUTED, ORANGE, RED, SMALL, TEXT, TRACK, YELLOW, font, label)
from .view import AddedPlayer, Comparison, Found, LineupRow, LineupView, OurPlayer, PlayerLine, PositionRow, SwapCard

TRADE_NOTE = "상대 선수는 성적만 본 결과입니다. 연봉과 상대 팀 의사는 반영하지 않았습니다."
LINEUP_NOTE = "출루율, 장타율, wOBA는 기록이 적을수록 리그 평균에 가깝게 본 값입니다. 좌우 상성은 MLB 평균(The Book, FanGraphs)을 바탕으로 봅니다. 도루와 병살은 반영하고, 선수별 주루 속도는 아직 반영하지 않습니다."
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


def button(text: str, size: int = BODY, height: int = 32, name: str = "", strong: bool = False) -> QPushButton:
    made = QPushButton(text, objectName=name)
    made.setFont(font(size, strong))
    made.setFixedHeight(height)
    made.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return made


def _remove_button(id: int, remove: Callable[[int], None]) -> QPushButton:
    made = button("✕", SMALL, 16, "remove")
    made.setFixedWidth(16)
    made.setToolTip("추가한 선수에서 빼기")
    made.clicked.connect(lambda: remove(id))
    return made


class NameField(QLineEdit):
    """한글을 조합하는 중에도 지금까지 친 글자를 알려준다."""
    typed = Signal(str)

    def __init__(self):
        super().__init__(placeholderText="선수 이름", maxLength=30)
        self.setFont(font())
        self.textChanged.connect(self.typed)

    def inputMethodEvent(self, event) -> None:
        super().inputMethodEvent(event)
        self.typed.emit(self.text() + event.preeditString())


class AddBox(QWidget):
    """누르면 검색칸이 열리고, 결과를 누르면 그 선수를 추가한다."""

    def __init__(self, search: Callable[[str], tuple[Found, ...]], add: Callable[[int], None]):
        super().__init__()
        self._search, self._add, self._rows = search, add, []
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        self.button = button("+ 선수 추가", SMALL, 28, "add")
        self.button.clicked.connect(self._open)
        self.field = NameField()
        self.field.typed.connect(self._show)
        self.field.hide()
        column.addWidget(self.button)
        column.addWidget(self.field)
        self._found = QVBoxLayout()
        self._found.setSpacing(0)
        column.addLayout(self._found)

    def results(self) -> list[ListRow]:
        return self._rows

    def _open(self) -> None:
        self.button.hide()
        self.field.show()
        self.field.setFocus()

    def _show(self, text: str) -> None:
        while item := self._found.takeAt(0):
            item.widget().hide()
            item.widget().setParent(None)
            item.widget().deleteLater()
        self._rows = []
        for f in self._search(text):
            row = ListRow(line(label(f.name, width=92), label(f"{f.where} · {f.position}", SMALL, color=FAINT), None,
                               label(f.season, width=44, right=True), spacing=4, margins=(8, 0, 8, 0)), 28)
            row.setObjectName("base")
            row.select(False)
            row.clicked.connect(lambda id=f.id: self._add(id))
            self._rows.append(row)
            self._found.addWidget(row)
        if text.strip() and not self._rows:
            self._found.addWidget(label("찾는 선수가 없습니다", SMALL, color=FAINT))


def our_player_row(p: OurPlayer, selected: bool, remove: Callable[[int], None]) -> ListRow:
    tags = [label(text, SMALL, strong=True, color=color)
            for on, text, color in ((p.regular, "주전", YELLOW), (p.injured, "부상", RED)) if on]
    if p.added:
        tags.append(_remove_button(p.id, remove))
    row = ListRow(line(label(p.name, width=(116, 84, 60)[len(tags)]), *tags, None,
                       label(p.amount, SMALL, color=FAINT), label(p.season, strong=True, width=44, right=True),
                       spacing=4, margins=(8, 0, 8, 0)), 28)
    row.select(selected)
    return row


def _candidate(id: int, name: str, where: str, season: str, open_tools: Callable[[int], None]) -> ListRow:
    """누르면 기준 선수와 5툴을 비교하는 선수 줄."""
    row = ListRow(line(label(name, width=104), None, label(where, SMALL, color=FAINT),
                       label(season, strong=True, width=44, right=True), spacing=4, margins=(4, 0, 4, 0)), 24)
    row.setObjectName("base")
    row.select(False)
    row.setToolTip("누르면 5툴을 비교합니다")
    row.clicked.connect(lambda: open_tools(id))
    return row


def _added_player(p: AddedPlayer, remove: Callable[[int], None], open_tools: Callable[[int], None],
                  column: QVBoxLayout) -> None:
    column.addWidget(_candidate(p.id, p.name, f"{p.where} · {p.amount}", p.season, open_tools))
    note = label(p.note, SMALL, color={True: GREEN, False: RED, None: FAINT}[p.better], wrap=True)
    row = line(note, _remove_button(p.id, remove), spacing=4, margins=(4, 0, 4, 0))
    row.setStretch(0, 1)
    column.addLayout(row)
    column.addSpacing(8)


def position_detail(row: PositionRow, choose: Callable[[int], None], remove: Callable[[int], None],
                    open_tools: Callable[[int], None], box: AddBox, column: QVBoxLayout) -> None:
    """choose: 비교 기준 선수를, open_tools: 5툴을 볼 선수를 눌렀을 때, remove: 추가한 선수를 뺄 때 부른다."""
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
            ours = our_player_row(p, p.id == row.base, remove)
            ours.setObjectName("base")
            ours.clicked.connect(lambda id=p.id: choose(id))
            column.addWidget(ours)
        column.addSpacing(12)
    if row.added:
        column.addWidget(label("내가 추가한 선수", SMALL, strong=True, color=MUTED))
        column.addSpacing(4)
        for p in row.added:
            _added_player(p, remove, open_tools, column)
        column.addSpacing(4)
    column.addWidget(box)
    column.addSpacing(16)
    if not row.groups:
        column.addWidget(label(row.none, SMALL, color=MUTED, wrap=True))
    for name, players in row.groups:
        column.addWidget(label(name, SMALL, strong=True, color=MUTED))
        column.addSpacing(4)
        if not players:
            column.addWidget(label(row.none, SMALL, color=FAINT, wrap=True))
        for p in players:
            where = f"{p.club} · {p.amount}" if p.club else p.amount
            column.addWidget(_candidate(p.id, p.name, where, p.season, open_tools))
            if p.note:
                column.addLayout(line(label(p.note, SMALL, color=FAINT), margins=(4, 0, 4, 0)))
            column.addSpacing(4)
        column.addSpacing(12)
    if len(row.groups) > 1:
        column.addWidget(label(TRADE_NOTE, SMALL, color=FAINT, wrap=True))


class Radar(QWidget):
    """두 선수의 5툴을 겹쳐 그린다. 점선은 리그 중간(50)이다."""

    def __init__(self, view: Comparison):
        super().__init__()
        self._view = view
        self.setFixedSize(232, 192)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center, radius, count = QPointF(116, 102), 70, len(self._view.tools)

        def point(i: int, value: float) -> QPointF:
            angle = 2 * math.pi * i / count
            return QPointF(center.x() + radius * value / 100 * math.sin(angle),
                           center.y() - radius * value / 100 * math.cos(angle))

        for value in (25, 50, 75, 100):
            middle = value == 50
            painter.setPen(QPen(QColor(GRAY if middle else "#3a4454"), 1,
                                Qt.PenStyle.DashLine if middle else Qt.PenStyle.SolidLine))
            painter.drawPolygon(QPolygonF([point(i, value) for i in range(count)]))
        painter.setFont(font(SMALL))
        for i, tool in enumerate(self._view.tools):
            painter.setPen(QColor("#3a4454"))
            painter.drawLine(center, point(i, 100))
            painter.setPen(QColor(MUTED))
            x, y = point(i, 134).x(), point(i, 124).y()  # 긴 이름이 옆 모서리와 겹치지 않게 가로로 더 띄운다
            painter.drawText(QRectF(x - 30, y - 8, 60, 16), Qt.AlignmentFlag.AlignCenter, tool.name)
        for color, values in ((BLUE, [t.a for t in self._view.tools]), (ORANGE, [t.b for t in self._view.tools])):
            fill = QColor(color)
            fill.setAlpha(45)
            painter.setPen(QPen(QColor(color), 2))
            painter.setBrush(fill)
            painter.drawPolygon(QPolygonF([point(i, v) for i, v in enumerate(values)]))
            painter.setBrush(QColor(color))
            for i, v in enumerate(values):
                painter.drawEllipse(point(i, v), 2, 2)
            painter.setBrush(Qt.BrushStyle.NoBrush)


def comparison_detail(view: Comparison, back: Callable[[], None], column: QVBoxLayout) -> None:
    close = button("← 돌아가기", SMALL, 24, "back")
    close.clicked.connect(lambda: back())
    column.addLayout(line(close, None))
    column.addSpacing(12)
    column.addLayout(line(label("5툴 비교", strong=True), label(f"{view.pool} 중 백분위" if view.pool else "", SMALL, color=FAINT), None))
    column.addSpacing(8)
    for name, color, note in ((view.a, BLUE, "기준"), (view.b, ORANGE, "비교")):
        column.addLayout(line(label("●", SMALL, color=color), label(name, SMALL, strong=True, color=color),
                              label(note, SMALL, color=FAINT), None))
    column.addSpacing(8)
    if view.empty:
        column.addWidget(label(view.empty, SMALL, color=MUTED, wrap=True))
        return
    column.addWidget(Radar(view), 0, Qt.AlignmentFlag.AlignHCenter)
    column.addSpacing(8)
    for tool in view.tools:
        a_wins, b_wins = tool.a > tool.b, tool.b > tool.a
        column.addLayout(line(label(tool.name, SMALL, color=MUTED), None,
                              label(str(tool.a), strong=a_wins, color=BLUE if a_wins else MUTED, width=44, right=True),
                              label(str(tool.b), strong=b_wins, color=ORANGE if b_wins else MUTED, width=44, right=True),
                              label(tool.diff, SMALL, color=FAINT, width=36, right=True)))
        column.addSpacing(4)
    column.addSpacing(8)
    column.addWidget(label("점선은 리그 중간(50)입니다. 성적이 아니라 우리 스카우트의 평가라서 실제 능력과 다를 수 있습니다. "
                           + view.note, SMALL, color=FAINT, wrap=True))


def lineup_header() -> QHBoxLayout:
    return line(label("타순", SMALL, color=FAINT, width=176), None,
                *(label(text, SMALL, color=FAINT, width=52, right=True) for text in ("출루율", "장타율", "wOBA")),
                margins=(12, 0, 12, 0))


def lineup_row(row: LineupRow) -> ListRow:
    name = QVBoxLayout()
    name.setSpacing(0)
    name.addStretch()
    name.addWidget(label(row.name, strong=True, width=116))
    if row.check:
        name.addWidget(label("포지션 확인", SMALL, color=YELLOW))
    name.addStretch()
    return ListRow(line(label(str(row.slot), LARGE, strong=True, color=YELLOW, width=20),
                        label(row.position, color=MUTED, width=32), name, None, label(row.obp, width=52, right=True),
                        label(row.slg, width=52, right=True), label(row.woba, strong=True, width=52, right=True),
                        margins=(12, 0, 12, 0)), 44)


def lineup_detail(view: LineupView, row: LineupRow, swap: Callable[[int | None], None], column: QVBoxLayout) -> None:
    """swap: 이 자리에 넣을 선수를 눌렀을 때 부른다. None이면 자동 선택으로 되돌린다."""
    column.addLayout(line(label("경기당 기대득점", strong=True), None, label(view.runs, LARGE, strong=True, color=GREEN)))
    column.addWidget(label(view.gain, SMALL, color=MUTED, wrap=True))
    column.addSpacing(16)
    column.addWidget(label(f"{row.slot}번 {row.name} · {row.position}", strong=True, color=YELLOW, wrap=True))
    for reason in row.reasons:
        column.addSpacing(4)
        column.addWidget(label(reason, SMALL, wrap=True))
    column.addSpacing(16)
    column.addLayout(line(label("이 자리 선수 바꾸기", SMALL, strong=True, color=MUTED), None,
                          label("wOBA", SMALL, color=FAINT), margins=(0, 0, 8, 0)))
    column.addSpacing(4)
    if row.picked:
        undo = button("자동 선택으로 되돌리기", SMALL, 28, "undo")
        undo.clicked.connect(lambda: swap(None))
        column.addWidget(undo)
        column.addSpacing(4)
    if not view.bench:
        column.addWidget(label("남은 야수가 없습니다", SMALL, color=FAINT))
    for p in view.bench:
        choice = ListRow(line(label(p.name, width=116), label(p.position, SMALL, color=FAINT), None,
                              label(p.woba, width=44, right=True), spacing=4, margins=(8, 0, 8, 0)), 28)
        choice.setObjectName("base")
        choice.select(False)
        choice.clicked.connect(lambda id=p.id: swap(id))
        column.addWidget(choice)
    column.addSpacing(16)
    column.addWidget(label(LINEUP_NOTE, SMALL, color=FAINT, wrap=True))

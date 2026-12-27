"""게임 위에 뜨는 엔트리 점검과 팀 진단 창."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ..config import Rules
from ..diagnose import REAL
from ..game.reader import GameError
from ..worker import NAMED, Result
from .view import GROUPS, SwapCard, WeaknessCard, build_diagnosis, build_view

ASK_NAME = "최근 성적을 쌓으려면 이 세이브의 이름을 정해주세요. 같은 세이브에는 항상 같은 이름을 쓰세요."
ENTRY, DIAGNOSIS = "엔트리 점검", "팀 진단"
TRADE_NOTE = "살펴볼 선수 · 성적만 본 결과입니다. 연봉과 상대 팀 의사는 반영하지 않았습니다."
COLUMNS = (64, 16, 140, 72, 80, 96)  # 포지션, 화살표, 선수, 타석·이닝, 시즌, 최근. 남는 폭은 성적 차이
STYLE = """
OverlayWindow { background: #14181f; border: 1px solid #3a4454; }
QWidget { color: #e8ecf2; font-family: "Malgun Gothic", "Apple SD Gothic Neo"; font-size: 14px; }
QScrollArea, #body { background: transparent; border: none; }
#title { font-size: 17px; font-weight: bold; }
#section { color: #9aa7b8; font-weight: bold; padding-top: 8px; }
#card { background: #1e2530; border-radius: 6px; }
#position { color: #ffd166; font-weight: bold; }
#down { color: #ff8f8f; }
#up { color: #7ddc9a; }
#name { font-size: 15px; font-weight: bold; }
#gap { color: #7ddc9a; font-size: 22px; font-weight: bold; }
#dim { background: #181d25; border-radius: 6px; }
#dim QLabel { color: #9aa7b8; }
#dim #gap { font-size: 17px; }
#now { font-size: 15px; font-weight: bold; padding-top: 6px; }
#small { color: #9aa7b8; font-size: 12px; }
QPushButton { background: #262f3c; border: none; border-radius: 4px; padding: 6px 14px; }
#tab { font-weight: bold; padding: 8px 18px; }
#group { color: #9aa7b8; }
QPushButton:checked, QPushButton:hover { background: #3d6fb6; }
QLineEdit { background: #0d1015; border: 1px solid #3a4454; border-radius: 4px; padding: 5px; }
"""


def _label(text: str, name: str = "") -> QLabel:
    label = QLabel(text, wordWrap=True, objectName=name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _row_grid(frame: QFrame) -> QGridLayout:
    """제목 줄과 모든 카드가 같은 열 너비를 쓰게 한다."""
    grid = QGridLayout(frame)
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(4)
    grid.setColumnStretch(len(COLUMNS), 1)
    return grid


def _cell(grid: QGridLayout, row: int, column: int, text: str, name: str = "", rows: int = 1) -> None:
    label = _label(text, name)
    right = column in (3, 4, len(COLUMNS))
    label.setAlignment((Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                       | Qt.AlignmentFlag.AlignVCenter)
    if column < len(COLUMNS):
        label.setFixedWidth(COLUMNS[column])
    grid.addWidget(label, row, column, rows, 1)


def _header(period: str) -> QFrame:
    frame = QFrame()
    grid = _row_grid(frame)
    grid.setContentsMargins(12, 0, 12, 0)
    for column, text in enumerate(("", "", "선수", "타석·이닝", "시즌", period, "보정 성적 차이")):
        _cell(grid, 0, column, text, "small")
    return frame


def _card(card: SwapCard, certain: bool) -> QFrame:
    frame = QFrame(objectName="card" if certain else "dim")
    grid = _row_grid(frame)
    grid.setContentsMargins(12, 8, 12, 8)
    _cell(grid, 0, 0, card.position, "position", rows=2)
    for i, (player, arrow, name) in enumerate(((card.down, "↓", "down"), (card.up, "↑", "up"))):
        for column, (text, style) in enumerate(((arrow, name), (player.name, "name"), (player.amount, ""),
                                                (player.season, ""), (player.recent, "")), 1):
            _cell(grid, i, column, text, style)
    _cell(grid, 0, len(COLUMNS), card.gap, "gap", rows=2)
    if card.note:
        grid.addWidget(_label(card.note, "small"), 2, 2, 1, len(COLUMNS) - 1)
    return frame


def _weakness(card: WeaknessCard) -> QFrame:
    frame = QFrame(objectName="card")
    row = QHBoxLayout(frame)
    left = QVBoxLayout()
    for text, name in ((card.role, "position"), (card.kind, "down" if card.kind == REAL else "small")):
        label = _label(text, name)
        label.setFixedWidth(76)
        left.addWidget(label)
    left.addStretch()
    row.addLayout(left)
    lines = QGridLayout()
    lines.setColumnStretch(1, 1)
    lines.setVerticalSpacing(3)
    lines.addWidget(_label(card.summary), 0, 0, 1, 2)
    for name, players in card.groups:
        if name == "상대 1군":
            lines.addWidget(_label(TRADE_NOTE, "small"), lines.rowCount(), 0, 1, 2)
        at = lines.rowCount()
        group = _label(name, "group")
        group.setFixedWidth(64)
        lines.addWidget(group, at, 0)
        for i, text in enumerate(players):
            lines.addWidget(_label(text), at + i, 1)
    row.addLayout(lines, 1)
    return frame


class OverlayWindow(QWidget):
    opened = Signal()
    closed = Signal()
    name_given = Signal(str)

    def __init__(self, rules: Rules = Rules(), hotkey: str = "F2"):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self._rules, self._result, self._group, self._tab = rules, None, "전체", ENTRY
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.resize(760, 620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)

        tabs = QHBoxLayout()
        self._tabs = QButtonGroup(self)
        for tab in (ENTRY, DIAGNOSIS):
            button = QPushButton(tab, checkable=True, checked=tab == self._tab, objectName="tab")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _=False, t=tab: self.choose_tab(t))
            self._tabs.addButton(button)
            tabs.addWidget(button)
        tabs.addStretch()
        layout.addLayout(tabs)

        self.title = _label(ENTRY, "title")
        layout.addWidget(self.title)

        self.filter_bar = QWidget()
        filters = QHBoxLayout(self.filter_bar)
        filters.setContentsMargins(0, 0, 0, 0)
        self._buttons = QButtonGroup(self)
        for group in GROUPS:
            button = QPushButton(group, checkable=True, checked=group == self._group)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _=False, g=group: self.choose_group(g))
            self._buttons.addButton(button)
            filters.addWidget(button)
        filters.addStretch()
        layout.addWidget(self.filter_bar)

        self.name_bar = QFrame(objectName="card")
        bar = QVBoxLayout(self.name_bar)
        self.name_label = _label(ASK_NAME, "small")
        bar.addWidget(self.name_label)
        row = QHBoxLayout()
        self.name_edit = QLineEdit(placeholderText="예: 내 KIA", maxLength=60)
        self.name_button = QPushButton("확인")
        self.name_button.clicked.connect(self._give_name)
        self.name_edit.returnPressed.connect(self._give_name)
        row.addWidget(self.name_edit, 1)
        row.addWidget(self.name_button)
        bar.addLayout(row)
        self.name_bar.hide()
        layout.addWidget(self.name_bar)

        self.message = _label("게임을 찾는 중입니다.")
        layout.addWidget(self.message)
        self._scroll = QScrollArea(widgetResizable=True)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self._scroll, 1)

        footer = QHBoxLayout()
        footer.addWidget(_label(f"{hotkey} / ESC 닫기", "small"), 1)
        self.status = _label("연결 안 됨", "small")
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight)
        footer.addWidget(self.status, 1)
        self.change_button = QPushButton("세이브 변경")
        self.change_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.change_button.clicked.connect(lambda: self.name_given.emit(""))
        self.change_button.hide()
        footer.addWidget(self.change_button)
        layout.addLayout(footer)
        self._render()

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            self.closed.emit()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.opened.emit()

    def show_message(self, text: str) -> None:
        self.message.setText(text)

    def show_result(self, result: Result) -> None:
        self._result = result
        named = result.snap.save_key.startswith(NAMED)
        self.status.setText("연결됨" + (f" · 세이브: {result.snap.save_key.removeprefix(NAMED)}" if named else ""))
        self.change_button.setVisible(named)
        self.name_label.setText(result.name_note or ASK_NAME)
        self.name_bar.setVisible(result.needs_name)
        self._render()

    def show_error(self, error: GameError) -> None:
        self._result = None
        self.status.setText("연결 안 됨" if error.kind in ("not_running", "no_access") else "읽지 못함")
        self.name_bar.hide()
        self.change_button.hide()
        self.show_message(error.message)
        self._render()

    def choose_tab(self, tab: str) -> None:
        self._tab = tab
        for button in self._tabs.buttons():
            button.setChecked(button.text() == tab)
        self._render()

    def choose_group(self, group: str) -> None:
        self._group = group
        self._render()

    def visible_swaps(self) -> int:
        return self._swap_count

    def suggest_name(self, name: str) -> None:
        self.name_edit.setText(name)

    def _give_name(self) -> None:
        name = self.name_edit.text().strip()
        if name:
            self.name_given.emit(name)

    def _render(self) -> None:
        body = QWidget(objectName="body")
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 0, 6, 0)
        self._swap_count = 0
        self.message.setVisible(self._result is None)
        self.filter_bar.setVisible(self._tab == ENTRY)
        self.title.setText(self._tab)
        if self._result:
            (self._add_entry if self._tab == ENTRY else self._add_diagnosis)(rows, self._result)
        rows.addStretch()
        self._scroll.setWidget(body)

    def _add_entry(self, rows: QVBoxLayout, r: Result) -> None:
        view = build_view(r.snap, r.report, r.recents, r.demoted, self._rules, self._group)
        self._swap_count = len(view.now) + len(view.later)
        self.title.setText(view.title)
        if view.collecting and not r.needs_name:
            rows.addWidget(_label("최근 성적은 수집 중입니다. 며칠 진행하면 채워집니다.", "small"))
        rows.addWidget(_label("지금 교체", "now"))
        if view.empty:
            rows.addWidget(_label(view.empty))
        if view.now:
            rows.addWidget(_header(view.period))
        for card in view.now:
            rows.addWidget(_card(card, certain=True))
        if view.later:
            rows.addWidget(_label("더 지켜보기 (아직 기록이 적음)", "section"))
            if not view.now:
                rows.addWidget(_header(view.period))
        for card in view.later:
            rows.addWidget(_card(card, certain=False))
        for heading, lines in (("주의 (시즌은 양호, 최근 부진)", view.cautions),
                               ("2군 관찰 (성적은 좋지만 표본 부족)", view.watch)):
            if lines:
                rows.addWidget(_label(heading, "section"))
                for line in lines:
                    rows.addWidget(_label(line))

    def _add_diagnosis(self, rows: QVBoxLayout, r: Result) -> None:
        view = build_diagnosis(r.snap, r.diagnosis)
        self.title.setText(view.title)
        rows.addWidget(_label(f"약점 ({view.period})", "section"))
        for card in view.weaknesses:
            rows.addWidget(_weakness(card))
        if view.empty:
            rows.addWidget(_label(view.empty))
        if view.strengths:
            rows.addWidget(_label("강점", "section"))
            for line in view.strengths:
                rows.addWidget(_label(line))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.isVisible():
            self.toggle()
        else:
            super().keyPressEvent(event)

"""게임 위에 뜨는 창. 왼쪽 목록에서 고르면 오른쪽에 근거를 보여준다."""
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QSizeGrip,
                               QVBoxLayout, QWidget)

from ..config import Rules
from ..game.reader import GameError
from ..lineup import Lineup
from ..models import Snapshot
from ..worker import NAMED, Result
from .panels import (AddBox, ListRow, button, comparison_detail, heading, line, lineup_detail, lineup_header, lineup_row, player_line, position_detail, position_header, position_row, swap_detail,
                     swap_row)
from .picks import LINEUP, Picks
from .style import FAINT, MUTED, SHEET, SMALL, font, label
from .view import GROUPS, LineupRow, LineupView, PositionRow, build_comparison, build_diagnosis, build_lineup, build_view, search_players

ASK_NAME = "최근 성적을 쌓으려면 이 세이브의 이름을 정해주세요. 같은 세이브에는 항상 같은 이름을 쓰세요."
ENTRY, DIAGNOSIS, ORDER = "엔트리 점검", "팀 진단", "타순"
AGAINST = {"전체": "", "우완": "R", "좌완": "L"}
HEADER_HEIGHT = 56  # 끌어서 창을 옮길 수 있는 위쪽 영역


@dataclass(frozen=True)
class LineupRequest:
    """타순 계산 요청. 계산이 오래 걸릴 수 있어 창 밖에서 처리한다."""
    snap: Snapshot
    rules: Rules
    picks: dict[str, int]
    against: str  # 상대 선발의 손


def _scroll(name: str = "") -> QScrollArea:
    area = QScrollArea(widgetResizable=True, objectName=name)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area


def _column(area: QScrollArea) -> QVBoxLayout:
    """스크롤 영역의 내용을 비우고 새 세로 배치를 돌려준다."""
    body = QWidget(objectName="body")
    column = QVBoxLayout(body)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    old = area.takeWidget()
    if old:
        old.hide()
        old.deleteLater()  # 안쪽 줄을 누른 처리 중일 수 있어 바로 지우지 않는다
    area.setWidget(body)
    return column


class Edge(QWidget):
    """창 가장자리. 끌면 그쪽으로 크기를 바꾼다. x와 y는 -1(왼쪽, 위), 0, 1(오른쪽, 아래)."""

    def __init__(self, window: QWidget, x: int, y: int):
        super().__init__(window)
        self._x, self._y, self._start = x, y, None
        self.setCursor(Qt.CursorShape.SizeVerCursor if not x else Qt.CursorShape.SizeHorCursor if not y
                       else Qt.CursorShape.SizeFDiagCursor if x == y else Qt.CursorShape.SizeBDiagCursor)

    def place(self) -> None:
        w, h, side, corner = self.window().width(), self.window().height(), 6, 16

        def span(at: int, full: int, other: int) -> tuple[int, int]:
            size = corner if at and other else side
            return (corner, full - 2 * corner) if not at else (0 if at < 0 else full - size, size)

        (left, width), (top, height) = span(self._x, w, self._y), span(self._y, h, self._x)
        self.setGeometry(left, top, width, height)
        self.raise_()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.globalPosition().toPoint(), self.window().geometry()

    def mouseMoveEvent(self, event) -> None:
        if not self._start:
            return
        window, (at, old) = self.window(), self._start
        by = event.globalPosition().toPoint() - at
        width = max(window.minimumWidth(), old.width() + self._x * by.x())
        height = max(window.minimumHeight(), old.height() + self._y * by.y())
        left = old.right() + 1 - width if self._x < 0 else old.x()
        top = old.bottom() + 1 - height if self._y < 0 else old.y()
        window.setGeometry(QRect(left, top, width, height))
        if (left, top) != (old.x(), old.y()):
            window.placed = True

    def mouseReleaseEvent(self, event) -> None:
        self._start = None


class OverlayWindow(QWidget):
    opened = Signal()
    closed = Signal()
    name_given = Signal(str)
    lineup_wanted = Signal(object)

    def __init__(self, rules: Rules = Rules(), hotkey: str = "F2", picks: Picks | None = None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self._rules, self._result, self._group, self._tab = rules, None, "전체", ENTRY
        self._items: list[tuple[object, ListRow, Callable[[QVBoxLayout], None]]] = []  # (구분값, 줄, 상세 그리기)
        self._picked: dict[str, object] = {}  # 탭마다 고른 항목
        self._bases: dict[str, int] = {}  # 팀 진단에서 고른 {포지션: 비교 기준 선수 ID}
        self._picks = picks or Picks()  # 팀 진단에 직접 추가한 선수
        self._comparing: tuple[str, int] | None = None  # 5툴을 비교 중인 (포지션, 선수)
        self._against = "전체"
        self._request: LineupRequest | None = None  # 지금 보여줄 타순의 조건
        self._lineup: Lineup | None = None
        self._lineup_ready = False
        self._swap_count = 0
        self._grab = None
        self._edges: list[Edge] = []
        self.placed = False  # 사용자가 창을 옮겼다
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(SHEET)
        self.setMinimumSize(760, 440)
        self.resize(820, 660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 12)
        layout.setSpacing(0)

        self._tabs = QButtonGroup(self)
        for tab in (ENTRY, DIAGNOSIS, ORDER):
            choice = button(tab, 14, 32, strong=True)
            choice.setCheckable(True)
            choice.setChecked(tab == self._tab)
            choice.clicked.connect(lambda _=False, t=tab: self.choose_tab(t))
            self._tabs.addButton(choice)
        self.team, self.date = label("", strong=True), label("", color=MUTED)
        self.close_button = button("✕", 14, 32, "plain")
        self.close_button.clicked.connect(self.toggle)
        layout.addLayout(line(*self._tabs.buttons(), None, self.team, self.date, self.close_button))
        layout.addSpacing(16)

        self.name_bar = QWidget()
        panel = QFrame(objectName="panel")
        around = QVBoxLayout(self.name_bar)
        around.setContentsMargins(0, 0, 0, 16)
        around.addWidget(panel)
        bar = QVBoxLayout(panel)
        bar.setContentsMargins(16, 12, 16, 12)
        bar.setSpacing(8)
        self.name_label = label(ASK_NAME, SMALL, color=MUTED, wrap=True)
        self.name_edit = QLineEdit(placeholderText="예: 내 KIA", maxLength=60)
        self.name_edit.setFont(font())
        self.name_button = button("확인", 14, 32, "action")
        self.name_button.clicked.connect(self._give_name)
        self.name_edit.returnPressed.connect(self._give_name)
        bar.addWidget(self.name_label)
        row = line(self.name_edit, self.name_button)
        row.setStretch(0, 1)
        bar.addLayout(row)
        self.name_bar.hide()
        layout.addWidget(self.name_bar)

        self.message = label("게임을 찾는 중입니다.", wrap=True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.message, 1)

        self.content = QWidget()
        columns = QHBoxLayout(self.content)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(0)
        self.filter_bar = QWidget()
        filters = QButtonGroup(self)
        for group in GROUPS:
            choice = button(group, SMALL, 24, "filter")
            choice.setCheckable(True)
            choice.setChecked(group == self._group)
            choice.clicked.connect(lambda _=False, g=group: self.choose_group(g))
            filters.addButton(choice)
        self.filter_bar.setLayout(line(*filters.buttons(), None, spacing=4, margins=(0, 0, 0, 16)))
        left.addWidget(self.filter_bar)
        self.hand_bar = QWidget()
        self._hands = QButtonGroup(self)
        for text in AGAINST:
            choice = button(text, SMALL, 24, "filter")
            choice.setCheckable(True)
            choice.setChecked(text == self._against)
            choice.clicked.connect(lambda _=False, t=text: self.choose_against(t))
            self._hands.addButton(choice)
        self.hand_bar.setLayout(line(label("상대 선발", SMALL, color=FAINT), *self._hands.buttons(), None, spacing=4,
                                     margins=(12, 0, 0, 12)))
        left.addWidget(self.hand_bar)
        self.list_area = _scroll()
        left.addWidget(self.list_area, 1)
        columns.addLayout(left, 3)
        panel = QFrame(objectName="panel")
        inside = QVBoxLayout(panel)
        inside.setContentsMargins(16, 16, 8, 16)
        self.detail_area = _scroll()
        inside.addWidget(self.detail_area)
        columns.addWidget(panel, 2)
        layout.addWidget(self.content, 1)
        layout.addSpacing(12)

        self.info, self.status = label("", SMALL, color=FAINT), label("연결 안 됨", SMALL, color=FAINT)
        self.change_button = button("세이브 변경", SMALL, 16, "plain")
        self.change_button.clicked.connect(lambda: self.name_given.emit(""))
        self.change_button.hide()
        layout.addLayout(line(self.info, None, self.status, self.change_button,
                              label(f"{hotkey} 닫기", SMALL, color=FAINT), QSizeGrip(self)))
        self._edges = [Edge(self, x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y]
        self._render()

    # --- 열고 닫기, 옮기기 ---
    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            self.closed.emit()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.opened.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.isVisible():
            self.toggle()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        for edge in self._edges:
            edge.place()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < HEADER_HEIGHT:
            self._grab = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._grab is not None:
            self.move(event.globalPosition().toPoint() - self._grab)
            self.placed = True

    def mouseReleaseEvent(self, event) -> None:
        self._grab = None

    # --- 내용 바꾸기 ---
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
        self._result = self._request = self._lineup = None
        self.status.setText("연결 안 됨" if error.kind in ("not_running", "no_access") else "읽지 못함")
        self.name_bar.hide()
        self.change_button.hide()
        self.show_message(error.message)
        self._render()

    def show_lineup(self, request: LineupRequest, lineup: Lineup | None) -> None:
        """그사이 선수나 게임이 바뀌었으면 늦게 온 답을 버린다."""
        if request is self._request:
            self._lineup, self._lineup_ready = lineup, True
            self._render()

    def choose_tab(self, tab: str) -> None:
        self._tab = tab
        for choice in self._tabs.buttons():
            choice.setChecked(choice.text() == tab)
        self._render()

    def choose_group(self, group: str) -> None:
        self._group = group
        self._render()

    def choose_against(self, text: str) -> None:
        self._against = text
        for choice in self._hands.buttons():
            choice.setChecked(choice.text() == text)
        self._render()

    def visible_swaps(self) -> int:
        return self._swap_count

    def rows(self) -> list[ListRow]:
        return [row for _, row, _ in self._items]

    def base_rows(self) -> list[ListRow]:
        return self.detail_area.widget().findChildren(ListRow)

    def add_box(self) -> AddBox:
        return self.detail_area.widget().findChild(AddBox)

    def remove_buttons(self) -> list[QPushButton]:
        return self.detail_area.widget().findChildren(QPushButton, "remove")

    def back_button(self) -> QPushButton:
        return self.detail_area.widget().findChild(QPushButton, "back")

    def undo_button(self) -> QPushButton:
        return self.detail_area.widget().findChild(QPushButton, "undo")

    def suggest_name(self, name: str) -> None:
        self.name_edit.setText(name)

    def _give_name(self) -> None:
        name = self.name_edit.text().strip()
        if name:
            self.name_given.emit(name)

    # --- 그리기 ---
    def _render(self) -> None:
        r, before = self._result, self._request
        self.message.setVisible(r is None)
        self.content.setVisible(r is not None)
        self.filter_bar.setVisible(self._tab == ENTRY)
        self.hand_bar.setVisible(self._tab == ORDER)
        self.team.setText(r.snap.team_name if r else "")
        self.date.setText(f"{r.snap.date.month}월 {r.snap.date.day}일" if r else "")
        self.info.setText("")
        self._items, self._swap_count = [], 0
        column = _column(self.list_area)
        if r:
            {ENTRY: self._add_entry, DIAGNOSIS: self._add_diagnosis, ORDER: self._add_lineup}[self._tab](column, r)
        column.addStretch()
        keys = [key for key, _, _ in self._items]
        picked = self._picked.get(self._tab)
        self._show_detail(picked if picked in keys else keys[0] if keys else None)
        if self._request is not before:  # 답이 바로 오면 다시 그리므로 다 그린 뒤에 묻는다
            self.lineup_wanted.emit(self._request)

    def _add(self, column: QVBoxLayout, key: object, row: ListRow, detail: Callable[[QVBoxLayout], None]) -> None:
        self._items.append((key, row, detail))
        row.clicked.connect(lambda: self._pick(key))
        column.addWidget(row)

    def _pick(self, key: object) -> None:
        self._comparing = None
        self._picked[self._tab] = key
        self._show_detail(key)

    def _choose_base(self, role: str, player: int) -> None:
        """비교 기준 선수를 바꾼다. 같은 선수를 다시 누르면 원래대로 돌아간다."""
        if self._bases.get(role) == player:
            del self._bases[role]
        else:
            self._bases[role] = player
        self._render()

    def _show_detail(self, picked: object) -> None:
        column = _column(self.detail_area)
        column.setContentsMargins(0, 0, 8, 0)
        for key, row, detail in self._items:
            row.select(key == picked)
            if key == picked:
                detail(column)
        if self._result and not self._items and self._tab != ORDER:
            column.addWidget(label("비교할 항목이 없습니다.", SMALL, color=FAINT, wrap=True))
        column.addStretch()

    def _add_entry(self, column: QVBoxLayout, r: Result) -> None:
        view = build_view(r.snap, r.report, r.recents, r.demoted, self._rules, self._group)
        self._swap_count = len(view.now) + len(view.later)
        if view.days:
            self.info.setText(f"최근 {view.days}일 기준")
        elif not r.needs_name:
            self.info.setText("최근 성적 수집 중 · 며칠 진행하면 채워집니다")
        column.addLayout(heading("지금 교체", f"{len(view.now)}건" if view.now else "", "보정 차이" if view.now else ""))
        column.addSpacing(4)
        if view.empty:
            row = line(label(view.empty, SMALL, color=MUTED, wrap=True), margins=(12, 0, 12, 0))
            row.setStretch(0, 1)
            column.addLayout(row)
        for cards, certain in ((view.now, True), (view.later, False)):
            if cards and not certain:
                column.addSpacing(16)
                column.addLayout(heading("더 지켜보기", "아직 기록이 적음", "보정 차이"))
                column.addSpacing(4)
            for card in cards:
                self._add(column, card.key, swap_row(card, certain),
                          lambda to, c=card: swap_detail(c, view.days, to))
        columns = f"시즌 · 최근 {view.days}일" if view.days else "시즌 · 최근"
        for title, note, players in (("주의", "시즌은 양호, 최근 부진", view.cautions),
                                     ("2군 관찰", "성적은 좋지만 기록 부족", view.watch)):
            if players:
                column.addSpacing(16)
                column.addLayout(heading(title, note, columns))
                column.addSpacing(4)
                for p in players:
                    column.addLayout(player_line(p))

    def _add_diagnosis(self, column: QVBoxLayout, r: Result) -> None:
        view = build_diagnosis(r.snap, r.diagnosis, self._rules, self._bases,
                               self._picks.of(r.snap.save_key))
        self.info.setText(f"최근 {view.days}일 기준" if view.days else "최근 기록 수집 중 · 시즌 순위로 표시")
        if view.empty:
            column.addWidget(label(view.empty, SMALL, color=MUTED, wrap=True))
            return
        column.addLayout(position_header(not view.days, view.days))
        column.addSpacing(4)
        for row in view.rows:
            self._add(column, row.role, position_row(row), lambda to, x=row: self._draw_position(x, r, to))

    def _draw_position(self, row: PositionRow, r: Result, column: QVBoxLayout) -> None:
        def change(action: Callable[[str, str, int], None], player: int) -> None:
            action(r.snap.save_key, row.code, player)
            self._render()

        def open_tools(player: int | None) -> None:
            self._comparing = (row.code, player) if player else None
            self._render()

        base = row.base or (row.players[0].id if row.players else None)
        if self._comparing and self._comparing[0] == row.code and base:
            view = build_comparison(r.snap, row.code, base, self._comparing[1])
            if view:
                comparison_detail(view, lambda: open_tools(None), column)
                return
        shown = tuple(p.id for p in row.players + row.added)
        box = AddBox(lambda text: search_players(r.snap, row.code, text, shown), lambda id: change(self._picks.add, id))
        position_detail(row, lambda id: self._choose_base(row.code, id), lambda id: change(self._picks.remove, id),
                        open_tools, box, column)

    def _add_lineup(self, column: QVBoxLayout, r: Result) -> None:
        picks, old, against = self._picks.lineup(r.snap.save_key), self._request, AGAINST[self._against]
        same = old and (old.picks, old.against) == (picks, against) and (old.snap.players, old.snap.first_league) == (r.snap.players, r.snap.first_league)
        if not same:
            self._request, self._lineup, self._lineup_ready = LineupRequest(r.snap, self._rules, picks, against), None, False
        self.info.setText("시즌 성적 기준")
        if not self._lineup_ready:
            column.addWidget(label("타순을 계산하는 중입니다.", SMALL, color=MUTED))
            return
        view = build_lineup(r.snap, self._lineup, self._rules)
        if view.empty:
            column.addWidget(label(view.empty, SMALL, color=MUTED, wrap=True))
            return
        column.addLayout(lineup_header())
        column.addSpacing(4)
        for row in view.rows:
            self._add(column, row.code, lineup_row(row), lambda to, x=row: self._draw_slot(view, x, r, to))

    def _draw_slot(self, view: LineupView, row: LineupRow, r: Result, column: QVBoxLayout) -> None:
        def swap(player: int | None) -> None:
            self._picks.set(r.snap.save_key, LINEUP + row.code, player)
            self._picked[ORDER] = row.code
            self._render()

        lineup_detail(view, row, swap, column)

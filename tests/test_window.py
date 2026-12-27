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


def diagnosed():
    from dataclasses import replace
    from test_diagnosis_view import DIAGNOSIS
    return replace(make_result(), diagnosis=DIAGNOSIS)


def body_text(w):
    from PySide6.QtWidgets import QLabel
    return "\n".join(label.text() for label in w._scroll.widget().findChildren(QLabel))


def test_tab_switch_hides_position_filters(qapp):
    w = OverlayWindow()
    w.show_result(diagnosed())
    assert not w.filter_bar.isHidden() and "지금 교체" in body_text(w)
    w.choose_tab("팀 진단")
    assert w.filter_bar.isHidden() and "팀 진단" in w.title.text()
    text = body_text(w)
    assert "진짜 약점" in text and "지금 교체" not in text
    assert "살펴볼 선수 · 성적만 본 결과입니다. 연봉과 상대 팀 의사는 반영하지 않았습니다." in text
    w.choose_tab("엔트리 점검")
    assert not w.filter_bar.isHidden() and "지금 교체" in body_text(w)


def test_tab_is_kept_after_reopen_and_new_result(qapp):
    w = OverlayWindow()
    w.show_result(diagnosed())
    w.choose_tab("팀 진단")
    w.toggle(); w.toggle(); w.toggle()
    w.show_result(diagnosed())
    assert "진짜 약점" in body_text(w)


def test_error_clears_both_tabs(qapp):
    from ootp_assistant.game.reader import GameError
    w = OverlayWindow()
    w.show_result(diagnosed())
    w.choose_tab("팀 진단")
    w.show_error(GameError("roster", "비시즌입니다."))
    for tab in ("팀 진단", "엔트리 점검", "팀 진단"):
        w.choose_tab(tab)
        assert body_text(w) == "" and not w.message.isHidden()


def test_collecting_notice_is_shown_once_and_not_while_asking_name(qapp):
    w = OverlayWindow()
    w.show_result(make_result())
    assert body_text(w).count("수집 중") == 1
    w.show_result(make_result(needs_name=True))
    assert "수집 중" not in body_text(w)  # 이름을 정해야 쌓이므로 기다리라는 안내는 틀리다


def test_entry_columns_fit_without_horizontal_scroll(qapp):
    from builders import down, snapshot, up
    from dataclasses import replace
    from ootp_assistant.config import Rules
    from ootp_assistant.recommend import recommend
    snap = snapshot(down("2B", 200, .400, name="로드리게스 데이비슨"), up("SS", 200, 1.400, name="페르난데스 곤살레스"))
    w = OverlayWindow()
    w.show_result(replace(make_result(), snap=snap, report=recommend(snap, {}, Rules())))
    w.show()
    qapp.processEvents()
    body = w._scroll.widget()
    assert w.visible_swaps() == 1
    assert body.minimumSizeHint().width() <= w._scroll.viewport().width()

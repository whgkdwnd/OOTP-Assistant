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
    from test_diagnosis_view import DIAGNOSIS, SNAP
    r = make_result()
    return replace(r, snap=replace(r.snap, clubs=SNAP.clubs), diagnosis=DIAGNOSIS)


def texts(widget):
    from PySide6.QtWidgets import QLabel
    return "\n".join(label.text() for label in widget.findChildren(QLabel))


def list_text(w):
    return texts(w.list_area.widget())


def detail_text(w):
    return texts(w.detail_area.widget())


def test_tab_switch_hides_position_filters(qapp):
    w = OverlayWindow()
    w.show_result(diagnosed())
    assert not w.filter_bar.isHidden() and "지금 교체" in list_text(w)
    w.choose_tab("팀 진단")
    assert w.filter_bar.isHidden()
    assert "진짜 약점" in list_text(w) and "지금 교체" not in list_text(w)
    assert "상대 선수는 성적만 본 결과입니다. 연봉과 상대 팀 의사는 반영하지 않았습니다." in detail_text(w)
    w.choose_tab("엔트리 점검")
    assert not w.filter_bar.isHidden() and "지금 교체" in list_text(w)


def test_tab_is_kept_after_reopen_and_new_result(qapp):
    w = OverlayWindow()
    w.show_result(diagnosed())
    w.choose_tab("팀 진단")
    w.toggle(); w.toggle(); w.toggle()
    w.show_result(diagnosed())
    assert "진짜 약점" in list_text(w)


def test_error_clears_both_tabs(qapp):
    from ootp_assistant.game.reader import GameError
    w = OverlayWindow()
    w.show_result(diagnosed())
    w.choose_tab("팀 진단")
    w.show_error(GameError("roster", "비시즌입니다."))
    for tab in ("팀 진단", "엔트리 점검", "팀 진단"):
        w.choose_tab(tab)
        assert w.content.isHidden() and not w.message.isHidden()
        assert list_text(w) == detail_text(w) == ""
    assert w.team.text() == ""


def test_collecting_notice_not_shown_while_asking_name(qapp):
    w = OverlayWindow()
    w.show_result(make_result())
    assert "수집 중" in w.info.text()
    w.show_result(make_result(needs_name=True))
    assert "수집 중" not in w.info.text()  # 이름을 정해야 쌓이므로 기다리라는 안내는 틀리다


def two_swaps():
    from dataclasses import replace
    from builders import down, snapshot, up
    from ootp_assistant.config import Rules
    from ootp_assistant.recommend import recommend
    snap = snapshot(down("2B", 200, .400, name="로드리게스 데이비슨"), up("SS", 200, 1.400, name="페르난데스 곤살레스"),
                    down("CF", 200, .600, name="박정우"), up("CF", 200, 1.200, name="한승연"))
    return replace(make_result(), snap=snap, report=recommend(snap, {}, Rules()))


def test_first_item_is_selected_and_click_changes_detail(qapp):
    w = OverlayWindow()
    w.show_result(two_swaps())
    assert "페르난데스 곤살레스" in detail_text(w) and "한승연" not in detail_text(w)
    assert "포지션 확인" in list_text(w)
    QTest.mouseClick(w.rows()[1], Qt.MouseButton.LeftButton)
    assert "한승연" in detail_text(w) and "페르난데스 곤살레스" not in detail_text(w)


def test_selection_survives_new_result_and_falls_back_to_first(qapp):
    w = OverlayWindow()
    r = two_swaps()
    w.show_result(r)
    QTest.mouseClick(w.rows()[1], Qt.MouseButton.LeftButton)
    w.show_result(r)
    assert "한승연" in detail_text(w)
    w.choose_group("내야")
    assert "페르난데스 곤살레스" in detail_text(w)


def test_diagnosis_click_shows_that_position(qapp):
    w = OverlayWindow()
    w.show_result(diagnosed())
    w.choose_tab("팀 진단")
    assert "LG · 95타석" in detail_text(w)
    QTest.mouseClick(w.rows()[-1], Qt.MouseButton.LeftButton)
    assert "3루" in detail_text(w) and "LG · 95타석" not in detail_text(w)


def test_fits_default_window_without_horizontal_scroll(qapp):
    w = OverlayWindow()
    w.show_result(two_swaps())
    w.show()
    qapp.processEvents()
    for area in (w.list_area, w.detail_area):
        assert area.widget().minimumSizeHint().width() <= area.viewport().width()


def test_digits_share_one_width(qapp):
    from PySide6.QtGui import QFontInfo
    w = OverlayWindow()
    w.show_result(two_swaps())
    label = next(x for x in w.rows()[0].findChildren(type(w.team)) if x.text() == "1.400")
    metrics = label.fontMetrics()
    assert QFontInfo(label.font()).family() == "Pretendard"
    assert metrics.horizontalAdvance("111") == metrics.horizontalAdvance("000")


def test_close_button(qapp):
    w = OverlayWindow()
    w.toggle()
    w.close_button.click()
    assert not w.isVisible()


def test_drag_header_moves_window_but_body_does_not(qapp):
    from PySide6.QtCore import QPoint
    w = OverlayWindow()
    w.show()
    w.move(100, 100)
    assert w.placed is False
    for start, moved in ((QPoint(400, 400), False), (QPoint(400, 8), True)):
        QTest.mousePress(w, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(w, start + QPoint(40, 30))
        QTest.mouseRelease(w, Qt.MouseButton.LeftButton, pos=start)
        assert w.placed is moved
    assert w.pos() == QPoint(140, 130)


def test_place_is_remembered(qapp, tmp_path):
    from ootp_assistant.ui.placement import restore, save
    file = tmp_path / "window.json"
    a, b, c = OverlayWindow(), OverlayWindow(), OverlayWindow()
    save(file, a)
    restore(file, b)
    assert b.placed is False  # 옮긴 적이 없으면 계속 게임 가운데에 띄운다
    a.move(30, 40); a.resize(780, 590); a.placed = True
    save(file, a)
    restore(file, c)
    assert (c.x(), c.y(), c.width(), c.height(), c.placed) == (30, 40, 780, 590, True)


def test_bad_or_offscreen_place_is_ignored(qapp, tmp_path):
    from ootp_assistant.ui.placement import restore
    file = tmp_path / "window.json"
    for text in ("", "[]", '{"x": "a"}', '{"x": 90000, "y": 90000, "width": 760, "height": 580}'):
        file.write_text(text)
        w = OverlayWindow()
        restore(file, w)
        assert w.placed is False
    restore(tmp_path / "none.json", OverlayWindow())


def with_squad():
    from dataclasses import replace
    from test_diagnosis_view import squad
    main, sub, snap = squad()
    return replace(diagnosed(), snap=snap)


def test_clicking_our_player_changes_base_and_again_resets(qapp):
    w = OverlayWindow()
    w.show_result(with_squad())
    w.choose_tab("팀 진단")
    assert "주전이" in list_text(w)
    text = detail_text(w)
    assert "주전" in text and "부상" in text and "상대이" not in text
    QTest.mouseClick(w.base_rows()[1], Qt.MouseButton.LeftButton)
    assert "상대이" in detail_text(w)
    w.show_result(with_squad_like(w))  # 새로 읽어도 고른 기준이 남는다
    assert "상대이" in detail_text(w)
    QTest.mouseClick(w.base_rows()[1], Qt.MouseButton.LeftButton)
    assert "상대이" not in detail_text(w)


def with_squad_like(w):
    from dataclasses import replace
    return replace(w._result)


def edge(w, x, y):
    from PySide6.QtCore import QPoint
    found = w.childAt(QPoint(x, y))
    assert type(found).__name__ == "Edge", (x, y, found)
    return found


def test_every_edge_resizes(qapp):
    from PySide6.QtCore import QPoint, QRect
    w = OverlayWindow()
    w.show()
    for at, by, expected in (
            ((899, 300), (50, 9), (100, 100, 950, 600)), ((450, 599), (9, 40), (100, 100, 900, 640)),
            ((0, 300), (-30, 9), (70, 100, 930, 600)), ((450, 0), (9, -20), (100, 80, 900, 620)),
            ((899, 599), (20, 30), (100, 100, 920, 630)), ((1, 1), (-20, -30), (80, 70, 920, 630))):
        w.placed = False
        w.setGeometry(100, 100, 900, 600)
        grip = edge(w, *at)
        start = grip.mapFrom(w, QPoint(*at))
        QTest.mousePress(grip, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(grip, start + QPoint(*by))
        QTest.mouseRelease(grip, Qt.MouseButton.LeftButton)
        assert w.geometry() == QRect(*expected)
        assert w.placed is (expected[:2] != (100, 100))


def test_resize_from_left_stops_at_minimum_without_pushing_window(qapp):
    from PySide6.QtCore import QPoint
    w = OverlayWindow()
    w.show()
    w.setGeometry(100, 100, 900, 600)
    grip = edge(w, 0, 300)
    QTest.mousePress(grip, Qt.MouseButton.LeftButton, pos=QPoint(0, 100))
    QTest.mouseMove(grip, QPoint(700, 100))
    assert w.width() == w.minimumWidth() and w.geometry().right() == 999


def test_content_fits_at_smallest_size(qapp):
    from dataclasses import replace
    w = OverlayWindow()
    r = with_squad()
    long = replace(r.snap.players[1], name="로드리게스 데이비슨", injured=True)
    w.resize(w.minimumSize())
    w.show()
    for result, tab in ((replace(r, snap=replace(r.snap, players=(r.snap.players[0], long))), "팀 진단"),
                        (two_swaps(), "엔트리 점검")):
        w.show_result(result)
        w.choose_tab(tab)
        qapp.processEvents()
        for area in (w.list_area, w.detail_area):
            assert area.widget().minimumSizeHint().width() <= area.viewport().width(), tab


def test_search_add_and_remove_player(qapp):
    from dataclasses import replace
    from test_diagnosis_view import crowd
    *_, rival, _, _, snap = crowd()
    w = OverlayWindow()
    w.show_result(replace(diagnosed(), snap=snap))
    w.choose_tab("팀 진단")
    w.show()
    box = w.add_box()
    assert box.field.isHidden()
    box.button.click()
    assert not box.field.isHidden()
    box.field.setText("김상")
    assert "두산 1군" in texts(box)
    QTest.mouseClick(box.results()[0], Qt.MouseButton.LeftButton)
    assert "김상대" in detail_text(w) and "보정 OPS +." in detail_text(w)
    w.show_result(w._result)
    assert "김상대" in detail_text(w)
    w.remove_buttons()[0].click()
    assert "김상대" not in detail_text(w)


def test_search_says_when_nobody_matches(qapp):
    w = OverlayWindow()
    w.show_result(with_squad())
    w.choose_tab("팀 진단")
    box = w.add_box()
    box.button.click()
    box.field.setText("없는이름")
    assert "찾는 선수가 없습니다" in texts(box) and box.results() == []


def test_search_works_while_hangul_is_being_composed(qapp):
    from PySide6.QtGui import QInputMethodEvent
    w = OverlayWindow()
    w.show_result(with_squad())
    w.choose_tab("팀 진단")
    w.show()
    box = w.add_box()
    box.button.click()
    qapp.sendEvent(box.field, QInputMethodEvent("상", []))
    assert len(box.results()) == 1


def lineup_window():
    from dataclasses import replace
    from ootp_assistant.lineup import solve
    from test_lineup_view import team
    w = OverlayWindow()
    asked = []
    w.lineup_wanted.connect(asked.append)
    result = replace(make_result(), snap=team())

    def answer(request):
        w.show_lineup(request, solve(request.snap, request.rules, request.picks, request.against))
    return w, asked, result, answer


def test_lineup_is_calculated_only_when_tab_is_open(qapp):
    w, asked, result, answer = lineup_window()
    w.show_result(result)
    assert asked == []
    w.choose_tab("타순")
    assert len(asked) == 1 and "계산" in list_text(w)
    w.choose_tab("팀 진단"); w.choose_tab("타순")
    assert len(asked) == 1  # 계산 중에 다시 묻지 않는다
    answer(asked[0])
    assert "최강타" in list_text(w) and "경기당 기대득점" in detail_text(w)
    w.show_result(result)
    assert len(asked) == 1 and "최강타" in list_text(w)  # 선수가 그대로면 다시 계산하지 않는다


def test_late_lineup_answers_are_ignored(qapp):
    from dataclasses import replace
    from ootp_assistant.game.reader import GameError
    w, asked, result, answer = lineup_window()
    w.show_result(result)
    w.choose_tab("타순")
    changed = replace(result, snap=replace(result.snap, players=result.snap.players[:-1]))
    w.show_result(changed)
    assert len(asked) == 2
    answer(asked[0])
    assert "최강타" not in list_text(w)
    w.show_error(GameError("not_running", "꺼짐"))
    answer(asked[1])
    assert w.content.isHidden() and list_text(w) == ""


def test_swap_player_and_undo(qapp):
    w, asked, result, answer = lineup_window()
    w.show_result(result)
    w.choose_tab("타순")
    answer(asked[-1])
    second = next(i for i, r in enumerate(w.rows()) if "2루" in texts(r))
    QTest.mouseClick(w.rows()[second], Qt.MouseButton.LeftButton)
    QTest.mouseClick(w.base_rows()[0], Qt.MouseButton.LeftButton)
    assert set(asked[-1].picks) == {"2B"}
    answer(asked[-1])
    assert "벤치" in list_text(w) and "포지션 확인" in list_text(w)
    assert "벤치" in detail_text(w)  # 바꾼 자리를 계속 보여준다
    w.undo_button().click()
    assert asked[-1].picks == {}


def test_immediate_lineup_answer_is_drawn_once(qapp):
    w, asked, result, answer = lineup_window()
    w.lineup_wanted.connect(answer)
    w.show_result(result)
    w.choose_tab("타순")
    assert len(w.rows()) == 9
    assert detail_text(w).count("경기당 기대득점") == 1


def test_click_candidate_shows_tools_and_back(qapp):
    from dataclasses import replace
    from test_diagnosis_view import squad
    from test_tools import tools
    main, sub, snap = squad()
    snap = replace(snap, players=tuple(replace(p, tools=tools(90)) for p in snap.players),
                   rivals=tuple(replace(p, tools=tools(100)) for p in snap.rivals))
    w = OverlayWindow()
    w.show_result(replace(diagnosed(), snap=snap))
    w.choose_tab("팀 진단")
    QTest.mouseClick(w.base_rows()[1], Qt.MouseButton.LeftButton)  # 백업을 기준으로
    row = next(r for r in w.base_rows() if "상대이" in texts(r))
    QTest.mouseClick(row, Qt.MouseButton.LeftButton)
    text = detail_text(w)
    assert "5툴 비교" in text and "백업이" in text and "상대이" in text and "송구" in text
    w.back_button().click()
    assert "5툴 비교" not in detail_text(w) and "우리 1군" in detail_text(w)


def test_lineup_against_left_or_right(qapp):
    w, asked, result, answer = lineup_window()
    w.show_result(result)
    assert w.hand_bar.isHidden()
    w.choose_tab("타순")
    assert not w.hand_bar.isHidden() and asked[-1].against == ""
    w.choose_against("좌완")
    assert asked[-1].against == "L"
    w.choose_against("우완")
    assert asked[-1].against == "R"
    assert [b.text() for b in w._hands.buttons() if b.isChecked()] == ["우완"]

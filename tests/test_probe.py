import struct

import pytest

from fake_game import BASE, FakeGame, bat
from ootp_assistant.game import layout as L
from ootp_assistant.game.memory import Memory
from ootp_assistant.game.probe import probe_text
from ootp_assistant.game.reader import GameError, read_snapshot


def poke(game, mem, player_id, offset, data):
    """가짜 메모리의 선수 객체에 값을 써넣는다."""
    base = next(a for a in game_players(mem) if mem.number(a + L.PLAYER_ID, "I") == player_id)
    at = base + offset - BASE
    game._m[at:at + len(data)] = data


def game_players(mem):
    from ootp_assistant.game.reader import database
    return mem.vector(database(mem, BASE) + L.DB_PLAYERS, 1000)


@pytest.fixture
def built():
    game = FakeGame()
    game.add_player(5, 1, 6, "김", "도영", active=1, stats=[
        bat(2026, 1, 221, pa=100, ab=90, h=30), bat(2026, 1, 221, split=2, pa=30, ab=27, h=9),
        bat(2025, 1, 221, pa=500, ab=450, h=130)])
    game.add_player(6, 1, 1, "양", "현종", active=1)
    mem, base = game.build()
    poke(game, mem, 5, L.PLAYER_BATS, bytes([2, 1]))
    poke(game, mem, 6, L.PLAYER_BATS, bytes([1, 2]))
    return game, mem, base


def test_lists_hands_stats_and_unknown_bytes(built):
    game, mem, base = built
    row = next(a for a in game_players(mem) if mem.number(a + L.PLAYER_ID, "I") == 5)
    stat = mem.vector(row + L.PLAYER_BATTING, 10)[0] - BASE
    struct.pack_into("<H", game._m, stat + L.BAT_SB, 17)
    game._m[stat + L.BAT_CS], game._m[stat + 0x4F] = 4, 6
    text = probe_text(mem, base)
    line = next(x for x in text.splitlines() if x.startswith("김도영"))
    assert "타석 좌" in line and "던지는 손 우" in line and "도루 17" in line and "도루실패 4" in line
    assert "4F=6" in line
    assert "구분별 타석 1:100 2:30" in line  # 지난해 기록은 섞지 않는다
    assert any(x.startswith("양현종") and "던지는 손 좌" in x for x in text.splitlines())


def test_reads_scout_report_from_tree(built):
    game, mem, base = built
    from ootp_assistant.game.reader import database
    team = next(t for t in mem.vector(database(mem, BASE) + L.DB_TEAMS, 100) if mem.number(t + L.TEAM_ID, "I") == 1)
    head, root, left, report = (game._alloc(0x40), game._alloc(0x40), game._alloc(0x40), game._alloc(0xD0))
    for node, l, r, nil, key, value in ((head, root, root, 1, 0, 0), (root, left, head, 0, 100, 0),
                                        (left, head, head, 0, 5, report)):
        game._put(node, "QQQBBxxxxxxIxxxxQ", l, root if node == head else head, r, 1, nil, key, value)
    game._put(team + L.TEAM_SCOUT_REPORTS, "Q", head)
    arm = game._alloc(0xD0)
    game._put(left, "QQQBBxxxxxxIxxxxQ", head, root, head, 1, 0, 6, arm)
    game._put(arm + L.REPORT_PLAYER, "I", 6)
    game._put(arm + L.REPORT_PITCHING, "4H", 500, 410, 390, 380)
    game._put(arm + L.REPORT_STAMINA, "2B", 120, 15)
    assert "투구 500/410/390/380 | 스태미나 120 | 구속 15" in probe_text(mem, base)
    game._put(left, "QQQBBxxxxxxIxxxxQ", head, root, head, 1, 0, 5, report)
    game._put(report + L.REPORT_PLAYER, "I", 5)
    game._put(report + L.REPORT_BATTING, "6H", 410, 520, 300, 350, 330, 390)
    game._put(report + L.REPORT_RUNNING, "4B", 140, 120, 90, 110)
    game._put(report + L.REPORT_FIELDING, "10B", *range(50, 60))
    text = probe_text(mem, base)
    line = next(x for x in text.splitlines() if x.startswith("김도영"))
    assert "타격 410/520/300/350/330/390" in line and "주루 140/120/90/110" in line and "수비 50/51/52/53/54/55/56/57/58/59" in line
    other = next(x for x in text.splitlines() if x.startswith("양현종") or x.startswith("선수"))
    assert "주루 140" not in other


def test_broken_tree_does_not_hang(built):
    game, mem, base = built
    from ootp_assistant.game.reader import database
    team = next(t for t in mem.vector(database(mem, BASE) + L.DB_TEAMS, 100) if mem.number(t + L.TEAM_ID, "I") == 1)
    node = game._alloc(0x40)
    game._put(node, "QQQBBxxxxxxIxxxxQ", node, node, node, 0, 0, 1, 0)
    game._put(team + L.TEAM_SCOUT_REPORTS, "Q", node)
    assert "주루 –" in probe_text(mem, base)


def test_error_is_passed_on(built):
    game, mem, base = built
    game.running = False
    with pytest.raises(GameError):
        probe_text(mem, base)


def test_includes_rival_players_to_see_whether_reports_exist():
    game = FakeGame()
    game.add_team(3, "두산", 221)
    for i in range(8):
        game.add_player(50 + i, 3, 6, "김", "상대%d" % i, active=1, stats=[bat(2026, 3, 221, pa=10 * i, ab=10 * i, h=i)])
    text = probe_text(*game.build())
    rivals = text.split("[상대 타자]")[1].splitlines()
    assert "상대 구단 타자 8명 중 보고서 0명" in rivals[1]
    assert [x.split(" | ")[0] for x in rivals[2:5]] == ["김상대7", "김상대6", "김상대5"]

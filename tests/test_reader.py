from datetime import date

import pytest

from fake_game import bat, pit
from ootp_assistant.game.reader import GameError, read_date, read_snapshot
from ootp_assistant.models import BattingLine, PitchingLine


def by_id(snap, id):
    return next(p for p in snap.players if p.id == id)


def test_reads_both_teams(game):
    game.add_player(2, 2, 1, "김", "하나", injured=1)
    s = read_snapshot(*game.build())
    assert (s.date, s.team_id, s.save_key) == (date(2026, 4, 17), 1, r"C:\saves\KBO.lg")
    assert s.team_name == "KIA"
    assert sum(p.active for p in s.players if p.on_first_team) == 29
    farm = by_id(s, 2)
    assert (farm.name, farm.on_first_team, farm.injured, farm.position) == ("김하나", False, True, 1)


def test_ignores_other_league_split_year_and_total_row(game):
    line = dict(pa=75, ab=68, h=22)
    game.add_player(3239, 1, 5, "김", "도영", stats=[
        bat(2026, 1, 221, **line), bat(2026, 0, 221, **line), bat(2026, 1, 221, split=2, **line),
        bat(2025, 1, 221, **line), bat(2026, 9, 80, pa=19, ab=17, h=4)])
    p = by_id(read_snapshot(*game.build()), 3239)
    assert p.first.pa == 75
    assert p.farm is None


def test_adds_two_teams_in_same_league(game):
    game.add_player(5, 1, 5, "이", "적", stats=[
        bat(2026, 1, 221, pa=10, ab=10), bat(2026, 3, 221, pa=5, ab=5), bat(2026, 0, 221, pa=15, ab=15)])
    assert by_id(read_snapshot(*game.build()), 5).first.pa == 15


def test_keeps_first_and_farm_records_apart(game):
    game.add_player(6, 1, 1, "최", "지민", stats=[
        pit(2026, 1, 221, ip=5, er=8), pit(2026, 2, 222, ip=1, third=1)])
    p = by_id(read_snapshot(*game.build()), 6)
    assert (p.first.outs, p.first.era, p.farm.outs) == (15, pytest.approx(14.4), 4)


def test_league_totals_include_other_clubs_but_not_retired(game):
    game.add_team(3, "두산", 221)
    game.add_player(7, 3, 7, "타", "팀", stats=[bat(2026, 3, 221, pa=40, ab=40, h=10)])
    game.add_player(8, 1, 7, "내", "팀", stats=[bat(2026, 1, 221, pa=60, ab=60, h=20)])
    game.add_player(9, 0, 7, "은", "퇴", retired=1, stats=[bat(2026, 1, 221, pa=99, ab=99, h=9)])
    s = read_snapshot(*game.build())
    assert s.first_league.batting.pa == 100
    assert 7 not in {p.id for p in s.players}


def test_save_key_falls_back_to_league_path_then_unknown(game):
    game.save_path = ""
    assert read_snapshot(*game.build()).save_key == "unknown"
    game.league_path = r"D:\s\Other.lg\news"
    assert read_snapshot(*game.build()).save_key == r"D:\s\Other.lg"


@pytest.mark.parametrize("breakage, kind", [
    ("no_kbo_team", "not_kbo"), ("active_19", "roster"), ("active_36", "roster"),
    ("names_11_percent_empty", "layout"), ("hits_over_at_bats", "layout"),
    ("no_database", "no_save"), ("date_changes_while_reading", "busy")])
def test_refuses_bad_data(game, breakage, kind):
    game.break_with(breakage)
    with pytest.raises(GameError) as e:
        read_snapshot(*game.build())
    assert e.value.kind == kind
    assert e.value.message


def test_closed_game_is_not_running(game):
    mem, base = game.build()
    read_snapshot(mem, base)
    game.running = False
    with pytest.raises(GameError) as e:
        read_date(mem, base)
    assert e.value.kind == "not_running"


def test_line_math():
    assert BattingLine(pa=112, ab=100, h=30, d=5, t=1, hr=4, bb=10, hp=1, sf=1).ops == pytest.approx(.856, abs=.001)
    assert BattingLine().ops is None and PitchingLine().era is None
    assert BattingLine(pa=5, h=2) - BattingLine(pa=3, h=1) == BattingLine(pa=2, h=1)


def test_save_key_is_found_by_scanning_only_when_unambiguous(game):
    game.save_path = ""
    game.stray_strings = ["hello", r"C:\s\내 리그.lg\news", r"C:\s\내 리그.lg"]
    assert read_snapshot(*game.build()).save_key == r"C:\s\내 리그.lg"
    game.stray_strings.append(r"C:\s\다른 리그.lg")
    assert read_snapshot(*game.build()).save_key == "unknown"


def test_roster_message_mentions_count_and_offseason(game):
    game.break_with("active_19")
    with pytest.raises(GameError) as e:
        read_snapshot(*game.build())
    assert "19명" in e.value.message and "비시즌" in e.value.message


def test_follows_game_to_newly_loaded_save(game):
    mem, base = game.build()
    assert read_date(mem, base) == date(2026, 4, 17)
    game.reload((2026, 4, 10))
    assert read_date(mem, base) == date(2026, 4, 10)


@pytest.mark.parametrize("text", ["http://www.lgtwins.com/x", r"C:\s\my.lgbackup\x", "twins.lg", "http://a/b.lg"])
def test_save_scan_rejects_strings_that_are_not_save_paths(game, text):
    game.save_path = ""
    game.stray_strings = [text]
    assert read_snapshot(*game.build()).save_key == "unknown"


def add_doosan(game, **values):
    game.add_team(3, "두산", 221)
    game.add_team(4, "이천", 222, parent=3)
    game.add_player(50, 3, 4, "김", "두산", active=1, stats=[bat(2026, 3, 221, **(dict(pa=40, ab=38, h=12) | values))])
    game.add_player(51, 4, 4, "이", "이천", stats=[bat(2026, 4, 222, pa=30, ab=28, h=9)])


def test_reads_rival_first_and_farm_players(game):
    add_doosan(game)
    game.add_team(9, "상무", 222)  # 모구단이 없는 2군 팀
    game.add_player(90, 9, 4, "박", "상무")
    s = read_snapshot(*game.build())
    assert {(p.id, p.club_id, p.on_first_team) for p in s.rivals} == {(50, 3, True), (51, 3, False)}
    assert dict(s.clubs) == {1: "KIA", 3: "두산"}
    assert not {50, 51, 90} & {p.id for p in s.players}
    assert all(p.club_id == 1 for p in s.players)
    farm = next(p for p in s.rivals if p.id == 51)
    assert (farm.name, farm.first, farm.farm.pa) == ("이이천", None, 30)


@pytest.mark.parametrize("break_it", ["hits", "names"])
def test_broken_rivals_only_turn_off_diagnosis(game, break_it):
    add_doosan(game, **(dict(h=39) if break_it == "hits" else {}))
    if break_it == "names":
        game.players[-1]["last"] = game.players[-1]["first"] = ""
    s = read_snapshot(*game.build())
    assert len(s.players) == 29
    assert (s.rivals, s.clubs, s.rivals_ok) == ((), (), False)


def test_good_rivals_are_marked_ok(game):
    add_doosan(game)
    assert read_snapshot(*game.build()).rivals_ok is True


def poke(game, mem, base, player_id, offset, data):
    from fake_game import BASE
    from ootp_assistant.game import layout as L
    from ootp_assistant.game.reader import database
    at = next(a for a in mem.vector(database(mem, base) + L.DB_PLAYERS, 1000) if mem.number(a + L.PLAYER_ID, "I") == player_id)
    game._m[at + offset - BASE:at + offset - BASE + len(data)] = data
    return at


def test_reads_hands_splits_and_starts(game):
    import struct
    from ootp_assistant.game import layout as L
    game.add_player(5, 1, 7, "오", "소리오", active=1, stats=[
        bat(2026, 1, 221, pa=75, ab=70, h=20), bat(2026, 1, 221, split=3, pa=61, ab=57, h=17),
        bat(2026, 1, 221, split=2, pa=14, ab=13, h=3), bat(2026, 9, 999, split=2, pa=50, ab=50, h=50)])
    mem, base = game.build()
    at = poke(game, mem, base, 5, L.PLAYER_BATS, bytes([2, 1]))
    rows = []
    for league, position, starts in ((221, 4, 7), (221, 7, 10), (999, 5, 1), (221, 9, 0)):
        row = game._alloc(0x80)
        game._put(row + L.STAT_YEAR, "h", 2026)
        game._put(row + L.FIELD_LEAGUE, "I", league)
        game._put(row + L.FIELD_TEAM, "I", 1)
        game._put(row + L.FIELD_POSITION, "B", position)
        game._put(row + L.FIELD_STARTS, "H", starts)
        rows.append(row)
    game._vector(at + L.PLAYER_FIELDING, rows)
    p = next(p for p in read_snapshot(mem, base).players if p.id == 5)
    assert (p.bats, p.first.pa, p.vs_left.pa, p.vs_right.pa) == ("L", 75, 14, 61)
    assert dict(p.starts) == {4: 7, 7: 10}


def test_reads_scouted_pitching(game):
    from ootp_assistant.game import layout as L
    from ootp_assistant.game.reader import database
    game.add_player(6, 1, 1, "양", "현종", active=1)
    mem, base = game.build()
    team = next(t for t in mem.vector(database(mem, base) + L.DB_TEAMS, 100) if mem.number(t + L.TEAM_ID, "I") == 1)
    head, root, report = game._alloc(0x40), game._alloc(0x40), game._alloc(0xD0)
    game._put(head, "QQQBBxxxxxxIxxxxQ", root, root, root, 1, 1, 0, 0)
    game._put(root, "QQQBBxxxxxxIxxxxQ", head, head, head, 1, 0, 6, report)
    game._put(team + L.TEAM_SCOUT_REPORTS, "Q", head)
    game._put(report + L.REPORT_PLAYER, "I", 6)
    game._put(report + L.REPORT_PITCHING, "4H", 240, 372, 322, 366)
    game._put(report + L.REPORT_STAMINA, "2B", 124, 8)
    t = next(p for p in read_snapshot(mem, base).players if p.id == 6).tools
    assert (t.stuff, t.control, t.movement, t.stamina, t.velocity) == (240, 372, 344, 124, 8)


def test_reads_scouted_tools(game):
    from ootp_assistant.game import layout as L
    from ootp_assistant.game.reader import database
    game.add_player(5, 1, 7, "오", "소리오", active=1)
    mem, base = game.build()
    team = next(t for t in mem.vector(database(mem, base) + L.DB_TEAMS, 100) if mem.number(t + L.TEAM_ID, "I") == 1)
    head, root, report = game._alloc(0x40), game._alloc(0x40), game._alloc(0xD0)
    game._put(head, "QQQBBxxxxxxIxxxxQ", root, root, root, 1, 1, 0, 0)
    game._put(root, "QQQBBxxxxxxIxxxxQ", head, head, head, 1, 0, 5, report)
    game._put(team + L.TEAM_SCOUT_REPORTS, "Q", head)
    game._put(report + L.REPORT_PLAYER, "I", 5)
    game._put(report + L.REPORT_BATTING, "6H", 402, 370, 354, 268, 379, 420)
    game._put(report + L.REPORT_RUNNING, "4B", 58, 150, 36, 139)
    game._put(report + L.REPORT_FIELDING, "10B", 90, 100, 93, 110, 121, 117, 104, 1, 3, 5)
    s = read_snapshot(mem, base)
    t = next(p for p in s.players if p.id == 5).tools
    assert (t.contact, t.power, t.speed) == (402, 370, 58)
    assert (t.infield, t.infield_arm, t.outfield, t.outfield_arm, t.catcher, t.catcher_arm) == (100, 93, 119, 104, 4, 1)
    assert next(p for p in s.players if p.id != 5).tools is None


def test_reads_steals_and_double_plays(game):
    game.add_player(5, 1, 7, "박", "재현", active=1, stats=[bat(2026, 1, 221, pa=62, ab=56, h=14, sb=2, cs=1, gdp=2)])
    line = next(p for p in read_snapshot(*game.build()).players if p.id == 5).first
    assert (line.sb, line.cs, line.gdp) == (2, 1, 2)

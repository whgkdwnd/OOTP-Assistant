from datetime import date

import pytest

from ootp_assistant.models import BattingLine, LeagueTotals, PitchingLine, Player, Snapshot
from ootp_assistant.store import Store

NONE = LeagueTotals(BattingLine(), PitchingLine())


def snap(day, pa=0, *, farm=None, on_first=True, save="A.lg", year=2026, id=1, month=6, rivals=()):
    p = Player(id, "김하나", 25, 6, on_first, on_first, False,
               BattingLine(pa=pa, ab=pa) if pa else None,
               BattingLine(pa=farm, ab=farm) if farm else None)
    return Snapshot(save, date(year, month, day), 1, "KIA", (p,), NONE, NONE, rivals)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "history.db")


def test_recent_is_difference_from_14_days_ago(store):
    for day, pa in [(1, 10), (3, 18), (17, 60)]:
        store.record(snap(day, pa))
    r = store.recent(snap(17, 60))[1]
    assert (r.line.pa, r.days) == (42, 14)


def test_uses_actual_days_when_history_is_short(store):
    store.record(snap(11, 40))
    r = store.recent(snap(17, 60))[1]
    assert (r.line.pa, r.days) == (20, 6)


def test_empty_without_history(store):
    store.record(snap(17, 60))
    assert store.recent(snap(17, 60)) == {}


def test_loading_older_save_drops_future(store):
    for day, pa in [(1, 10), (17, 60), (5, 25)]:
        store.record(snap(day, pa))
    assert store.recent(snap(6, 30))[1].line.pa == 20
    assert store.recent(snap(30, 90))[1].days == 25  # 17일 기록은 사라지고 5일이 기준


def test_new_season_never_subtracts_last_year(store):
    store.record(snap(1, 300, year=2025))
    assert store.recent(snap(17, 60)) == {}


def test_saves_are_separate(store):
    store.record(snap(3, 18, save="B.lg"))
    assert store.recent(snap(17, 60)) == {}
    store.record(snap(1, 5))
    assert store.recent(snap(17, 60, save="B.lg"))[1].line.pa == 42


def test_first_and_farm_records_do_not_mix(store):
    store.record(snap(3, 18, farm=50))
    assert store.recent(snap(17, 20, farm=80, on_first=False))[1].line.pa == 30


def test_first_record_in_league_counts_from_zero(store):
    store.record(snap(3, 18))
    assert store.recent(snap(17, 18, farm=12, on_first=False))[1].line.pa == 12


def test_player_missing_from_baseline_is_skipped(store):
    store.record(snap(3, 18, id=2))
    assert store.recent(snap(17, 60)) == {}


def test_corrected_stats_that_shrink_are_skipped(store):
    store.record(snap(3, 70))
    assert store.recent(snap(17, 60)) == {}


def test_history_survives_restart(tmp_path):
    Store(tmp_path / "h.db").record(snap(3, 18))
    assert Store(tmp_path / "h.db").recent(snap(17, 60))[1].line.pa == 42


def test_demoted_days(store):
    store.record(snap(10, 18))
    store.record(snap(12, 18, on_first=False))
    assert store.demoted_days(snap(17, 18, on_first=False)) == {1: 5}


def test_not_demoted_when_never_on_first_team_or_back_up(store):
    store.record(snap(10, on_first=False))
    assert store.demoted_days(snap(17, on_first=False)) == {}
    store.record(snap(12, 5))
    store.record(snap(14, 5, on_first=False))
    assert store.demoted_days(snap(17, 5)) == {}


def rival(pa, id=50, on_first=True):
    return Player(id, "상대", 25, 6, on_first, on_first, False, BattingLine(pa=pa, ab=pa), None, 3)


def test_old_history_file_is_upgraded(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "old.db")
    db.execute("CREATE TABLE history (save_key TEXT, game_date TEXT, player_id INTEGER, on_first INTEGER,"
               " first TEXT, farm TEXT, PRIMARY KEY (save_key, game_date, player_id))")
    db.execute("INSERT INTO history VALUES ('A.lg', '2026-06-03', 1, 1, '{\"pa\": 18, \"ab\": 18}', NULL)")
    db.commit(); db.close()
    for _ in range(2):  # 두 번 열어도 문제없다
        store = Store(tmp_path / "old.db")
    assert store.recent(snap(17, 60))[1].line.pa == 42
    store.record(snap(17, 60, rivals=(rival(5),)))
    assert store.league_recent(snap(17, 60, rivals=(rival(5),))) is None


def test_league_recent_ignores_days_without_rivals(store):
    store.record(snap(1, 10))
    store.record(snap(10, 30, rivals=(rival(40),)))
    r = store.league_recent(snap(17, 60, rivals=(rival(65),)))
    assert r.days == 7
    assert {id: line.pa for id, line in r.lines.items()} == {1: 30, 50: 25}


def test_league_recent_is_none_until_second_day(store):
    now = snap(17, 60, rivals=(rival(65),))
    store.record(now)
    assert store.league_recent(now) is None


def test_league_recent_uses_first_league_even_for_demoted(store):
    store.record(snap(3, 18, farm=50, rivals=(rival(10),)))
    now = snap(17, 25, farm=80, on_first=False, rivals=(rival(12, on_first=False),))
    assert {id: line.pa for id, line in store.league_recent(now).lines.items()} == {1: 7, 50: 2}


def saved(store, save="A.lg"):
    return [d for d, in store._db.execute(
        "SELECT DISTINCT game_date FROM history WHERE save_key = ? ORDER BY 1", (save,))]


def test_only_latest_saved_days_are_kept(store):
    store.record(snap(1, 5, save="B.lg"), keep_days=3)
    for day in (1, 2, 3, 4):
        store.record(snap(day, 5), keep_days=3)
    assert saved(store) == ["2026-06-02", "2026-06-03", "2026-06-04"]
    assert saved(store, "B.lg") == ["2026-06-01"]


def test_long_jump_keeps_baseline_and_earlier_days(store):
    store.record(snap(1, 5, month=4))
    store.record(snap(2, 8, month=4))
    later = snap(20, 60, month=8)
    store.record(later)
    assert store.recent(later)[1].line.pa == 52
    store.record(snap(3, 9, month=4))  # 다시 4월 세이브로 돌아온다
    assert saved(store) == ["2026-04-01", "2026-04-02", "2026-04-03"]


def test_demoted_days_is_fast_with_whole_league(store):
    import time
    for day in range(1, 13):
        store.record(snap(day, day, on_first=day < 5, rivals=tuple(rival(day, id=100 + i) for i in range(900))))
    start = time.perf_counter()
    assert store.demoted_days(snap(12, 12, on_first=False)) == {1: 7}
    assert time.perf_counter() - start < 1


def test_time_at_another_club_is_not_counted_as_demoted(store):
    store.record(snap(1, 5))
    store.record(snap(2, 5, id=2, rivals=(rival(5, id=1),)))
    now = snap(17, 5, on_first=False)
    store.record(now)
    assert store.demoted_days(now) == {1: 0}


def test_rivals_do_not_change_recent_or_demoted_days(store):
    store.record(snap(3, 18, rivals=(rival(10),)))
    store.record(snap(5, 18, on_first=False, rivals=(rival(12, on_first=False),)))
    now = snap(17, 18, on_first=False, rivals=(rival(12, on_first=False),))
    assert store.demoted_days(now) == {1: 12}
    assert 50 not in store.recent(now)


def test_history_without_new_stats_still_works(store):
    store.record(snap(3, 18))
    store._db.execute("UPDATE history SET first = '{\"pa\": 18, \"ab\": 18}'")
    assert store.recent(snap(17, 60))[1].line.pa == 42

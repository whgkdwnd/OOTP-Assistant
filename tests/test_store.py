from datetime import date

import pytest

from ootp_assistant.models import BattingLine, LeagueTotals, PitchingLine, Player, Snapshot
from ootp_assistant.store import Store

NONE = LeagueTotals(BattingLine(), PitchingLine())


def snap(day, pa=0, *, farm=None, on_first=True, save="A.lg", year=2026, id=1):
    p = Player(id, "김하나", 25, 6, on_first, on_first, False,
               BattingLine(pa=pa, ab=pa) if pa else None,
               BattingLine(pa=farm, ab=farm) if farm else None)
    return Snapshot(save, date(year, 6, day), 1, "KIA", (p,), NONE, NONE)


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

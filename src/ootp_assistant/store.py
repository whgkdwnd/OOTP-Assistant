"""날짜별 누적 성적을 저장하고, 그 차이로 최근 성적을 계산한다."""
import datetime
import json
import sqlite3
from dataclasses import asdict, astuple, dataclass
from pathlib import Path

from .models import BattingLine, Line, PitchingLine, Snapshot


@dataclass(frozen=True)
class Recent:
    line: Line
    days: int


@dataclass(frozen=True)
class LeagueRecent:
    lines: dict[int, Line]  # KBO 전 구단 선수의 KBO 기록 변화
    days: int


def _dump(line: Line | None) -> str | None:
    return json.dumps(asdict(line)) if line else None


class Store:
    def __init__(self, path: Path | str):
        # 읽기 스레드에서 쓰이지만 동시에 두 곳에서 쓰지는 않는다.
        self._db = sqlite3.connect(path, check_same_thread=False)
        with self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS history (save_key TEXT, game_date TEXT, player_id INTEGER,"
                " on_first INTEGER, first TEXT, farm TEXT, PRIMARY KEY (save_key, game_date, player_id))")
            if "rival" not in {row[1] for row in self._db.execute("PRAGMA table_info(history)")}:
                self._db.execute("ALTER TABLE history ADD COLUMN rival INTEGER")  # 이전 버전의 기록은 NULL

    def record(self, snap: Snapshot, keep_days: int = 60) -> None:
        """오늘 상태를 저장한다. 이전 세이브를 불러온 경우 그 뒤의 기록은 버린다.

        저장한 날 중 최근 keep_days일치만 남긴다. 지난 날수로 자르면 날짜를 크게 건너뛸 때 비교할 기록이 사라진다.
        """
        day = snap.date.isoformat()
        with self._db:
            self._db.execute("DELETE FROM history WHERE save_key = ? AND game_date >= ?", (snap.save_key, day))
            self._db.executemany(
                "INSERT INTO history (save_key, game_date, player_id, on_first, first, farm, rival)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(snap.save_key, day, p.id, p.on_first_team, _dump(p.first), _dump(p.farm), rival)
                 for rival, group in ((0, snap.players), (1, snap.rivals)) for p in group])
            self._db.execute(
                "DELETE FROM history WHERE save_key = :save AND game_date < (SELECT MIN(game_date) FROM ("
                "SELECT DISTINCT game_date FROM history WHERE save_key = :save ORDER BY game_date DESC LIMIT :keep))",
                {"save": snap.save_key, "keep": keep_days})

    def last_date(self, save_key: str) -> datetime.date | None:
        day = self._db.execute("SELECT MAX(game_date) FROM history WHERE save_key = ?", (save_key,)).fetchone()[0]
        return datetime.date.fromisoformat(day) if day else None

    def _baseline(self, snap: Snapshot, days: int, with_rivals: bool = False) -> str | None:
        """days일 전 이전의 가장 늦은 날짜. 없으면 올해 가장 오래된 날짜."""
        cutoff = (snap.date - datetime.timedelta(days=days)).isoformat()
        scope = (snap.save_key, f"{snap.date.year}-01-01")
        query = "SELECT {} FROM history WHERE save_key = ? AND game_date >= ? AND game_date {} ?"
        if with_rivals:
            query += " AND rival = 1"
        latest = self._db.execute(query.format("MAX(game_date)", "<="), (*scope, cutoff)).fetchone()[0]
        return latest or self._db.execute(
            query.format("MIN(game_date)", "<"), (*scope, snap.date.isoformat())).fetchone()[0]

    def recent(self, snap: Snapshot, days: int = 14) -> dict[int, Recent]:
        day = self._baseline(snap, days)
        if not day:
            return {}
        old, span = self._saved(snap, day)
        out = {}
        for p in snap.players:
            if p.id in old:
                first, farm = old[p.id]
                line = self._change(p.first, first) if p.on_first_team else self._change(p.farm, farm)
                if line:
                    out[p.id] = Recent(line, span)
        return out

    def league_recent(self, snap: Snapshot, days: int = 14) -> LeagueRecent | None:
        """KBO 전 구단의 최근 KBO 기록. 비교할 날의 상대 구단 기록이 없으면 None."""
        day = self._baseline(snap, days, with_rivals=True)
        if not day:
            return None
        old, span = self._saved(snap, day)
        lines = {p.id: line for p in snap.players + snap.rivals
                 if p.id in old and (line := self._change(p.first, old[p.id][0]))}
        return LeagueRecent(lines, span)

    def _saved(self, snap: Snapshot, day: str) -> tuple[dict[int, tuple[str | None, str | None]], int]:
        """그날 저장한 {선수 ID: (1군 기록, 2군 기록)}과 지난 날수."""
        rows = self._db.execute(
            "SELECT player_id, first, farm FROM history WHERE save_key = ? AND game_date = ?", (snap.save_key, day))
        return ({id: (first, farm) for id, first, farm in rows},
                (snap.date - datetime.date.fromisoformat(day)).days)

    @staticmethod
    def _change(now: Line | None, before: str | None) -> Line | None:
        if not now:
            return None
        cls = PitchingLine if isinstance(now, PitchingLine) else BattingLine
        values = json.loads(before) if before else {}
        if not values.keys() <= asdict(now).keys():  # 투수와 타자가 바뀐 선수
            return None
        change = now - cls(**values)
        return change if min(astuple(change)) >= 0 else None

    def demoted_days(self, snap: Snapshot) -> dict[int, int]:
        """지금 2군인 선수가 1군에서 내려온 것으로 처음 저장된 뒤 지난 날수."""
        rows = self._db.execute(
            "WITH last AS MATERIALIZED (SELECT player_id, MAX(game_date) AS day FROM history WHERE save_key = :save"
            " AND game_date <= :day AND on_first = 1 AND rival IS NOT 1 GROUP BY player_id)"
            " SELECT h.player_id, MIN(h.game_date) FROM history h CROSS JOIN last ON last.player_id = h.player_id"
            " WHERE h.save_key = :save AND h.game_date <= :day AND h.game_date > last.day AND h.rival IS NOT 1"
            " GROUP BY h.player_id",
            {"save": snap.save_key, "day": snap.date.isoformat()})
        farm = {p.id for p in snap.players if not p.on_first_team}
        return {id: (snap.date - datetime.date.fromisoformat(day)).days for id, day in rows if id in farm}

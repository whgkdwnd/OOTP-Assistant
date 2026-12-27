"""날짜별 누적 성적을 저장하고, 그 차이로 최근 성적을 계산한다."""
import datetime
import json
import sqlite3
from dataclasses import asdict, astuple, dataclass
from pathlib import Path

from .models import BattingLine, Line, PitchingLine, Player, Snapshot


@dataclass(frozen=True)
class Recent:
    line: Line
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

    def record(self, snap: Snapshot) -> None:
        """오늘 상태를 저장한다. 이전 세이브를 불러온 경우 그 뒤의 기록은 버린다."""
        day = snap.date.isoformat()
        with self._db:
            self._db.execute("DELETE FROM history WHERE save_key = ? AND game_date >= ?", (snap.save_key, day))
            self._db.executemany("INSERT INTO history VALUES (?, ?, ?, ?, ?, ?)", [
                (snap.save_key, day, p.id, p.on_first_team, _dump(p.first), _dump(p.farm)) for p in snap.players])

    def last_date(self, save_key: str) -> datetime.date | None:
        day = self._db.execute("SELECT MAX(game_date) FROM history WHERE save_key = ?", (save_key,)).fetchone()[0]
        return datetime.date.fromisoformat(day) if day else None

    def _baseline(self, snap: Snapshot, days: int) -> str | None:
        """days일 전 이전의 가장 늦은 날짜. 없으면 올해 가장 오래된 날짜."""
        cutoff = (snap.date - datetime.timedelta(days=days)).isoformat()
        scope = (snap.save_key, f"{snap.date.year}-01-01")
        query = "SELECT {} FROM history WHERE save_key = ? AND game_date >= ? AND game_date {} ?"
        latest = self._db.execute(query.format("MAX(game_date)", "<="), (*scope, cutoff)).fetchone()[0]
        return latest or self._db.execute(
            query.format("MIN(game_date)", "<"), (*scope, snap.date.isoformat())).fetchone()[0]

    def recent(self, snap: Snapshot, days: int = 14) -> dict[int, Recent]:
        day = self._baseline(snap, days)
        if not day:
            return {}
        old = {id: (first, farm) for id, first, farm in self._db.execute(
            "SELECT player_id, first, farm FROM history WHERE save_key = ? AND game_date = ?", (snap.save_key, day))}
        span = (snap.date - datetime.date.fromisoformat(day)).days
        out = {}
        for p in snap.players:
            line = self._change(p, old[p.id]) if p.id in old else None
            if line:
                out[p.id] = Recent(line, span)
        return out

    @staticmethod
    def _change(p: Player, old: tuple[str | None, str | None]) -> Line | None:
        now, before = (p.first, old[0]) if p.on_first_team else (p.farm, old[1])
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
            "SELECT player_id, MIN(game_date) FROM history h WHERE save_key = :save AND game_date <= :day"
            " AND game_date > (SELECT MAX(game_date) FROM history WHERE save_key = :save AND game_date <= :day"
            " AND player_id = h.player_id AND on_first = 1) GROUP BY player_id",
            {"save": snap.save_key, "day": snap.date.isoformat()})
        farm = {p.id for p in snap.players if not p.on_first_team}
        return {id: (snap.date - datetime.date.fromisoformat(day)).days for id, day in rows if id in farm}

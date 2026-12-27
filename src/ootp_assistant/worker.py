"""게임을 주기적으로 읽어 추천까지 계산한다. Qt를 모른다."""
import logging
import sqlite3
import struct
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from .config import Rules
from .game.memory import Memory
from .game.reader import UNKNOWN_SAVE, GameError, read_date, read_snapshot
from .models import Snapshot
from .recommend import Report, recommend
from .store import Recent, Store

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Result:
    snap: Snapshot
    report: Report
    recents: dict[int, Recent]
    demoted: dict[int, int]
    needs_name: bool  # 세이브를 구분할 수 없어 이름을 물어야 한다


class Poller:
    def __init__(self, open_game: Callable[[], tuple[Memory, int, int]], store: Store, rules: Rules,
                 wait: Callable[[float], None] = time.sleep):
        self._open, self._store, self._rules, self._wait = open_game, store, rules, wait
        self._link: tuple[Memory, int, int] | None = None
        self._shown = None  # 마지막으로 결과를 낸 날짜
        self._name = ""
        self._named_at: tuple | None = None  # 이름을 확인했을 때의 (팀, 날짜)

    @property
    def pid(self) -> int:
        link = self._link
        return link[2] if link else 0

    def name_save(self, name: str) -> None:
        self._name, self._named_at = name.strip(), None

    def _drop(self) -> None:
        if self._link:
            self._link[0].close()
        self._link, self._shown = None, None
        self._name, self._named_at = "", None

    def poll(self, force: bool = False) -> Result | GameError | None:
        for attempt in (1, 2):
            try:
                return self._poll(force)
            except (struct.error, ValueError, OverflowError):  # 읽는 도중 게임이 값을 바꿈
                log.exception("읽기 실패")
                error = GameError("busy", "게임이 데이터를 바꾸는 중입니다. 잠시 후 다시 읽습니다.")
            except GameError as e:
                error = e
            if error.kind != "busy":
                break
            if attempt == 1:
                self._wait(0.3)
        if error.kind == "not_running":
            self._drop()
        self._shown = None
        return error

    def _poll(self, force: bool) -> Result | None:
        if self._link and not self._link[0].alive():
            self._drop()
        if not self._link:
            self._link = self._open()
        mem, base, _ = self._link
        if not force and self._shown and read_date(mem, base) == self._shown:
            return None
        snap = self._identify(read_snapshot(mem, base))
        known = snap.save_key != UNKNOWN_SAVE
        recents, demoted = self._history(snap) if known else ({}, {})
        # 개수 제한은 화면에서 포지션을 고른 뒤에 적용한다
        report = recommend(snap, recents, replace(self._rules, max_swaps=len(snap.players)))
        self._shown = snap.date
        return Result(snap, report, recents, demoted, needs_name=not known)

    def _identify(self, snap: Snapshot) -> Snapshot:
        if snap.save_key != UNKNOWN_SAVE or not self._name:
            return snap
        if self._named_at and (self._named_at[0] != snap.team_id or snap.date < self._named_at[1]):
            self._name, self._named_at = "", None  # 다른 세이브일 수 있으니 다시 묻는다
            return snap
        self._named_at = (snap.team_id, snap.date)
        return replace(snap, save_key=f"이름:{self._name}")

    def _history(self, snap: Snapshot) -> tuple[dict[int, Recent], dict[int, int]]:
        try:
            self._store.record(snap)
            return self._store.recent(snap, self._rules.recent_days), self._store.demoted_days(snap)
        except sqlite3.Error:
            log.exception("기록 저장 실패")
            return {}, {}

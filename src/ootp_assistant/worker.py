"""게임을 주기적으로 읽어 추천까지 계산한다. Qt를 모른다."""
import logging
import sqlite3
import struct
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from .config import Rules
from .diagnose import Diagnosis, diagnose
from .game.memory import Memory
from .game.probe import probe_text
from .game.reader import UNKNOWN_SAVE, GameError, database, read_date, read_snapshot
from .models import Snapshot
from .recommend import Report, recommend
from .store import LeagueRecent, Recent, Store

NAMED = "이름:"  # 사용자가 이름을 정한 세이브의 save_key 앞부분
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Result:
    snap: Snapshot
    report: Report
    recents: dict[int, Recent]
    demoted: dict[int, int]
    needs_name: bool  # 세이브를 구분할 수 없어 이름을 물어야 한다
    name_note: str = ""  # 이름을 한 번 더 확인해야 하는 이유
    diagnosis: Diagnosis = Diagnosis()


class Poller:
    def __init__(self, open_game: Callable[[], tuple[Memory, int, int]], store: Store, rules: Rules,
                 wait: Callable[[float], None] = time.sleep):
        self._open, self._store, self._rules, self._wait = open_game, store, rules, wait
        self._link: tuple[Memory, int, int] | None = None
        self._blocked_pid = 0  # 찾았지만 권한이 없어 읽지 못한 게임
        self._database = 0
        self._shown = None  # 마지막으로 결과를 낸 날짜
        self._forget_name()

    @property
    def pid(self) -> int:
        link = self._link
        return link[2] if link else self._blocked_pid

    def probe(self) -> str:
        """새로 읽을 값을 게임 화면과 비교하기 위한 글. 읽지 못하면 이유를 돌려준다."""
        try:
            if not self._link:
                self._link = self._open()
            return probe_text(*self._link[:2])
        except GameError as e:
            return e.message
        except (struct.error, ValueError, OverflowError, StopIteration):
            log.exception("읽기 확인 실패")
            return "읽는 중 오류가 났습니다. 잠시 후 다시 해주세요."

    def name_save(self, name: str) -> None:
        """세이브 이름을 정한다. 빈 이름이면 다시 묻는다."""
        name = name.strip()
        approved = bool(name) and name == self._pending  # 경고를 보고도 같은 이름을 골랐다
        self._forget_name()
        self._name, self._approved = name, approved

    def _forget_name(self) -> None:
        self._name, self._pending, self._note, self._approved = "", "", "", False
        self._named_at: tuple | None = None  # 이름을 확인했을 때의 (팀, 날짜)

    def _drop(self) -> None:
        if self._link:
            self._link[0].close()
        self._link, self._shown, self._database = None, None, 0
        self._forget_name()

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
        elif error.kind in ("no_save", "not_kbo"):
            self._forget_name()  # 다른 세이브를 여는 중일 수 있다
        self._blocked_pid = error.pid
        self._shown = None
        return error

    def _poll(self, force: bool) -> Result | None:
        if self._link and not self._link[0].alive():
            self._drop()
        if not self._link:
            self._link = self._open()
        mem, base, _ = self._link
        address = database(mem, base)
        if address != self._database:
            if self._database:
                self._forget_name()
            self._database, self._shown = address, None
        if not force and self._shown and read_date(mem, base) == self._shown:
            return None
        snap = self._identify(read_snapshot(mem, base))
        known = snap.save_key != UNKNOWN_SAVE
        recents, demoted, league = self._history(snap) if known else ({}, {}, None)
        # 개수 제한은 화면에서 포지션을 고른 뒤에 적용한다
        report = recommend(snap, recents, replace(self._rules, max_swaps=len(snap.players)))
        self._shown = snap.date
        return Result(snap, report, recents, demoted, needs_name=not known, name_note="" if known else self._note,
                      diagnosis=diagnose(snap, league, self._rules))

    def _identify(self, snap: Snapshot) -> Snapshot:
        if snap.save_key != UNKNOWN_SAVE or not self._name:
            return snap
        if self._named_at and (self._named_at[0] != snap.team_id or snap.date < self._named_at[1]):
            self._forget_name()  # 다른 세이브일 수 있으니 다시 묻는다
            return snap
        key = NAMED + self._name
        if not self._named_at and not self._approved and (last := self._last_date(key)) and last > snap.date:
            # 그대로 저장하면 뒤의 기록이 지워지므로 한 번 더 확인받는다
            name = self._name
            self._forget_name()
            self._pending = name
            self._note = (f"'{name}'의 마지막 기록은 {last}로, 지금 날짜보다 뒤입니다. 이전 세이브를 불러온 것이 맞으면 "
                          "확인을 한 번 더 누르세요. 지금 날짜 이후의 기록은 지워집니다. 다른 세이브라면 이름을 바꿔주세요.")
            return snap
        self._named_at = (snap.team_id, snap.date)
        return replace(snap, save_key=key)

    def _last_date(self, key: str):
        try:
            return self._store.last_date(key)
        except sqlite3.Error:
            log.exception("기록 읽기 실패")
            return None

    def _history(self, snap: Snapshot) -> tuple[dict[int, Recent], dict[int, int], LeagueRecent | None]:
        try:
            days = self._rules.recent_days
            self._store.record(snap, max(self._rules.keep_days, days + 1))
            return self._store.recent(snap, days), self._store.demoted_days(snap), self._store.league_recent(snap, days)
        except sqlite3.Error:
            log.exception("기록 저장 실패")
            return {}, {}, None

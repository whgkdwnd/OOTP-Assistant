"""새로 읽을 값의 위치가 맞는지 사람이 게임 화면과 비교할 수 있게 글로 적는다. 앱의 계산에는 쓰지 않는다."""
import struct

from ..models import Player
from . import layout as L
from .memory import Memory
from .reader import MAX_PLAYERS, MAX_STATS, MAX_TEAMS, database, read_snapshot

HANDS = {1: "우", 2: "좌", 3: "양"}
NONE = "–"


def _report(mem: Memory, head: int, player: int) -> bytes | None:
    """std::map에서 선수의 스카우트 보고서를 찾는다."""
    node = mem.number(head + 8, "Q")  # 머리 노드의 부모가 뿌리다
    for _ in range(64):  # 구조가 다르면 끝없이 돌지 않게 한다
        raw = mem.read(node, 0x30)
        if not raw or raw[0x19]:
            return None
        key, value = struct.unpack_from("<I", raw, 0x20)[0], struct.unpack_from("<Q", raw, 0x28)[0]
        if key == player:
            report = mem.read(value, L.REPORT_BYTES)
            return report if report and struct.unpack_from("<I", report, L.REPORT_PLAYER)[0] == player else None
        node = struct.unpack_from("<Q", raw, 0 if player < key else 0x10)[0]
    return None


def _hand(value: int) -> str:
    return HANDS.get(value, f"?{value}")


def _batting(mem: Memory, player: bytes, year: int) -> str:
    rows = []
    for ptr in mem.pointers(player[L.PLAYER_BATTING:L.PLAYER_BATTING + 16], MAX_STATS):
        raw = mem.read(ptr, L.STAT_BYTES)
        if raw and struct.unpack_from("<h", raw, L.STAT_YEAR)[0] == year:
            rows.append(raw)
    if not rows:
        return "올해 타격 기록 없음"

    def number(raw: bytes, at: int, fmt: str = "H") -> int:
        return struct.unpack_from("<" + fmt, raw, at)[0]

    main = max((r for r in rows if r[L.STAT_SPLIT] == L.REGULAR_SEASON), default=rows[0],
               key=lambda r: number(r, L.BATTING["pa"][0]))
    unknown = " ".join(f"{at:X}={number(main, at, fmt)}" for at, fmt in L.BAT_UNKNOWN.items())
    splits = " ".join(f"{r[L.STAT_SPLIT]}:{number(r, L.BATTING['pa'][0])}" for r in rows)
    return (f"경기 {number(main, L.BAT_GAMES)} | 타석 수 {number(main, L.BATTING['pa'][0])} | 득점 {number(main, L.BAT_RUNS)}"
            f" | 도루 {number(main, L.BAT_SB)} | 도루실패 {main[L.BAT_CS]} | 고의사구 {main[L.BAT_IBB]}"
            f" | 미확인 {unknown} | 구분별 타석 {splits}")


def _fielding(mem: Memory, player: bytes, year: int) -> str:
    rows = []
    for ptr in mem.pointers(player[L.PLAYER_FIELDING:L.PLAYER_FIELDING + 16], MAX_STATS):
        raw = mem.read(ptr, L.FIELD_BYTES)
        if raw and struct.unpack_from("<h", raw, L.STAT_YEAR)[0] == year:
            games, starts = (struct.unpack_from("<H", raw, at)[0] for at in (L.FIELD_GAMES, L.FIELD_STARTS))
            rows.append(f"{raw[L.FIELD_POSITION]}번 {games}/{starts}(구분 {raw[L.FIELD_SPLIT]})")
    return " ".join(rows) or NONE


def _describe(mem: Memory, raw: bytes, name: str, report: bytes | None, year: int) -> str:
    position = raw[L.PLAYER_POSITION]
    hands = f"{name} | 포지션 {position} | 타석 {_hand(raw[L.PLAYER_BATS])} | 던지는 손 {_hand(raw[L.PLAYER_BATS + 1])}"
    if position == 1:
        return hands

    def values(at: int, count: int, fmt: str = "B") -> str:
        return "/".join(map(str, struct.unpack_from(f"<{count}{fmt}", report, at))) if report else NONE

    return (f"{hands} | 타격 {values(L.REPORT_BATTING, 6, 'H')} | 주루 {values(L.REPORT_RUNNING, 4)}"
            f" | 수비 {values(L.REPORT_FIELDING, 10)} | 포지션별 {values(L.REPORT_BY_POSITION + 2, 9)}"
            f" | {_batting(mem, raw, year)} | 수비 출장(경기/선발) {_fielding(mem, raw, year)}")


def probe_text(mem: Memory, base: int) -> str:
    snap = read_snapshot(mem, base)
    db, year = database(mem, base), snap.date.year
    team = next(t for t in mem.vector(db + L.DB_TEAMS, MAX_TEAMS) if mem.number(t + L.TEAM_ID, "I") == snap.team_id)
    head = mem.number(team + L.TEAM_SCOUT_REPORTS, "Q")
    ours = [p for p in snap.players if p.on_first_team and p.active]
    rivals = sorted((p for p in snap.rivals if p.on_first_team and p.position != 1),
                    key=lambda p: -(p.first.pa if p.first else 0))
    where = {mem.number(ptr + L.PLAYER_ID, "I"): ptr for ptr in mem.vector(db + L.DB_PLAYERS, MAX_PLAYERS)}

    def describe(players: list[Player]) -> list[str]:
        out = []
        for p in players:
            raw = mem.read(where.get(p.id, 0), L.PLAYER_FIELDING + 16)
            if raw:
                out.append(_describe(mem, raw, p.name, _report(mem, head, p.id), year))
        return out

    scouted = sum(_report(mem, head, p.id) is not None for p in rivals)
    return "\n".join([
        f"OOTP Assistant 읽기 확인 · {snap.team_name} · {snap.date}",
        "타격: 컨택/파워/갭/선구안/삼진 회피/BABIP, 주루: 스피드/도루 능력/도루 시도/주루",
        "수비: 내야 범위·실책·어깨·병살, 외야 범위·실책·어깨, 포수 어깨·블로킹·프레이밍",
        "", "[타자]", *describe([p for p in ours if p.position != 1]),
        "", "[투수]", *describe([p for p in ours if p.position == 1]),
        "", "[상대 타자]", f"상대 구단 타자 {len(rivals)}명 중 보고서 {scouted}명", *describe(rivals[:3]), ""])

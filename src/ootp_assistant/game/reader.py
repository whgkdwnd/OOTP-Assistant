"""게임 메모리에서 내 구단의 Snapshot을 만들고, 이상한 값이면 거부한다."""
import datetime
import re
import struct

from ..models import BattingLine, LeagueTotals, Line, PitchingLine, PitchTools, Player, Snapshot, Tools
from . import layout as L
from .memory import HIGH, LOW, Memory

MAX_PLAYERS, MAX_TEAMS, MAX_LEAGUES, MAX_STATS = 500_000, 25_000, 250, 400
ACTIVE_RANGE = range(20, 36)
MAX_UNNAMED = 0.10
UNKNOWN_SAVE = "unknown"
HANDS = {1: "R", 2: "L", 3: "S"}
LAYOUT_MESSAGE = "게임 데이터를 올바르게 읽지 못했습니다. 게임 패치로 읽기 위치가 바뀌었을 수 있습니다."


class GameError(Exception):
    """kind: not_running | no_save | no_access | not_kbo | layout | roster | busy"""

    def __init__(self, kind: str, message: str, pid: int = 0):
        super().__init__(message)
        self.pid = pid  # 게임은 찾았지만 읽지 못할 때도 단축키가 동작하도록 남긴다
        self.kind = kind
        self.message = message


def _date(mem: Memory, db: int) -> datetime.date | None:
    raw = mem.read(mem.number(db + L.DB_WORLD, "Q") + L.WORLD_DATE, 4)
    if not raw:
        return None
    year, day, month = struct.unpack("<HBB", raw)
    try:
        return datetime.date(year, month, day) if 1850 <= year <= 2200 else None
    except ValueError:
        return None


def _is_database(mem: Memory, db: int) -> bool:
    head = mem.read(db, L.DB_WORLD + 8)
    if not head:
        return False
    players = struct.unpack_from("<i", head, L.DB_PLAYERS + 12)[0]
    teams = struct.unpack_from("<i", head, L.DB_TEAMS + 12)[0]
    if not (10 <= players <= MAX_PLAYERS and 2 <= teams <= MAX_TEAMS) or not _date(mem, db):
        return False
    good = [t for t in mem.vector(db + L.DB_TEAMS, MAX_TEAMS)[:20]
            if 0 < mem.number(t + L.TEAM_ID, "I") < 200_000 and 0 < mem.number(t + L.TEAM_LEAGUE, "I") < 200_000]
    return len(good) >= 2 and any(mem.string(t + L.TEAM_CITY) for t in good)


def _scan(mem: Memory, base: int) -> int | None:
    """실행 파일의 쓰기 가능한 데이터 영역에서 게임 DB를 가리키는 포인터의 위치를 찾는다."""
    if mem.read(base, 2) != b"MZ":
        return None
    pe = base + mem.number(base + 0x3C, "I")
    table = pe + 24 + mem.number(pe + 20, "H")
    seen = set()
    for i in range(mem.number(pe + 6, "H")):
        size, offset = mem.number(table + i * 40 + 8, "I"), mem.number(table + i * 40 + 12, "I")
        flags = mem.number(table + i * 40 + 36, "I")
        writable, executable = flags & 0x80000000, flags & 0x20000000
        if not writable or executable or size > 64 << 20:
            continue
        for at in range(0, size, 4096):
            raw = mem.read(base + offset + at, min(4096, size - at)) or b""
            for i_ptr, (ptr,) in enumerate(struct.iter_unpack("<Q", raw[:len(raw) // 8 * 8])):
                if LOW <= ptr <= HIGH and ptr % 8 == 0 and ptr not in seen:
                    seen.add(ptr)
                    if _is_database(mem, ptr):
                        return base + offset + at + i_ptr * 8
    return None


def database(mem: Memory, base: int) -> int:
    """지금 열린 세이브의 게임 DB 주소. 세이브를 바꾸면 달라질 수 있어 포인터를 매번 다시 읽는다."""
    if not mem.alive():
        raise GameError("not_running", "OOTP 27이 실행 중이 아닙니다.")
    slot = mem.slots.get(base)
    if slot and _is_database(mem, known := mem.number(slot, "Q")):
        return known
    slot = _scan(mem, base)
    if not slot:
        raise GameError("no_save", "열려 있는 세이브를 찾지 못했습니다. 게임에서 KBO 세이브를 열어주세요.")
    mem.slots[base] = slot
    return mem.number(slot, "Q")


def read_date(mem: Memory, base: int) -> datetime.date:
    date = _date(mem, database(mem, base))
    if not date:
        raise GameError("busy", "게임이 데이터를 바꾸는 중입니다.")
    return date


def _season(mem: Memory, player: bytes, where: int, fields: dict, year: int,
            split: int = L.REGULAR_SEASON) -> dict[int, dict[str, int]]:
    """{리그 ID: 올해 정규시즌 합계}. 팀별 행이 있으면 중복되는 합산 행(team 0)은 뺀다."""
    leagues: dict[int, list] = {}
    for ptr in mem.pointers(player[where:where + 16], MAX_STATS):
        raw = mem.read(ptr, L.STAT_BYTES)
        if not raw or struct.unpack_from("<h", raw, L.STAT_YEAR)[0] != year or raw[L.STAT_SPLIT] != split:
            continue
        team, league = (struct.unpack_from("<I", raw, at)[0] for at in (L.STAT_TEAM, L.STAT_LEAGUE))
        row = {k: struct.unpack_from("<" + fmt, raw, at)[0] for k, (at, fmt) in fields.items()}
        leagues.setdefault(league, []).append((team, row))
    out = {}
    for league, rows in leagues.items():
        use = [row for team, row in rows if team] or [row for _, row in rows]
        out[league] = {k: sum(row[k] for row in use) for k in fields}
    return out


def _lines(mem: Memory, player: bytes, year: int) -> dict[int, Line]:
    if player[L.PLAYER_POSITION] == 1:
        rows = _season(mem, player, L.PLAYER_PITCHING, L.PITCHING, year)
        return {lg: PitchingLine(outs=r["ip"] * 3 + r["third"], er=r["er"], ha=r["ha"], bb=r["bb"],
                                 k=r["k"], g=r["g"], gs=r["gs"]) for lg, r in rows.items()}
    return {lg: BattingLine(**r) for lg, r in _season(mem, player, L.PLAYER_BATTING, L.BATTING, year).items()}


def _starts(mem: Memory, player: bytes, year: int, league: int) -> tuple[tuple[int, int], ...]:
    """올해 이 리그에서 포지션별로 선발 출장한 경기 수."""
    found: dict[int, int] = {}
    for ptr in mem.pointers(player[L.PLAYER_FIELDING:L.PLAYER_FIELDING + 16], MAX_STATS):
        raw = mem.read(ptr, L.FIELD_BYTES)
        if not raw or struct.unpack_from("<h", raw, L.STAT_YEAR)[0] != year:
            continue
        team, where = struct.unpack_from("<II", raw, L.FIELD_TEAM)
        starts = struct.unpack_from("<H", raw, L.FIELD_STARTS)[0]
        if team and where == league and starts:
            position = raw[L.FIELD_POSITION]
            found[position] = found.get(position, 0) + starts
    return tuple(sorted(found.items()))


def scout_report(mem: Memory, head: int, player: int) -> bytes | None:
    """우리 구단의 스카우트 보고서 목록(std::map)에서 선수를 찾는다."""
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


def _tools(report: bytes | None, hitter: bool) -> Tools | PitchTools | None:
    if not report:
        return None
    if not hitter:
        stuff, control, home_runs, babip = struct.unpack_from("<4H", report, L.REPORT_PITCHING)
        stamina, velocity = report[L.REPORT_STAMINA:L.REPORT_STAMINA + 2]
        return PitchTools(stuff, (home_runs + babip) / 2, control, stamina, velocity) if stuff else None
    contact, power = struct.unpack_from("<2H", report, L.REPORT_BATTING)
    f = report[L.REPORT_FIELDING:L.REPORT_FIELDING + 10]
    if not contact:
        return None
    return Tools(contact, power, report[L.REPORT_RUNNING], (f[0] + f[1] + f[3]) / 3, f[2], (f[4] + f[5]) / 2, f[6],
                 (f[8] + f[9]) / 2, f[7])


def _name(mem: Memory, player: bytes) -> str:
    def part(at):
        ptr = struct.unpack_from("<Q", player, at)[0]
        return mem.text(mem.number(ptr + L.NAME_LOCAL, "Q")) or mem.text(mem.number(ptr + L.NAME_ENGLISH, "Q"))

    last, first = part(L.PLAYER_LAST_NAME), part(L.PLAYER_FIRST_NAME)
    return (last + first if len(last) == 1 else f"{last} {first}").strip()


# 드라이브나 네트워크 경로, 또는 saved_games 아래의 .lg 폴더만 세이브로 본다.
_SAVE_PATH = re.compile(r"((?:[a-z]:[\\/]|\\\\|(?:.*[\\/])?saved_games[\\/]).*?[^\\/]\.lg)(?=[\\/]|$)", re.IGNORECASE)


def _lg_path(text: str) -> str:
    match = _SAVE_PATH.match(text)
    return match[1] if match and "://" not in text else ""


def _save_key(mem: Memory, db: int, league: int) -> str:
    """세이브 경로. 하나로 확정할 수 없으면 "unknown"."""
    for addr in (db + L.DB_SAVE_PATH, league + L.LEAGUE_STATS_PATH):
        if path := _lg_path(mem.string(addr, 512)):
            return path
    found: dict[str, str] = {}
    for start, size in ((db, L.DB_BYTES), (mem.number(db + L.DB_WORLD, "Q"), L.WORLD_BYTES)):
        for at in range(0, size, 0x100):
            raw = mem.read(start + at, 0x100) or b""
            for (ptr,) in struct.iter_unpack("<Q", raw):
                if LOW <= ptr <= HIGH and (path := _lg_path(mem.text(ptr, 512))):
                    name = path.replace("/", "\\").rsplit("\\", 1)[-1].lower()
                    found[name] = max(found.get(name, ""), path, key=len)
    return next(iter(found.values())) if len(found) == 1 else UNKNOWN_SAVE


def _possible(line: Line | None) -> bool:
    if isinstance(line, BattingLine):
        return line.h <= line.ab <= line.pa and line.d + line.t + line.hr <= line.h
    return line is None or line.gs <= line.g


def _plausible(players: list[Player]) -> bool:
    return (sum(not p.name for p in players) <= MAX_UNNAMED * len(players)
            and all(_possible(p.first) and _possible(p.farm) for p in players))


def _check(players: list[Player]) -> None:
    active = sum(p.on_first_team and p.active for p in players)
    if not _plausible(players):
        raise GameError("layout", LAYOUT_MESSAGE)
    if active not in ACTIVE_RANGE:
        raise GameError("roster", f"1군 활성 인원이 {active}명으로 읽혀 추천하지 않습니다. "
                                  "비시즌이 아니라면 게임 패치로 읽기 위치가 바뀌었을 수 있습니다.")


def _total(cls, lines: list[Line]):
    total = cls()
    for line in lines:
        if isinstance(line, cls):
            total += line
    return total


def read_snapshot(mem: Memory, base: int) -> Snapshot:
    date = read_date(mem, base)
    db = database(mem, base)

    leagues = {mem.number(p + L.LEAGUE_ID, "I"): p
               for p in mem.vector(mem.number(db + L.DB_WORLD, "Q") + L.WORLD_LEAGUES, MAX_LEAGUES)}
    kbo = {id for id, p in leagues.items() if mem.string(p + L.LEAGUE_ABBR).upper() == "KBO"}
    teams = {mem.number(p + L.TEAM_ID, "I"): p for p in mem.vector(db + L.DB_TEAMS, MAX_TEAMS)
             if not mem.number(p + L.TEAM_DELETED, "B")}
    managed = [mem.number(p + L.MANAGER_TEAM, "I") or mem.number(p + L.MANAGER_TEAM_ALT, "I")
               for p in mem.vector(db + L.DB_MANAGERS, 64)]
    mine = next((t for t in managed if t in teams and mem.number(teams[t] + L.TEAM_LEAGUE, "I") in kbo), None)
    if mine is None:
        raise GameError("not_kbo", "KBO 세이브만 지원합니다. KBO 구단을 맡은 세이브를 열어주세요.")
    first_league = mem.number(teams[mine] + L.TEAM_LEAGUE, "I")
    parents = {t: mem.number(p + L.TEAM_PARENT, "I") for t, p in teams.items()}
    in_league = {t: mem.number(p + L.TEAM_LEAGUE, "I") for t, p in teams.items()}
    clubs = {t for t in teams if in_league[t] == first_league and not parents[t]} | {mine}
    club_of = {t: t if t in clubs else parents[t] for t in teams if t in clubs or parents[t] in clubs}
    farm_leagues = {c: {in_league[t] for t, club in club_of.items() if club == c} - {first_league} for c in clubs}

    reports = mem.number(teams[mine] + L.TEAM_SCOUT_REPORTS, "Q")
    players: list[Player] = []
    rivals: list[Player] = []
    first_lines: list[Line] = []
    farm_lines: list[Line] = []
    for ptr in mem.vector(db + L.DB_PLAYERS, MAX_PLAYERS):
        raw = mem.read(ptr, L.PLAYER_BYTES)
        if not raw or raw[L.PLAYER_RETIRED]:
            continue
        lines = _lines(mem, raw, date.year)
        first = lines.get(first_league)
        farm = next((lines[lg] for lg in farm_leagues[mine] if lg in lines), None)
        first_lines += [first] if first else []
        farm_lines += [farm] if farm else []
        team = struct.unpack_from("<I", raw, L.PLAYER_TEAM)[0]
        club = club_of.get(team)
        if club:
            if club != mine:
                farm = next((lines[lg] for lg in farm_leagues[club] if lg in lines), None)
            id, hitter = struct.unpack_from("<I", raw, L.PLAYER_ID)[0], raw[L.PLAYER_POSITION] != 1

            def split(which: int) -> BattingLine | None:
                rows = _season(mem, raw, L.PLAYER_BATTING, L.BATTING, date.year, which) if hitter and first else {}
                return BattingLine(**rows[first_league]) if first_league in rows else None

            (players if club == mine else rivals).append(Player(
                id=id, name=_name(mem, raw),
                age=struct.unpack_from("<H", raw, L.PLAYER_AGE)[0], position=raw[L.PLAYER_POSITION],
                on_first_team=team == club, active=bool(raw[L.PLAYER_ACTIVE]),
                injured=bool(raw[L.PLAYER_INJURED_LIST]), first=first, farm=farm,
                club_id=club, bats=HANDS.get(raw[L.PLAYER_BATS], ""), vs_left=split(L.VS_LEFT),
                vs_right=split(L.VS_RIGHT), starts=_starts(mem, raw, date.year, first_league) if hitter else (),
                tools=_tools(scout_report(mem, reports, id), hitter)))

    if read_date(mem, base) != date:
        raise GameError("busy", "게임이 날짜를 진행하는 중입니다.")
    _check(players)
    rivals_ok = _plausible(rivals)  # 이상하면 팀 진단만 끄고 엔트리 점검은 계속한다
    staffed = {p.club_id for p in players + rivals} if rivals_ok else set()  # 선수가 없는 올스타팀 등은 뺀다
    name = f"{mem.string(teams[mine] + L.TEAM_CITY)} {mem.string(teams[mine] + L.TEAM_NICKNAME)}".strip()
    return Snapshot(
        save_key=_save_key(mem, db, leagues[first_league]), date=date, team_id=mine, team_name=name,
        players=tuple(players),
        first_league=LeagueTotals(_total(BattingLine, first_lines), _total(PitchingLine, first_lines)),
        farm_league=LeagueTotals(_total(BattingLine, farm_lines), _total(PitchingLine, farm_lines)),
        rivals=tuple(rivals) if rivals_ok else (), rivals_ok=rivals_ok,
        clubs=tuple((t, mem.string(teams[t] + L.TEAM_CITY)) for t in sorted(staffed)))

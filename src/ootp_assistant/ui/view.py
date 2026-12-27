"""추천 결과를 화면 문구로 바꾼다. Qt를 모른다."""
from dataclasses import dataclass

from ..config import Rules
from ..diagnose import CLUBS, SLUMP, Diagnosis, Market, Ranked, Standing, Target, Weakness
from ..models import Line, PitchingLine, Player, Snapshot
from ..recommend import Report, Swap, role, season_line, trend
from ..store import Recent

GROUPS = {
    "전체": None, "선발": {"SP"}, "불펜": {"RP"}, "포수": {"C"},
    "내야": {"1B", "2B", "3B", "SS"}, "외야": {"LF", "CF", "RF"},
}
POSITION_NAMES = {"SP": "선발", "RP": "불펜", "C": "포수", "1B": "1루", "2B": "2루", "3B": "3루", "SS": "유격",
                  "LF": "좌익", "CF": "중견", "RF": "우익", "DH": "지명"}
MAX_WATCH = 5
NONE = "–"


@dataclass(frozen=True)
class Side:
    """교체 후보 한 명."""
    name: str
    origin: str  # 예: 2군 유격수
    amount: str
    season: str
    recent: str
    adjusted: str


@dataclass(frozen=True)
class SwapCard:
    key: tuple[int, int]
    position: str
    stat: str  # OPS 또는 ERA
    unit: str  # 타석 또는 이닝
    down: Side
    up: Side
    gap: str
    check: bool  # 주 포지션이 달라 확인이 필요하다
    notes: tuple[str, ...]


@dataclass(frozen=True)
class PlayerLine:
    position: str
    name: str
    amount: str
    season: str
    recent: str = NONE
    note: str = ""
    club: str = ""  # 상대 구단 선수일 때만


@dataclass(frozen=True)
class View:
    days: int  # 최근 성적의 실제 기간. 0이면 수집 중
    now: tuple[SwapCard, ...]
    later: tuple[SwapCard, ...]  # 기록이 적어 아직 믿기 어려운 추천
    cautions: tuple[PlayerLine, ...]
    watch: tuple[PlayerLine, ...]
    empty: str


@dataclass(frozen=True)
class OurPlayer:
    """그 포지션의 우리 1군 선수."""
    id: int
    name: str
    regular: bool
    injured: bool
    amount: str
    season: str


@dataclass(frozen=True)
class PositionRow:
    role: str
    tag: str  # 약점 종류, 강점 또는 빈칸
    rank: str  # 최근 순위. 수집 중이면 시즌 순위
    season_rank: str
    fill: float  # 막대 길이 0~1
    summary: str
    groups: tuple[tuple[str, tuple[PlayerLine, ...]], ...]  # (묶음 이름, 보강 후보)
    none: str  # 후보가 없는 이유
    code: str = ""  # 영문 포지션
    regular: str = ""  # 주전 이름. 투수는 인원수
    players: tuple[OurPlayer, ...] = ()
    base: int | None = None  # 후보와 비교하는 선수


@dataclass(frozen=True)
class DiagnosisView:
    days: int
    rows: tuple[PositionRow, ...]  # 약점부터 강점 순
    empty: str


def _position(p: Player) -> str:
    return POSITION_NAMES.get(role(p), "?")


def _full_position(p: Player) -> str:
    name = _position(p)
    return name + {"지명": "타자"}.get(name, "" if name in ("선발", "불펜", "포수", "?") else "수")


def _stat(line: Line) -> str:
    return "ERA" if isinstance(line, PitchingLine) else "OPS"


def _number(value: float | None, line: Line) -> str:
    if value is None:
        return NONE
    return f"{value:.2f}" if isinstance(line, PitchingLine) else f"{value:.3f}".removeprefix("0")


def _rate(line: Line) -> str:
    return _number(line.era if isinstance(line, PitchingLine) else line.ops, line)


def _unit(line: Line) -> str:
    return "이닝" if isinstance(line, PitchingLine) else "타석"


def _amount(line: Line) -> str:
    return f"{line.outs // 3}.{line.outs % 3}" if isinstance(line, PitchingLine) else str(line.pa)


def _recent(p: Player, recent: Recent | None, rules: Rules) -> str:
    if not recent:
        return NONE
    played = recent.line.g if isinstance(recent.line, PitchingLine) else recent.line.pa
    if not played:
        return "출전 없음"
    arrow = {1: " ▲", 0: "", -1: " ▼"}[trend(p, recent, rules)]
    return f"{_rate(recent.line)}{arrow}"


def build_view(snap: Snapshot, report: Report, recents: dict[int, Recent], demoted: dict[int, int],
               rules: Rules, group: str = "전체") -> View:
    roles = GROUPS[group]

    def shown(p: Player) -> bool:
        return roles is None or role(p) in roles

    def player(p: Player) -> PlayerLine:
        line = season_line(p)
        return PlayerLine(_position(p), p.name, _amount(line) + _unit(line), _rate(line),
                          _recent(p, recents.get(p.id), rules),
                          f"{demoted[p.id]}일 전 내려감" if p.id in demoted else "")

    def side(p: Player, score: float) -> Side:
        line = season_line(p)
        return Side(p.name, f"{'1군' if p.on_first_team else '2군'} {_full_position(p)}", _amount(line), _rate(line),
                    _recent(p, recents.get(p.id), rules), _number(score, line))

    def card(s: Swap) -> SwapCard:
        line = s.down.first
        notes = []
        if s.check_position:
            notes.append(f"{s.up.name}의 주 포지션은 {_full_position(s.up)}입니다. 수비가 되는지 확인하세요")
        if s.small_sample:
            notes.append("기록이 적어 아직 믿기 어렵습니다")
        if s.up.id in demoted:
            notes.append(f"{demoted[s.up.id]}일 전 2군으로 내려갔습니다")
        notes += [f"{p.name} {where} {_amount(other)}{_unit(other)} {_stat(other)} {_rate(other)}"
                  for p, where, other in ((s.down, "2군", s.down.farm), (s.up, "1군", s.up.first)) if other]
        gap = ("-" if s.down.position == 1 else "+") + _number(s.gap, line)
        return SwapCard((s.down.id, s.up.id), _position(s.down), _stat(line), _unit(line), side(s.down, s.down_score),
                        side(s.up, s.up_score), gap, s.check_position, tuple(notes))

    # 기록이 충분한 추천부터 채워, 표본이 적은 추천에 밀려 사라지지 않게 한다
    swaps = sorted((s for s in report.swaps if shown(s.down)), key=lambda s: s.small_sample)[:rules.max_swaps]
    now = tuple(card(s) for s in swaps if not s.small_sample)
    later = tuple(card(s) for s in swaps if s.small_sample)
    if now:
        empty = ""
    elif later:
        empty = "아직 확실한 교체는 없습니다. 아래 선수는 기록이 더 쌓이면 다시 보세요."
    else:
        empty = "지금 바꿀 만한 선수가 없습니다"
    return View(days=next((r.days for r in recents.values()), 0), now=now, later=later,
                cautions=tuple(player(p) for p in report.cautions if shown(p)),
                watch=tuple(player(p) for p in report.watch if shown(p))[:MAX_WATCH], empty=empty)


def _summary(recent: Standing | None, season: Standing | None) -> str:
    def rank(s: Standing) -> str:
        return f"{s.rank}위" if s.clubs >= CLUBS else f"{s.clubs}개 구단 중 {s.rank}위"

    return " · ".join(f"{name} {_stat(s.line)} {_rate(s.line)} {rank(s)}"
                      for name, s in (("최근", recent), ("시즌", season)) if s)


def _rank(s: Standing | None) -> str:
    if not s:
        return NONE
    return f"{s.rank}위" if s.clubs >= CLUBS else f"{s.rank}/{s.clubs}위"


def build_diagnosis(snap: Snapshot, diagnosis: Diagnosis, rules: Rules = Rules(),
                    bases: dict[str, int] | None = None) -> DiagnosisView:
    """bases: 사용자가 고른 {포지션: 비교 기준 선수 ID}. 고르지 않은 약점은 주전과 비교한다."""
    clubs, market = dict(snap.clubs), Market(snap, rules)

    def candidate(t: Target) -> PlayerLine:
        p, own, note = t.player, t.player.club_id == snap.team_id, ""
        if not own and p.on_first_team and t.peers >= 2:
            note = f"같은 자리에 좋은 선수 {t.peers}명"
        elif not own and t.blocked:
            note = "1군에 더 나은 선수 있음"
        line = season_line(p)
        return PlayerLine(_position(p), p.name,
                          _amount(line) + _unit(line), _rate(line), note=note,
                          club="" if own else clubs.get(p.club_id, "?"))

    def row(x: Weakness | Ranked, tag: str) -> PositionRow:
        ours = market.regulars(x.role)
        pitchers = x.role in ("SP", "RP")
        chosen = next((p for p in ours if p.id == (bases or {}).get(x.role)), None)
        base, groups = chosen, []
        if chosen:
            groups = list(zip(("우리 2군", "상대 1군", "상대 2군"), market.targets(x.role, chosen)))
            none = f"{chosen.name}보다 뚜렷하게 나은 선수가 없습니다"
        elif isinstance(x, Weakness):
            base = ours[0] if ours else None
            groups = [("우리 2군", x.own_farm)]
            if x.kind != SLUMP:
                groups += [("상대 1군", x.rival_first), ("상대 2군", x.rival_farm)]
            none = "기준을 넘는 선수가 없습니다" if x.has_regular else "비교할 우리 1군 선수가 없습니다"
        else:
            none = "약점이 아니라서 보강 후보를 찾지 않았습니다."
            if ours:
                none += " 위의 선수를 누르면 그 선수보다 나은 후보를 찾습니다."
        main = x.recent if diagnosis.days else x.season
        return PositionRow(
            POSITION_NAMES[x.role], tag, _rank(main), _rank(x.season) if diagnosis.days else "",
            (main.clubs + 1 - main.rank) / main.clubs if main else 0, _summary(x.recent, x.season),
            tuple((name, tuple(candidate(t) for t in found)) for name, found in groups), none, x.role,
            (f"{len(ours)}명" if pitchers else ours[0].name) if ours else NONE,
            tuple(OurPlayer(p.id, p.name, p is ours[0] and not pitchers, p.injured,
                            _amount(p.first) + _unit(p.first), _rate(p.first)) for p in ours),
            base.id if base else None)

    rows = [row(w, w.kind) for w in diagnosis.weaknesses]
    rows += [row(o, "") for o in diagnosis.others]
    rows += [row(s, "강점") for s in reversed(diagnosis.strengths)]
    if not snap.rivals_ok:
        empty = "다른 구단의 기록을 올바르게 읽지 못해 진단하지 않습니다"
    else:
        empty = "" if diagnosis.ranked else "순위를 매길 기록이 아직 부족합니다"
    return DiagnosisView(diagnosis.days, tuple(rows), empty)

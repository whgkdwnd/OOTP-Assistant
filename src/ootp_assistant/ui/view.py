"""추천 결과를 화면 문구로 바꾼다. Qt를 모른다."""
from dataclasses import dataclass

from ..config import Rules
from ..diagnose import CLUBS, SLUMP, Diagnosis, Standing, Target
from ..models import Line, PitchingLine, Player, Snapshot
from ..recommend import Report, Swap, role, season_line, trend
from ..store import Recent

GROUPS = {
    "전체": None, "선발": {"SP"}, "불펜": {"RP"}, "포수": {"C"},
    "내야": {"1B", "2B", "3B", "SS"}, "외야": {"LF", "CF", "RF"},
}
ROLE_NAMES = {"SP": "선발", "RP": "불펜"}
POSITION_NAMES = {"C": "포수", "1B": "1루", "2B": "2루", "3B": "3루", "SS": "유격", "LF": "좌익", "CF": "중견",
                  "RF": "우익", "DH": "지명"} | ROLE_NAMES
MAX_WATCH = 5


@dataclass(frozen=True)
class Row:
    name: str
    amount: str  # 타석 또는 이닝
    season: str
    recent: str


@dataclass(frozen=True)
class SwapCard:
    position: str
    down: Row
    up: Row
    gap: str
    note: str


@dataclass(frozen=True)
class View:
    title: str
    period: str  # 최근 성적 열의 제목
    collecting: bool  # 최근 성적이 아직 하나도 없다
    now: tuple[SwapCard, ...]
    later: tuple[SwapCard, ...]  # 기록이 적어 아직 믿기 어려운 추천
    cautions: tuple[str, ...]
    watch: tuple[str, ...]
    empty: str


@dataclass(frozen=True)
class WeaknessCard:
    role: str
    kind: str
    summary: str
    groups: tuple[tuple[str, tuple[str, ...]], ...]  # (묶음 이름, 선수 줄)


@dataclass(frozen=True)
class DiagnosisView:
    title: str
    period: str
    weaknesses: tuple[WeaknessCard, ...]
    strengths: tuple[str, ...]
    empty: str


def _position(p: Player) -> str:
    return ROLE_NAMES.get(role(p), role(p))


def _rate(line: Line) -> str:
    if isinstance(line, PitchingLine):
        return "ERA -" if line.era is None else f"ERA {line.era:.2f}"
    return "OPS -" if line.ops is None else "OPS " + f"{line.ops:.3f}".removeprefix("0")


def _amount(line: Line) -> str:
    return f"{line.outs // 3}.{line.outs % 3}이닝" if isinstance(line, PitchingLine) else f"{line.pa}타석"


def _season(line: Line) -> str:
    return f"{_amount(line)} {_rate(line)}"


def _recent(p: Player, recent: Recent | None, rules: Rules) -> str:
    if not recent:
        return "–"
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

    days = next((r.days for r in recents.values()), 0)
    period = f"최근 {days}일" if days else "최근"

    def text(p: Player) -> str:
        parts = [f"{_position(p)} {p.name}", _season(season_line(p))]
        if p.id in recents:
            parts.append(f"{period} {_recent(p, recents[p.id], rules)}")
        if p.id in demoted:
            parts.append(f"{demoted[p.id]}일 전 내려감")
        return "  ".join(parts)

    def row(p: Player) -> Row:
        line = season_line(p)
        return Row(p.name, _amount(line), _rate(line), _recent(p, recents.get(p.id), rules))

    def card(s: Swap) -> SwapCard:
        gap = f"ERA -{s.gap:.2f}" if s.down.position == 1 else "OPS +" + f"{s.gap:.3f}".removeprefix("0")
        notes = ["주의: 포지션 확인 필요"] if s.check_position else []
        if s.up.id in demoted:
            notes.append(f"{s.up.name} {demoted[s.up.id]}일 전 내려감")
        others = [f"{p.name} {where} {_season(line)}"
                  for p, where, line in ((s.down, "2군", s.down.farm), (s.up, "1군", s.up.first)) if line]
        if others:
            notes.append(f"참고: {', '.join(others)}")
        position = f"{_position(s.up)}→{_position(s.down)}" if s.check_position else _position(s.down)
        return SwapCard(position, row(s.down), row(s.up), gap, " · ".join(notes))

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
    active = sum(p.on_first_team and p.active for p in snap.players)
    return View(
        title=f"{snap.team_name} 엔트리 점검 · {snap.date} · 1군 {active}명",
        period=period, collecting=not recents, now=now, later=later,
        cautions=tuple(text(p) for p in report.cautions if shown(p)),
        watch=tuple(text(p) for p in report.watch if shown(p))[:MAX_WATCH], empty=empty)


def _ranks(recent: Standing | None, season: Standing | None) -> str:
    def rank(s: Standing) -> str:
        return f"{s.rank}위" if s.clubs >= CLUBS else f"{s.clubs}개 구단 중 {s.rank}위"

    return " · ".join(f"{name} {_rate(s.line)} {rank(s)}" for name, s in (("최근", recent), ("시즌", season)) if s)


def build_diagnosis(snap: Snapshot, diagnosis: Diagnosis) -> DiagnosisView:
    clubs = dict(snap.clubs)

    def text(t: Target) -> str:
        p, own = t.player, t.player.club_id == snap.team_id
        parts = [p.name if own else f"{p.name} ({clubs.get(p.club_id, '?')})", _season(season_line(p))]
        if not own and p.on_first_team and t.peers >= 2:
            parts.append(f"같은 자리에 좋은 선수 {t.peers}명")
        elif not own and t.blocked:
            parts.append("1군에 더 나은 선수 있음")
        return "  ".join(parts)

    cards = []
    for w in diagnosis.weaknesses:
        none = "기준을 넘는 선수가 없습니다" if w.has_regular else "비교할 우리 1군 선수가 없습니다"
        groups = [("우리 2군", w.own_farm)]
        if w.kind != SLUMP:
            groups += [("상대 1군", w.rival_first), ("상대 2군", w.rival_farm)]
        cards.append(WeaknessCard(
            POSITION_NAMES[w.role], w.kind, _ranks(w.recent, w.season),
            tuple((name, tuple(text(t) for t in found) or (none,)) for name, found in groups)))
    if not snap.rivals_ok:
        empty = "다른 구단의 기록을 올바르게 읽지 못해 진단하지 않습니다"
    elif not diagnosis.ranked:
        empty = "순위를 매길 기록이 아직 부족합니다"
    else:
        empty = "" if cards else "뚜렷한 약점이 없습니다"
    return DiagnosisView(
        title=f"{snap.team_name} 팀 진단 · {snap.date}",
        period=f"최근 {diagnosis.days}일" if diagnosis.days else "최근 수집 중 · 시즌 순위로 표시",
        weaknesses=tuple(cards),
        strengths=tuple(f"{POSITION_NAMES[s.role]}  {_ranks(s.recent, s.season)}" for s in diagnosis.strengths),
        empty=empty)

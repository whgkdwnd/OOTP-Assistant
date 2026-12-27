"""추천 결과를 화면 문구로 바꾼다. Qt를 모른다."""
from dataclasses import dataclass

from ..config import Rules
from ..models import Line, PitchingLine, Player, Snapshot
from ..recommend import Report, Swap, role, season_line, trend
from ..store import Recent

GROUPS = {
    "전체": None, "선발": {"SP"}, "불펜": {"RP"}, "포수": {"C"},
    "내야": {"1B", "2B", "3B", "SS"}, "외야": {"LF", "CF", "RF"},
}
ROLE_NAMES = {"SP": "선발", "RP": "불펜"}
MAX_WATCH = 5


@dataclass(frozen=True)
class SwapCard:
    position: str
    down: str
    up: str
    detail: str


@dataclass(frozen=True)
class View:
    title: str
    swaps: tuple[SwapCard, ...]
    cautions: tuple[str, ...]
    watch: tuple[str, ...]
    empty: str


def _position(p: Player) -> str:
    return ROLE_NAMES.get(role(p), role(p))


def _rate(line: Line) -> str:
    if isinstance(line, PitchingLine):
        return "ERA -" if line.era is None else f"ERA {line.era:.2f}"
    return "OPS -" if line.ops is None else "OPS " + f"{line.ops:.3f}".removeprefix("0")


def _season(line: Line) -> str:
    if isinstance(line, PitchingLine):
        return f"{line.outs // 3}.{line.outs % 3}이닝 {_rate(line)}"
    return f"{line.pa}타석 {_rate(line)}"


def _recent(p: Player, recent: Recent | None, rules: Rules) -> str:
    if not recent:
        return "최근 수집 중"
    played = recent.line.g if isinstance(recent.line, PitchingLine) else recent.line.pa
    if not played:
        return f"최근 {recent.days}일 출전 없음"
    arrow = {1: " ▲", 0: "", -1: " ▼"}[trend(p, recent, rules)]
    return f"최근 {recent.days}일 {_rate(recent.line)}{arrow}"


def build_view(snap: Snapshot, report: Report, recents: dict[int, Recent], demoted: dict[int, int],
               rules: Rules, group: str = "전체") -> View:
    roles = GROUPS[group]

    def shown(p: Player) -> bool:
        return roles is None or role(p) in roles

    def text(p: Player) -> str:
        parts = [f"{p.name}  {_season(season_line(p))}", _recent(p, recents.get(p.id), rules)]
        if p.id in demoted:
            parts.append(f"{demoted[p.id]}일 전 내려감")
        return "  ".join(parts)

    def card(s: Swap) -> SwapCard:
        gap = f"보정 ERA -{s.gap:.2f}" if s.down.position == 1 else "보정 OPS +" + f"{s.gap:.3f}".removeprefix("0")
        notes = [note for on, note in ((s.small_sample, "표본 적음"), (s.check_position, "포지션 확인 필요")) if on]
        detail = [f"차이: {gap}"] + ([f"주의: {', '.join(notes)}"] if notes else [])
        others = [f"{p.name} {where} {_season(line)}"
                  for p, where, line in ((s.down, "2군", s.down.farm), (s.up, "1군", s.up.first)) if line]
        if others:
            detail.append(f"참고: {', '.join(others)}")
        position = f"{_position(s.up)}→{_position(s.down)}" if s.check_position else _position(s.down)
        return SwapCard(position, f"↓ {text(s.down)}", f"↑ {text(s.up)}", " · ".join(detail))

    swaps = tuple(card(s) for s in report.swaps if shown(s.down))[:rules.max_swaps]
    active = sum(p.on_first_team and p.active for p in snap.players)
    return View(
        title=f"{snap.team_name} 엔트리 점검 · {snap.date} · 1군 {active}명", swaps=swaps,
        cautions=tuple(f"{_position(p)} {text(p)}" for p in report.cautions if shown(p)),
        watch=tuple(f"{_position(p)} {text(p)}" for p in report.watch if shown(p))[:MAX_WATCH],
        empty="" if swaps else "지금 바꿀 만한 선수가 없습니다")

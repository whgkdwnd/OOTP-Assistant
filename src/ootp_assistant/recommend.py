"""시즌 성적으로 1군·2군 교체를 추천한다. 게임과 화면을 모르는 순수 함수만 둔다."""
from collections.abc import Callable
from dataclasses import dataclass

from .config import Rules
from .models import LeagueTotals, Line, PitchingLine, Player, Snapshot
from .store import Recent

POSITIONS = {1: "P", 2: "C", 3: "1B", 4: "2B", 5: "3B", 6: "SS", 7: "LF", 8: "CF", 9: "RF", 10: "DH"}
INFIELD, OUTFIELD = {"1B", "2B", "3B", "SS"}, {"LF", "CF", "RF"}
SMALL_PA, SMALL_IP = 50, 15


@dataclass(frozen=True)
class Swap:
    down: Player
    up: Player
    gap: float  # 보정 OPS 또는 보정 ERA가 좋아지는 양
    check_position: bool
    small_sample: bool
    down_score: float  # 보정 OPS 또는 보정 ERA
    up_score: float


@dataclass(frozen=True)
class Report:
    swaps: tuple[Swap, ...]
    cautions: tuple[Player, ...]
    watch: tuple[Player, ...]


def season_line(p: Player) -> Line | None:
    return p.first if p.on_first_team else p.farm


def role_of(position: int, line: Line | None) -> str:
    if position != 1:
        return POSITIONS.get(position, "?")
    return "SP" if isinstance(line, PitchingLine) and line.gs and line.gs * 2 >= line.g else "RP"


def role(p: Player) -> str:
    return role_of(p.position, season_line(p))


def rate(line: Line) -> float | None:
    return line.era if isinstance(line, PitchingLine) else line.ops


def sample_size(line: Line) -> float:
    return line.outs / 3 if isinstance(line, PitchingLine) else line.pa


def _average(totals: LeagueTotals, line: Line) -> float | None:
    return rate(totals.pitching if isinstance(line, PitchingLine) else totals.batting)


def better(line: Line, a: float, b: float) -> float:
    """a가 b보다 얼마나 좋은지. ERA는 낮을수록 좋다. 소수 오차는 없앤다."""
    return round(b - a if isinstance(line, PitchingLine) else a - b, 6)


def enough(line: Line, pa: float, ip: float) -> bool:
    return line.outs >= ip * 3 if isinstance(line, PitchingLine) else line.pa >= pa


def score(p: Player, snap: Snapshot, rules: Rules) -> float | None:
    """1군 기준으로 환산한 보정 OPS(타자) 또는 보정 ERA(투수)."""
    line = season_line(p)
    if not line or rate(line) is None:
        return None
    first = _average(snap.first_league, line)
    own = first if p.on_first_team else _average(snap.farm_league, line)
    if not first or not own:
        return None
    pitcher = isinstance(line, PitchingLine)
    prior, amount = rules.prior_ip if pitcher else rules.prior_pa, sample_size(line)
    value = (amount * rate(line) + prior * own) / (amount + prior)
    if p.on_first_team:
        return value
    return value / own * first * (rules.farm_era if pitcher else rules.farm_ops)


def min_gap(p: Player, rules: Rules) -> float:
    return rules.min_gap_era if p.position == 1 else rules.min_gap_ops


def trend(p: Player, recent: Recent | None, rules: Rules) -> int:
    """최근 성적이 시즌보다 뚜렷하게 좋으면 1, 나쁘면 -1."""
    line = season_line(p)
    if not line or not recent or not enough(recent.line, rules.min_pa, rules.min_ip):
        return 0
    now, season = rate(recent.line), rate(line)
    if now is None or season is None:
        return 0
    change = better(line, now, season)
    limit = rules.trend_era if isinstance(line, PitchingLine) else rules.trend_ops
    return 1 if change >= limit else -1 if change <= -limit else 0


def _same_group(a: str, b: str) -> bool:
    batters = INFIELD | OUTFIELD | {"DH"}
    if "DH" in (a, b):
        return a in batters and b in batters
    return {a, b} <= INFIELD or {a, b} <= OUTFIELD


def recommend(snap: Snapshot, recents: dict[int, Recent], rules: Rules) -> Report:
    scores = {p.id: s for p in snap.players if (s := score(p, snap, rules)) is not None}
    usable = [p for p in snap.players if p.id in scores and not p.injured]
    downs = [p for p in usable if p.on_first_team and p.active]
    farm = [p for p in usable if not p.on_first_team]
    ups = [p for p in farm if enough(p.farm, rules.min_pa, rules.min_ip)]

    def match(fits: Callable[[str, str], bool], check: bool, used: set[int]) -> list[Swap]:
        options = sorted(
            ((better(d.first, scores[u.id], scores[d.id]), d, u) for d in downs for u in ups
             if d.id not in used and u.id not in used and fits(role(d), role(u))),
            key=lambda o: (-o[0], o[1].id, o[2].id))
        found = []
        for gap, d, u in options:
            if gap >= min_gap(d, rules) and d.id not in used and u.id not in used:
                used |= {d.id, u.id}
                small = not (enough(d.first, SMALL_PA, SMALL_IP) and enough(u.farm, SMALL_PA, SMALL_IP))
                found.append(Swap(d, u, gap, check, small, scores[d.id], scores[u.id]))
        return found

    used: set[int] = set()
    swaps = match(lambda a, b: a == b, False, used) + match(_same_group, True, used)
    swaps.sort(key=lambda s: (-s.gap / min_gap(s.down, rules), s.down.id))

    cautions = [p for p in downs if trend(p, recents.get(p.id), rules) == -1
                and better(p.first, scores[p.id], _average(snap.first_league, p.first)) >= 0]
    watch = [p for p in farm if p not in ups
             and better(p.farm, rate(p.farm), _average(snap.farm_league, p.farm)) >= 0]
    watch.sort(key=lambda p: (-sample_size(p.farm), p.id))
    return Report(tuple(swaps[:rules.max_swaps]), tuple(cautions), tuple(watch))

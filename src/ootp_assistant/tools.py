"""스카우트가 평가한 다섯 가지 능력을 KBO 1군 타자 중 백분위로 비교한다."""
from collections.abc import Callable
from dataclasses import dataclass

from .models import Player, Snapshot, Tools
from .recommend import INFIELD, OUTFIELD, POSITIONS

AXES = ("컨택", "파워", "스피드", "수비", "송구")
MIN_GROUP = 10  # 같은 수비 위치의 선수가 이보다 적으면 1군 타자 전체와 비교한다


@dataclass(frozen=True)
class ToolScore:
    name: str
    a: int
    b: int


def _group(position: str) -> str:
    return "infield" if position in INFIELD else "outfield" if position in OUTFIELD else "catcher"


def _main_group(p: Player) -> str:
    return _group(POSITIONS.get(p.position, "?")) if p.position != 10 else "infield"


def compare(snap: Snapshot, position: str, a: Player, b: Player) -> tuple[ToolScore, ...] | None:
    """수비와 송구는 position에 필요한 능력으로 본다. 보고서가 없거나 투수면 None."""
    if position in ("SP", "RP") or not a.tools or not b.tools:
        return None
    everyone = [p for p in snap.players + snap.rivals if p.on_first_team and p.position != 1 and p.tools]

    def percentile(value: float, of: Callable[[Tools], float], pool: list[Player]) -> int:
        values = [of(p.tools) for p in pool]
        if not values:
            return 50
        return round(100 * (sum(v < value for v in values) + sum(v == value for v in values) / 2) / len(values))

    def score(p: Player) -> list[int]:
        group = _main_group(p) if position == "DH" else _group(position)
        same = [q for q in everyone if _main_group(q) == group]
        same = same if len(same) >= MIN_GROUP else everyone
        parts = [(lambda t: t.contact, everyone), (lambda t: t.power, everyone), (lambda t: t.speed, everyone),
                 (lambda t: getattr(t, group), same), (lambda t: getattr(t, group + "_arm"), same)]
        return [percentile(of(p.tools), of, pool) for of, pool in parts]

    return tuple(ToolScore(*x) for x in zip(AXES, score(a), score(b), strict=True))

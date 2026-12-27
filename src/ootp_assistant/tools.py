"""스카우트가 평가한 다섯 가지 능력을 KBO 1군 선수 중 백분위로 비교한다."""
from dataclasses import dataclass

from .diagnose import MIN_STARTS, starts_at
from .models import PitchTools, Player, Snapshot, Tools
from .recommend import INFIELD, OUTFIELD, POSITIONS, role

AXES = ("컨택", "파워", "스피드", "수비", "송구")
PITCH_AXES = ("구위", "무브먼트", "제구", "스태미나", "구속")
MIN_GROUP = 10  # 같은 포지션이나 보직의 1군 선수가 이보다 적으면 더 넓은 범위와 비교한다


@dataclass(frozen=True)
class ToolScore:
    name: str
    a: int
    b: int


def _group(position: str) -> str:
    return "infield" if position in INFIELD else "outfield" if position in OUTFIELD else "catcher"


def _main_group(p: Player) -> str:
    return _group(POSITIONS.get(p.position, "?")) if p.position != 10 else "infield"


def _percentile(value: float, values: list[float]) -> int:
    if not values:
        return 50
    return round(100 * (sum(v < value for v in values) + sum(v == value for v in values) / 2) / len(values))


def _pitchers(snap: Snapshot, code: str) -> tuple[list[Player], bool]:
    """(비교할 1군 투수, 같은 보직끼리인지)"""
    everyone = [p for p in snap.players + snap.rivals if p.on_first_team and isinstance(p.tools, PitchTools)]
    same = [p for p in everyone if role(p) == code]
    return (same, True) if len(same) >= MIN_GROUP else (everyone, False)


def pool_name(snap: Snapshot, position: str) -> str:
    if position not in ("SP", "RP"):
        return "KBO 1군 타자"
    same = _pitchers(snap, position)[1]
    return "KBO 1군 " + ({"SP": "선발", "RP": "불펜"}[position] if same else "투수")


def _batters(snap: Snapshot) -> list[Player]:
    return [p for p in snap.players + snap.rivals if p.on_first_team and isinstance(p.tools, Tools)]


def _fielders(snap: Snapshot, position: str) -> tuple[list[Player], str]:
    """수비를 비교할 1군 선수와 그 범위. 같은 포지션, 내야·외야·포수, 전체 순으로 MIN_GROUP명이 되는 첫 범위를 쓴다."""
    everyone, group = _batters(snap), _group(position)
    same = [p for p in everyone if POSITIONS.get(p.position) == position or starts_at(p, position) >= MIN_STARTS]
    near = [p for p in everyone if _main_group(p) == group]
    return next(((pool, name) for pool, name in ((same, position), (near, group)) if len(pool) >= MIN_GROUP),
                (everyone, ""))


def fielding_pool(snap: Snapshot, position: str) -> str:
    """수비 백분위를 매긴 범위: 포지션, infield·outfield·catcher, 또는 빈칸(타자 전체)."""
    return _fielders(snap, position)[1]


def compare(snap: Snapshot, position: str, a: Player, b: Player) -> tuple[ToolScore, ...] | None:
    """수비와 송구는 position에 필요한 능력으로 본다. 보고서가 없거나 투수와 타자를 섞으면 None."""
    pitching = position in ("SP", "RP")
    if not all(isinstance(p.tools, PitchTools if pitching else Tools) for p in (a, b)):
        return None
    if pitching:
        pool = [p.tools for p in _pitchers(snap, position)[0]]
        fields = ("stuff", "movement", "control", "stamina", "velocity")
        return tuple(ToolScore(name, *(_percentile(getattr(p.tools, field), [getattr(t, field) for t in pool])
                                       for p in (a, b))) for name, field in zip(PITCH_AXES, fields, strict=True))
    everyone = _batters(snap)

    def score(p: Player) -> list[int]:
        """지명타자 자리에서는 각자의 주 포지션으로 수비를 본다."""
        where = POSITIONS.get(p.position, "DH") if position == "DH" else position
        group = _main_group(p) if where == "DH" else _group(where)
        same = _fielders(snap, where)[0]
        parts = [("contact", everyone), ("power", everyone), ("speed", everyone), (group, same), (group + "_arm", same)]
        return [_percentile(getattr(p.tools, field), [getattr(q.tools, field) for q in pool]) for field, pool in parts]

    return tuple(ToolScore(*x) for x in zip(AXES, score(a), score(b), strict=True))

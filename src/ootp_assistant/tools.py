"""스카우트가 평가한 다섯 가지 능력을 KBO 1군 선수 중 백분위로 비교한다."""
from dataclasses import dataclass

from .models import PitchTools, Player, Snapshot, Tools
from .recommend import INFIELD, OUTFIELD, POSITIONS, role

AXES = ("컨택", "파워", "스피드", "수비", "송구")
PITCH_AXES = ("구위", "무브먼트", "제구", "스태미나", "구속")
MIN_GROUP = 10  # 같은 수비 위치나 투수 보직의 선수가 이보다 적으면 1군 타자(투수) 전체와 비교한다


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
    everyone = [p for p in snap.players + snap.rivals if p.on_first_team and isinstance(p.tools, Tools)]

    def score(p: Player) -> list[int]:
        group = _main_group(p) if position == "DH" else _group(position)
        same = [q for q in everyone if _main_group(q) == group]
        same = same if len(same) >= MIN_GROUP else everyone
        parts = [("contact", everyone), ("power", everyone), ("speed", everyone), (group, same), (group + "_arm", same)]
        return [_percentile(getattr(p.tools, field), [getattr(q.tools, field) for q in pool]) for field, pool in parts]

    return tuple(ToolScore(*x) for x in zip(AXES, score(a), score(b), strict=True))

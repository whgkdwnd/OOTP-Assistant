"""설정 파일과 추천 기준. 숫자는 출발점이며 실제 시즌으로 검증한 값이 아니다."""
import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass(frozen=True)
class Rules:
    prior_pa: int = 100
    prior_ip: int = 30
    farm_ops: float = 0.85
    farm_era: float = 1.15
    min_gap_ops: float = 0.040
    min_gap_era: float = 0.50
    min_pa: int = 20
    min_ip: int = 5
    recent_days: int = 14
    max_swaps: int = 5
    trend_ops: float = 0.100
    trend_era: float = 1.50
    weak_clubs: int = 3
    strong_clubs: int = 3
    max_targets: int = 3
    keep_days: int = 60


@dataclass(frozen=True)
class Settings:
    hotkey: str = "F2"
    rules: Rules = field(default_factory=Rules)


DEFAULT_FILE = """\
# 저장한 뒤 앱을 다시 시작하면 적용됩니다.
hotkey = "F2"          # F1 ~ F12

[rules]
prior_pa = 100         # 클수록 타석이 적은 타자를 리그 평균에 가깝게 봅니다
prior_ip = 30          # 클수록 이닝이 적은 투수를 리그 평균에 가깝게 봅니다
farm_ops = 0.85        # 2군 OPS에 곱하는 값
farm_era = 1.15        # 2군 ERA에 곱하는 값
min_gap_ops = 0.040    # 이만큼 차이가 나야 타자 교체를 추천합니다
min_gap_era = 0.50     # 이만큼 차이가 나야 투수 교체를 추천합니다
min_pa = 20            # 2군 타자 최소 타석
min_ip = 5             # 2군 투수 최소 이닝
recent_days = 14       # 최근 성적 기간
max_swaps = 5          # 추천 개수
trend_ops = 0.100      # 최근 OPS가 시즌과 이만큼 다르면 화살표 표시
trend_era = 1.50       # 최근 ERA가 시즌과 이만큼 다르면 화살표 표시
weak_clubs = 3         # 리그 하위 몇 팀까지 약점으로 볼지
strong_clubs = 3       # 리그 상위 몇 팀까지 강점으로 볼지
max_targets = 3        # 보강 후보를 묶음마다 몇 명까지 보여줄지
keep_days = 60         # 날짜별 기록을 최근 며칠치까지 보관할지
"""


def _parse(text: str) -> Settings:
    data = tomllib.loads(text)
    hotkey, raw = data.get("hotkey", "F2"), data.get("rules", {})
    if not isinstance(hotkey, str) or not re.fullmatch(r"F([1-9]|1[0-2])", hotkey.upper()):
        raise ValueError("hotkey는 F1~F12여야 합니다")
    if not isinstance(raw, dict):
        raise ValueError("[rules] 형식이 잘못되었습니다")
    kinds = {f.name: type(f.default) for f in fields(Rules)}
    for name, value in raw.items():
        if name not in kinds:
            raise ValueError(f"모르는 항목 {name}")
        allowed = (int,) if kinds[name] is int else (int, float)
        if type(value) not in allowed or not 0 < value < 10_000:
            raise ValueError(f"{name} 값이 잘못되었습니다")
    return Settings(hotkey.upper(), Rules(**raw))


def load_settings(path: Path) -> tuple[Settings, str | None]:
    """(설정, 경고). 파일이 잘못되면 고치지 않고 기본값을 쓴다."""
    try:
        if not path.exists():
            path.write_text(DEFAULT_FILE, encoding="utf-8")
        return _parse(path.read_text(encoding="utf-8-sig")), None
    except (OSError, ValueError) as e:  # TOML과 인코딩 오류도 ValueError다
        return Settings(), f"설정 파일을 읽지 못해 기본값을 씁니다: {e}"

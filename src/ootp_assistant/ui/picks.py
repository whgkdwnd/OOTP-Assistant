"""팀 진단에 추가한 선수와 타순에서 바꾼 선수를 세이브와 포지션별로 기억한다."""
import json
import logging
from pathlib import Path

from ..game.reader import UNKNOWN_SAVE

LINEUP = "타순 "  # 타순에서 바꾼 자리의 이름 앞부분
log = logging.getLogger(__name__)


def _read(file: Path) -> dict[str, dict[str, list[int]]]:
    data = json.loads(file.read_text(encoding="utf-8"))
    return {str(save): {str(role): [int(id) for id in ids] for role, ids in roles.items()}
            for save, roles in data.items()}


class Picks:
    def __init__(self, file: Path | None = None):
        self._file, self._data = file, {}
        try:
            self._data = _read(file) if file and file.exists() else {}
        except (OSError, ValueError, TypeError, AttributeError):
            log.warning("추가한 선수 파일을 읽지 못해 비워둡니다")

    def of(self, save: str) -> dict[str, tuple[int, ...]]:
        return {role: tuple(ids) for role, ids in self._data.get(save, {}).items()
                if ids and not role.startswith(LINEUP)}

    def lineup(self, save: str) -> dict[str, int]:
        """타순에서 사용자가 고른 {자리: 선수}."""
        return {role.removeprefix(LINEUP): ids[0] for role, ids in self._data.get(save, {}).items()
                if ids and role.startswith(LINEUP)}

    def set(self, save: str, role: str, player: int | None) -> None:
        """한 자리에 한 명만 둔다. None이면 비운다."""
        self._data.setdefault(save, {})[role] = [] if player is None else [player]
        self._write()

    def add(self, save: str, role: str, player: int) -> None:
        ids = self._data.setdefault(save, {}).setdefault(role, [])
        if player not in ids:
            ids.append(player)
            self._write()

    def remove(self, save: str, role: str, player: int) -> None:
        ids = self._data.get(save, {}).get(role, [])
        if player in ids:
            ids.remove(player)
            self._write()

    def _write(self) -> None:
        if not self._file:
            return
        # 구분할 수 없는 세이브는 다른 세이브와 섞일 수 있어 이번 실행 동안만 기억한다
        known = {save: roles for save, roles in self._data.items() if save != UNKNOWN_SAVE}
        try:
            self._file.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
        except OSError:
            log.exception("추가한 선수 저장 실패")

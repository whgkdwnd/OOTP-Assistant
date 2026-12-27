import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from fake_game import FakeGame  # noqa: E402


@pytest.fixture
def game():
    return FakeGame()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])

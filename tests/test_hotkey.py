import sys

import pytest

from ootp_assistant.ui.hotkey import FocusHotkey, vk_code


class FakeApi:
    front = 0
    registered = False
    taken = False

    def foreground_pid(self):
        return self.front

    def register(self, vk):
        self.registered = not self.taken
        return self.registered

    def unregister(self):
        self.registered = False


@pytest.fixture
def api():
    return FakeApi()


def test_registers_only_while_target_is_in_front(api):
    hk = FocusHotkey(api, 0x71, lambda: {10}, lambda: None)
    api.front = 99; hk.tick(); assert api.registered is False
    api.front = 10; hk.tick(); assert api.registered is True
    api.front = 99; hk.tick(); assert api.registered is False


def test_reports_conflict_and_recovers(api):
    hk = FocusHotkey(api, 0x71, lambda: {10}, lambda: None)
    api.front, api.taken = 10, True
    hk.tick(); assert hk.failed is True
    api.taken = False
    hk.tick(); assert (hk.failed, api.registered) == (False, True)


def test_press_calls_back(api):
    pressed = []
    FocusHotkey(api, 0x71, lambda: {10}, lambda: pressed.append(1))
    api.on_press()
    assert pressed == [1]


def test_vk_code():
    assert (vk_code("F2"), vk_code("f12")) == (0x71, 0x7B)
    for bad in ("F13", "F0", "A", ""):
        with pytest.raises(ValueError):
            vk_code(bad)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 전용")
def test_windows_calls_work(qapp):
    from ootp_assistant.game.process import open_game
    from ootp_assistant.game.reader import GameError
    from ootp_assistant.ui.hotkey import WindowsDesktop

    desktop = WindowsDesktop()
    assert isinstance(desktop.foreground_pid(), int)
    assert desktop.register(0x7A) is True  # F11
    desktop.unregister()
    with pytest.raises(GameError) as e:
        open_game()
    assert e.value.kind == "not_running"

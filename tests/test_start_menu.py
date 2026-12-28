"""Tests for the start menu, with no screen."""

import pygame
import pytest
from test_view import TOWN, write_scenes  # it also selects SDL's dummy video driver

import hilsim.start_menu
import hilsim.waymo
from hilsim.pacing import SPEEDS
from hilsim.window import Window


@pytest.fixture(autouse=True)
def protobuf_installed(monkeypatch):
    """Act as if protobuf is installed, so the tests do not depend on the waymo group."""
    monkeypatch.setattr(hilsim.start_menu, "waymo_ready", lambda: True)


def open_window(tmp_path, scenes: int = 0, files: int = 0) -> Window:
    """Return a window whose imported scenes and new Waymo files are in tmp_path."""
    write_scenes(tmp_path / "local", scenes)
    (tmp_path / "data").mkdir()
    for n in range(files):
        (tmp_path / "data" / f"training.tfrecord-0000{n}-of-01000").write_bytes(b"")
    return Window(TOWN, seed=1, speed=1.0, scenes=tmp_path / "local", data=tmp_path / "data")


def click(menu, row: str, i: int = 0) -> bool:
    """Click a button; return True if the run should start."""
    pos = menu.rects()[row, i].center
    return menu.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))


def press(menu, *keys) -> bool:
    """Press keys (a digit's text or a pygame key); return what the last one returned."""
    for key in keys:
        text = key if isinstance(key, str) else ""
        code = ord(key) if text else key
        started = menu.event(pygame.event.Event(pygame.KEYDOWN, key=code, unicode=text))
    return started


def test_a_scene_number_is_typed_without_selecting_the_box_first(tmp_path):
    """Pick Waymo scenes, type a number, press Enter: that scene is driven."""
    window = open_window(tmp_path, scenes=12)
    menu = window.menu
    click(menu, "place", 1)
    press(menu, "1", "2")
    assert menu.map_file().name == "waymo-validation-00000-011.yaml"  # the 12th
    menu.draw()
    assert press(menu, pygame.K_RETURN)
    window.start_run()
    assert window.world.name.startswith("waymo validation-00000-011")


def test_the_number_box_never_holds_a_scene_that_does_not_exist(tmp_path):
    """Digits past the last scene are ignored; an empty box stops Start and says what to do."""
    menu = open_window(tmp_path, scenes=12).menu
    click(menu, "place", 1)
    press(menu, "0")
    assert menu.number() == 1
    press(menu, "1", "9")  # there is no scene 19
    assert menu.typed == "1" and menu.number() == 1
    press(menu, pygame.K_BACKSPACE)
    assert menu.typed == "" and not click(menu, "start")
    menu.draw()
    press(menu, "7")
    assert menu.number() == 7 and click(menu, "start")


def test_previous_and_next_stop_at_the_ends(tmp_path):
    """Next and Previous move one scene at a time and stay inside the list."""
    menu = open_window(tmp_path, scenes=2).menu
    click(menu, "place", 1)
    click(menu, "number", -1)
    assert menu.scene == 1
    click(menu, "number", 1), click(menu, "number", 1)
    assert menu.scene == 2


def test_the_town_and_the_scenes_keep_their_own_number(tmp_path):
    """On the town the box is the traffic seed; switching places does not mix the two."""
    menu = open_window(tmp_path, scenes=5).menu
    press(menu, "4", "2")
    click(menu, "place", 1)
    press(menu, "3")
    click(menu, "place", 0)
    assert (menu.seed, menu.scene) == (42, 3) and not menu.on_scenes()


def test_options_that_are_not_ready_say_why_and_cannot_be_chosen(tmp_path):
    """With no scenes and no trained model, both are shown with the reason and do nothing."""
    menu = open_window(tmp_path).menu
    click(menu, "place", 1), click(menu, "driver", 1)
    assert not menu.on_scenes() and menu.driver_name() == "scripted"
    assert menu.options("place")[1] == ("Waymo scenes", "none imported yet", False)
    assert menu.options("driver")[1] == ("Trained model", "none trained yet", False)


def test_the_keyboard_reaches_every_row(tmp_path):
    """Up and Down move between rows, Left and Right change the one in focus."""
    menu = open_window(tmp_path, scenes=5).menu
    press(menu, pygame.K_UP, pygame.K_RIGHT)
    assert menu.focus == "speed" and menu.pacer.speed == SPEEDS[SPEEDS.index(1.0) + 1]
    press(menu, pygame.K_UP, pygame.K_UP, pygame.K_UP, pygame.K_RIGHT)
    assert menu.focus == "place" and menu.on_scenes()
    press(menu, pygame.K_DOWN, pygame.K_RIGHT)
    assert menu.focus == "number" and menu.scene == 2


def test_import_says_what_is_missing_then_adds_the_scenes(tmp_path, monkeypatch):
    """The import row names the next step, imports new files, and the scenes can be chosen."""
    menu = open_window(tmp_path).menu
    assert "data/waymo/" in menu.import_text() and not menu.import_ready()
    menu = open_window(tmp_path / "with", files=2).menu
    assert menu.import_text() == "Import 2 new Waymo files"
    monkeypatch.setattr(hilsim.start_menu, "waymo_ready", lambda: False)
    assert "uv sync --group waymo" in menu.import_text() and not menu.import_ready()
    monkeypatch.setattr(hilsim.start_menu, "waymo_ready", lambda: True)

    def fake_import(data, out, progress):
        progress(1, 2)
        assert menu.import_text() == "Importing Waymo files: 1 of 2 done"
        write_scenes(out, 3)

    monkeypatch.setattr(hilsim.waymo, "import_all", fake_import)
    click(menu, "import")
    assert menu.options("place")[1][1:] == ("3 real recordings", True)


def test_a_scene_given_on_the_command_line_is_chosen(tmp_path):
    """Opening the window with a scene's file puts the menu on it."""
    write_scenes(tmp_path, 3)
    chosen = tmp_path / "waymo-validation-00000-001.yaml"
    menu = Window(chosen, seed=1, speed=1.0, scenes=tmp_path, data=tmp_path).menu
    assert menu.on_scenes() and menu.map_file().name == chosen.name


@pytest.mark.parametrize("size", [(1920, 1080), (3840, 2160), (1600, 900), (1280, 960)])
def test_the_longest_texts_stay_inside_their_boxes(tmp_path, size, monkeypatch):
    """At every size, worst-case names and numbers fit their box and the window."""
    window = open_window(tmp_path, scenes=1)
    menu = window.menu
    menu.screen = pygame.display.set_mode(size)
    menu.scenes = [tmp_path / "waymo-training_20s-00999-074.yaml"] * 46_000
    menu.place, menu.scene = len(menu.maps), 46_000
    drawn = []
    write = menu.write
    monkeypatch.setattr(
        menu, "write", lambda text, *a, **k: drawn.append((text, write(text, *a, **k)))
    )
    monkeypatch.setattr(menu, "draw_number", lambda rects, x: None)
    menu.draw()
    buttons, screen = menu.rects(), menu.screen.get_rect()
    for row in ("place", "driver", "speed"):
        for i, (name, note, _) in enumerate(menu.options(row)):
            for text, rect in drawn:
                if text in (name, note) and text and rect.colliderect(buttons[row, i]):
                    assert buttons[row, i].contains(rect), text
    assert all(screen.contains(rect) for _, rect in drawn)
    assert all(screen.contains(rect) for rect in buttons.values())
    monkeypatch.undo()
    font = hilsim.start_menu.make_font(size[1], hilsim.start_menu.NUMBER_PX)
    assert font.size("999999")[0] + 2 * menu.px(16) < buttons["number", 0].width
    total = hilsim.start_menu.make_font(size[1], hilsim.start_menu.TITLE_PX).size("of 46,000")[0]
    assert buttons["number", 0].right + menu.px(16) + total < buttons["number", -1].left
    help_width = hilsim.start_menu.make_font(size[1], hilsim.start_menu.NOTE_PX).size(
        menu.number_help()
    )[0]
    assert help_width < buttons["start", 0].width


@pytest.mark.parametrize("numlock", [True, False])
def test_the_numpad_types_numbers_and_toggles_layers(tmp_path, numlock):
    """Numpad digits work like the top row, in the menu and during a run, Num Lock on or off."""
    window = open_window(tmp_path)

    def numpad(key, text):
        text = text if numlock else ""
        return pygame.event.Event(pygame.KEYDOWN, key=key, unicode=text)

    window.menu.event(numpad(pygame.K_KP_2, "2"))
    window.menu.event(numpad(pygame.K_KP_0, "0"))
    assert window.menu.seed == 20
    window.start_run()
    before = dict(window.layers)
    window.run_event(numpad(pygame.K_KP_2, "2"))
    assert window.layers["lidar"] != before["lidar"]
    window.run_event(numpad(pygame.K_KP_0, "0"))  # there is no layer 0
    window.run_event(numpad(pygame.K_KP_9, "9"))  # nor 9
    assert sum(window.layers[name] != before[name] for name in before) == 1

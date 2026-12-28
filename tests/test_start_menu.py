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


def test_options_that_are_not_ready_cannot_be_chosen(tmp_path):
    """With no scenes and no trained model, both are shown switched off and do nothing."""
    menu = open_window(tmp_path).menu
    click(menu, "place", 1), click(menu, "driver", 1)
    assert not menu.on_scenes() and menu.driver_name() == "scripted"
    assert menu.options("place")[1] == ("Waymo", False)
    assert menu.options("driver")[1] == ("Trained", False)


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
    assert menu.import_text() == "No files" and not menu.import_ready()
    menu = open_window(tmp_path / "with", files=2).menu
    assert menu.import_text() == "Import 2"
    monkeypatch.setattr(hilsim.start_menu, "waymo_ready", lambda: False)
    assert "uv sync --group waymo" in menu.import_text() and not menu.import_ready()
    monkeypatch.setattr(hilsim.start_menu, "waymo_ready", lambda: True)

    def fake_import(data, out, progress):
        assert progress(1, 2)
        assert menu.import_text() == "Importing 1 / 2"
        write_scenes(out, 3)
        return {"imported": 3, "the Waymo car barely moves": 1}

    monkeypatch.setattr(hilsim.waymo, "import_all", fake_import)
    click(menu, "import")
    assert menu.options("place")[1] == ("Waymo", True) and len(menu.scenes) == 3
    assert menu.problem == ""


def test_an_import_names_the_files_that_failed(tmp_path, monkeypatch):
    """A damaged file is named with what is wrong, so the button that still says Import is clear."""
    menu = open_window(tmp_path, files=2).menu
    failed = {f"training.tfrecord-0000{n}-of-01000: cut short": 1 for n in range(2)}
    monkeypatch.setattr(hilsim.waymo, "import_all", lambda *_: {"imported": 9, **failed})
    click(menu, "import")
    assert menu.problem == "Failed (2): training.tfrecord-00000-of-01000: cut short"


def test_closing_the_window_stops_an_import(tmp_path, monkeypatch):
    """The import is told to stop, and the window's own loop still gets the close event."""
    menu, answers = open_window(tmp_path, files=2).menu, []

    def fake_import(data, out, progress):
        answers.append(progress(0, 2))
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        answers.append(progress(1, 2))
        return {}

    monkeypatch.setattr(hilsim.waymo, "import_all", fake_import)
    click(menu, "import")
    assert answers == [True, False] and pygame.event.get(pygame.QUIT)


def test_a_scene_given_on_the_command_line_is_chosen(tmp_path):
    """Opening the window with a scene's file puts the menu on it."""
    write_scenes(tmp_path, 3)
    chosen = tmp_path / "waymo-validation-00000-001.yaml"
    menu = Window(chosen, seed=1, speed=1.0, scenes=tmp_path, data=tmp_path).menu
    assert menu.on_scenes() and menu.map_file().name == chosen.name


def test_start_never_opens_a_paused_run(tmp_path):
    """Pause, leave with Esc and press Start: the new run moves."""
    window = open_window(tmp_path)
    window.start_run()
    for key in (pygame.K_SPACE, pygame.K_ESCAPE):
        window.run_event(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=""))
    window.start_run()
    window.advance(0.1)
    assert window.world.time > 0


def test_a_map_from_another_folder_can_be_driven(tmp_path):
    """--map with a file outside maps/ opens that map, not the first one in the list."""
    mine = tmp_path / "a_map_of_my_own_with_a_long_name.yaml"
    mine.write_text(TOWN.read_text(encoding="utf-8"), encoding="utf-8")
    window = Window(mine, seed=1, speed=1.0, scenes=tmp_path, data=tmp_path)
    assert window.menu.map_file() == mine.resolve()
    assert all(len(name) <= 20 for name, _ in window.menu.options("place"))  # fits its button
    window.start_run()
    assert not window.in_menu


def test_a_map_that_cannot_be_loaded_is_explained_in_the_menu(tmp_path):
    """A damaged or deleted scene brings back the menu with the file and what is wrong."""
    window = open_window(tmp_path, scenes=3)
    menu = window.menu
    click(menu, "place", 1)
    menu.scenes[1].write_text("lanes: [", encoding="utf-8")
    window.start_run()
    window.run_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_n, unicode="n"))
    assert window.in_menu and "waymo-validation-00000-001.yaml: not valid YAML" in menu.problem
    menu.draw()
    click(menu, "number", 1)  # the message goes with the next choice
    assert menu.problem == ""
    menu.scenes[2].unlink()
    window.start_run()
    assert window.in_menu and "waymo-validation-00000-002.yaml: No such file" in menu.problem


@pytest.mark.parametrize("size", [(1920, 1080), (3840, 2160), (1600, 900), (1280, 960)])
def test_the_longest_texts_stay_inside_their_boxes(tmp_path, size, monkeypatch):
    """At every size, each button holds its longest text and nothing leaves the window."""
    menu = open_window(tmp_path, scenes=1, files=1).menu
    monkeypatch.setattr(hilsim.start_menu, "waymo_ready", lambda: False)  # the longest import text
    menu.screen = pygame.display.set_mode(size)
    menu.scenes = [tmp_path / "waymo-training_20s-00999-074.yaml"] * 46_000
    menu.place, menu.scene = len(menu.maps), 46_000
    menu.problem = "a_damaged_map.yaml: not valid YAML: while parsing a flow node\n" + "word " * 60
    drawn = {}
    write = menu.write
    monkeypatch.setattr(
        menu, "write", lambda text, *a, **k: drawn.setdefault(text, write(text, *a, **k))
    )
    menu.draw()
    rects, screen = menu.rects(), menu.screen.get_rect()
    inside = {
        (row, i): name
        for row in ("place", "driver", "speed")
        for i, (name, _) in enumerate(menu.options(row))
    }
    inside |= {("number", 0): "46000", ("number", -1): "Prev", ("number", 1): "Next"}
    inside |= {("start", 0): "Start", ("import", 0): "Run: uv sync --group waymo"}
    for key, text in inside.items():
        assert rects[key].contains(drawn[text]), text
    assert rects["number", 0].right < drawn["/ 46,000"].left
    assert drawn["/ 46,000"].right < rects["number", -1].left
    assert drawn["Waymo files"].right < rects["import", 0].left
    assert all(screen.contains(rect) for rect in [*rects.values(), *drawn.values()])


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

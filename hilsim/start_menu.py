"""The start menu: where to drive, which scene or traffic, who drives, and how fast.

Every choice is on screen at once, and there is one number box, so any digit typed goes there.
Window shows this menu before a run and asks it for the map, the seed and the driver.
"""

import math
from pathlib import Path

import pygame

from hilsim.drive import TRAINED
from hilsim.hud import BAD, BIG_FONT_PX, make_font
from hilsim.pacing import SPEEDS, Pacer
from hilsim.view import MUTED, PANEL, TEXT
from hilsim.waymo import PREFIX, new_files, waymo_files

ROWS = ("place", "number", "driver", "speed", "start", "import")  # top to bottom
TITLES = {"place": "Map", "driver": "Driver", "speed": "Speed"}  # the rows of options
MAX_SEED = 999_999
BOX = (40, 44, 50)  # a button. The chosen option is light with dark text instead
FIELD = (14, 16, 19)  # the number box: darker than everything else, so it reads as a hole to fill
ACCENT = (76, 110, 245)
TEXT_PX, NUMBER_PX = 22, 28  # at 1080p


def waymo_ready() -> bool:
    """Return True when protobuf is installed (uv sync --group waymo), so scenes can be imported."""
    try:
        import google.protobuf  # noqa: F401
    except ImportError:
        return False
    return True


def digit(event) -> str:
    """Return the digit a key press means, from the top row or the numpad, or ""."""
    if pygame.K_0 <= event.key <= pygame.K_9:
        return str(event.key - pygame.K_0)
    if pygame.K_KP_1 <= event.key <= pygame.K_KP_0:  # pygame orders them 1 to 9, then 0
        return str((event.key - pygame.K_KP_1 + 1) % 10)
    return ""


class Menu:
    """The start menu's choices, its keys and clicks, and its drawing."""

    def __init__(
        self, screen, map_file: Path, seed: int, pacer: Pacer, maps: Path, scenes: Path, data: Path
    ) -> None:
        """Start with the given map, seed and speed chosen. maps, scenes and data are folders."""
        self.screen, self.pacer, self.seed = screen, pacer, seed
        self.maps = sorted(maps.resolve().glob("*.yaml"))  # the hand-made maps
        self.scene_dir, self.data_dir = scenes.resolve(), data
        self.scene = 1  # the chosen Waymo scene, counted from 1
        self.place = 0  # an index into maps; one past the last means the Waymo scenes
        self.drivers = ["scripted", *TRAINED]
        self.driver = 0
        self.typed: str | None = None  # the number box while typing; None shows the number in use
        self.focus = "start"  # the row the keyboard is on
        self.importing: tuple[int, int] | None = None  # (files done, files to do)
        self.problem = ""  # what went wrong last, until the next key or click
        self.fonts: dict[tuple[int, int], pygame.font.Font] = {}
        self.refresh()
        map_file = map_file.resolve()
        if map_file in self.maps:
            self.place = self.maps.index(map_file)
        elif map_file in self.scenes:
            self.place, self.scene = len(self.maps), self.scenes.index(map_file) + 1
        else:  # a map from another folder
            self.maps.append(map_file)
            self.place = len(self.maps) - 1

    def refresh(self) -> None:
        """List the scenes and the Waymo files again. Called when the menu may be out of date."""
        self.scenes = sorted(self.scene_dir.glob(f"{PREFIX}*.yaml"))
        self.files = len(waymo_files(self.data_dir))
        self.new_files = len(new_files(self.data_dir, self.scene_dir))
        self.scene = max(1, min(self.scene, len(self.scenes)))
        if not self.scenes:
            self.place = min(self.place, len(self.maps) - 1)

    # --- what is chosen ---

    def on_scenes(self) -> bool:
        """Return True when the Waymo scenes are chosen, not one of our maps."""
        return self.place == len(self.maps)

    def map_file(self) -> Path:
        """Return the map to drive on."""
        return self.scenes[self.scene - 1] if self.on_scenes() else self.maps[self.place]

    def driver_name(self) -> str:
        """Return the chosen driver's name."""
        return self.drivers[self.driver]

    def options(self, row: str) -> list[tuple[str, bool]]:
        """Return a row's options, left to right: (name, can be chosen)."""
        if row == "place":
            names = [(m.stem.capitalize()[:20], True) for m in self.maps]  # 20 letters fit a button
            return [*names, ("Waymo", bool(self.scenes))]
        if row == "driver":
            trained = [(name, True) for name in self.drivers[1:]]
            return [("Scripted", True), *(trained or [("Trained", False)])]
        return [("max" if s == math.inf else f"{s:g}x", True) for s in SPEEDS]

    def chosen(self, row: str) -> int:
        """Return which of a row's options is chosen."""
        return {
            "place": self.place,
            "driver": self.driver,
            "speed": SPEEDS.index(self.pacer.speed),
        }[row]

    def choose(self, row: str, i: int) -> None:
        """Choose a row's option i, if it exists and can be chosen."""
        options = self.options(row)
        if not (0 <= i < len(options) and options[i][1]):
            return
        if row == "place":
            self.place, self.typed = i, None
        elif row == "driver":
            self.driver = i
        else:
            self.pacer.speed = SPEEDS[i]

    # --- the number box: the scene's number, or the town's traffic seed ---

    def number(self) -> int:
        """Return the number in use."""
        return self.scene if self.on_scenes() else self.seed

    def limits(self) -> tuple[int, int]:
        """Return the lowest and highest number allowed."""
        return (1, len(self.scenes)) if self.on_scenes() else (0, MAX_SEED)

    def set_number(self, value: int) -> bool:
        """Use a number if it is allowed; return whether it was."""
        low, high = self.limits()
        if not low <= value <= high:
            return False
        if self.on_scenes():
            self.scene = value
        else:
            self.seed = value
        return True

    def step_number(self, step: int) -> None:
        """Move to the next (+1) or previous (-1) number. The N key in a run calls it too."""
        self.typed = None
        self.set_number(self.number() + step)

    def type_key(self, event) -> None:
        """Type a digit (the first one replaces the old number) or rub one out with Backspace."""
        if event.key == pygame.K_BACKSPACE:
            text = (str(self.number()) if self.typed is None else self.typed)[:-1]
        else:
            text = (self.typed or "") + digit(event)
        if text == "":
            self.typed = ""
        elif self.set_number(int(text)):  # a digit that would leave the limits is ignored
            self.typed = str(int(text))

    # --- importing Waymo files ---

    def import_ready(self) -> bool:
        """Return True when there are new Waymo files and what is needed to read them."""
        return self.new_files > 0 and waymo_ready() and self.importing is None

    def import_text(self) -> str:
        """Return the import button's text: what it does, its progress, or why it is off."""
        if self.importing:
            return "Importing {} / {}".format(*self.importing)
        if self.files == 0:
            return "No files"
        if self.new_files == 0:
            return "All imported"
        if not waymo_ready():
            return "Run: uv sync --group waymo"
        return f"Import {self.new_files}"

    def run_import(self) -> None:
        """Turn the new Waymo files into scenes, drawing the progress."""
        import hilsim.waymo as waymo  # looked up here so a test can swap import_all

        def progress(done: int, total: int) -> bool:
            """Redraw the menu with the progress. Return False once the window is being closed."""
            self.importing = (done, total)
            self.draw()
            pygame.display.flip()
            return not pygame.event.peek(pygame.QUIT)  # it stays there for the window's own loop

        try:
            results = waymo.import_all(self.data_dir, self.scene_dir, progress)
        finally:
            self.importing = None
            self.refresh()
        failed = [reason for reason in results if ".tfrecord" in reason]  # not a skipped scene
        if failed:
            self.problem = f"Failed ({len(failed)}): {failed[0]}"

    # --- keys and clicks ---

    def event(self, event) -> bool:
        """Handle a key or a click. Return True when the run should start."""
        if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
            self.problem = ""
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_BACKSPACE or digit(event):
                self.type_key(event)
            elif event.key in (pygame.K_UP, pygame.K_DOWN):
                rows = [r for r in ROWS if r != "import" or self.import_ready()]
                i = rows.index(self.focus) if self.focus in rows else len(rows) - 1
                i += -1 if event.key == pygame.K_UP else 1
                self.focus = rows[max(0, min(i, len(rows) - 1))]
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                step = -1 if event.key == pygame.K_LEFT else 1
                if self.focus == "number":
                    self.step_number(step)
                elif self.focus in TITLES:
                    self.choose(self.focus, self.chosen(self.focus) + step)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                return self.press("import" if self.focus == "import" else "start")
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for (row, i), rect in self.rects().items():
                if rect.collidepoint(event.pos):
                    self.focus = row
                    return self.press(row, i)
        return False

    def press(self, row: str, i: int = 0) -> bool:
        """Do what a button does. Return True for Start, unless the number box is empty."""
        if row == "start":
            return self.typed != ""
        if row == "import":
            if self.import_ready():
                self.run_import()
        elif row != "number":
            self.choose(row, i)
        elif i:  # -1 Previous, +1 Next; 0 is the box itself, which is always ready for typing
            self.step_number(i)
        return False

    # --- drawing ---

    def px(self, size: float) -> int:
        """Return a 1080p size in pixels of this window."""
        return round(size * self.screen.get_height() / 1080)

    def rects(self) -> dict[tuple[str, int], pygame.Rect]:
        """Return where every button is, by (row, option). Drawing and clicks share it."""
        px = self.px
        left = (self.screen.get_width() - px(960)) // 2 + px(160)  # the titles sit left of it
        width, height, gap = px(800), px(60), px(12)
        top = {row: px(260 + 88 * i) for i, row in enumerate(ROWS)}
        rects = {}
        for row in TITLES:
            count = len(self.options(row))
            each = (width - gap * (count - 1)) // count
            for i in range(count):
                rects[row, i] = pygame.Rect(left + i * (each + gap), top[row], each, height)
        rects["number", 0] = pygame.Rect(left, top["number"], px(190), height)
        rects["number", -1] = pygame.Rect(left + px(564), top["number"], px(112), height)
        rects["number", 1] = pygame.Rect(left + px(688), top["number"], px(112), height)
        rects["start", 0] = pygame.Rect(left, top["start"], width, height)
        rects["import", 0] = pygame.Rect(left, top["import"], width, height)
        return rects

    def write(self, text: str, color, size: int = TEXT_PX, wrap: int = 0, **place) -> pygame.Rect:
        """Write text at a 1080p font size, placed like a Rect (midleft=..., center=...).

        With wrap, a line longer than that many pixels goes on below."""
        key = (self.screen.get_height(), size)
        if key not in self.fonts:  # loading a font is slow, so each size is loaded once
            self.fonts[key] = make_font(*key)
        image = self.fonts[key].render(text, True, color, None, wrap)
        return self.screen.blit(image, image.get_rect(**place))

    def draw(self) -> None:
        """Draw the whole menu: a title for each row, then its buttons."""
        px, rects = self.px, self.rects()
        self.screen.fill(PANEL[:3])
        title_x = rects["start", 0].left - px(160)
        self.write("New run", TEXT, BIG_FONT_PX, topleft=(title_x, px(160)))
        number = "Scene" if self.on_scenes() else "Seed"
        for row, title in {**TITLES, "number": number, "import": "Waymo files"}.items():
            self.write(title, MUTED, midleft=(title_x, rects[row, 0].centery))
        for row in TITLES:
            for i, (name, enabled) in enumerate(self.options(row)):
                self.draw_button(rects[row, i], name, enabled, i == self.chosen(row))
        self.draw_number(rects)
        self.draw_button(rects["start", 0], "Start", self.typed != "", fill=ACCENT)
        self.draw_button(rects["import", 0], self.import_text(), self.import_ready())
        if self.problem:
            self.write(self.problem, BAD, wrap=px(960), topleft=(title_x, px(800)))
        if self.focus != "import" or self.import_ready():
            option = self.chosen(self.focus) if self.focus in TITLES else 0
            ring = rects[self.focus, option].inflate(px(10), px(10))
            pygame.draw.rect(self.screen, TEXT, ring, max(1, px(2)))

    def draw_button(self, box: pygame.Rect, text: str, enabled: bool, chosen=False, fill=BOX):
        """Draw a button: filled, light when chosen, or only an outline when it is off."""
        if not enabled:
            pygame.draw.rect(self.screen, BOX, box, max(1, self.px(2)))
            self.write(text, MUTED, center=box.center)
            return
        pygame.draw.rect(self.screen, TEXT if chosen else fill, box)
        self.write(text, PANEL[:3] if chosen else TEXT, center=box.center)

    def draw_number(self, rects) -> None:
        """Draw the number box with its typing cursor, how many scenes there are, Prev and Next."""
        px, box, (low, high) = self.px, rects["number", 0], self.limits()
        pygame.draw.rect(self.screen, FIELD, box)
        pygame.draw.rect(self.screen, ACCENT, box, max(1, px(2)))
        text = str(self.number()) if self.typed is None else self.typed
        end = self.write(text, TEXT, NUMBER_PX, midleft=(box.left + px(16), box.centery)).right
        cursor = pygame.Rect(end + px(4), box.centery - px(16), max(1, px(2)), px(32))
        pygame.draw.rect(self.screen, TEXT, cursor)
        if self.on_scenes():
            self.write(f"/ {high:,}", MUTED, midleft=(box.right + px(16), box.centery))
        for step, name in ((-1, "Prev"), (1, "Next")):
            self.draw_button(rects["number", step], name, low <= self.number() + step <= high)

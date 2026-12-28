"""The window's loop: a settings screen, then the run at the chosen speed (D10 pacing).

It reads the clock to pace frames, which the simulation itself never does.
"""

import os
from pathlib import Path as FilePath

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from hilsim.drive import DRIVERS, TRAINED, drive_step  # noqa: E402
from hilsim.hud import (  # noqa: E402
    BIG_FONT_PX,
    DETAILS_WIDTH,
    RunInfo,
    draw_details,
    draw_drive_card,
    draw_end_card,
    draw_keys_card,
    draw_legend,
    draw_paused,
    draw_playback,
    draw_run_line,
    make_font,
)
from hilsim.mapfile import load_map  # noqa: E402
from hilsim.pacing import SPEEDS, Pacer  # noqa: E402
from hilsim.view import LAYERS, MUTED, PANEL, TEXT, Camera, draw_world, load_sprites  # noqa: E402
from hilsim.waymo import PREFIX, waymo_files  # noqa: E402

REPO = FilePath(__file__).resolve().parent.parent
MAPS = REPO / "maps"
SCENES = MAPS / "local"  # imported Waymo scenes (gitignored)
DATA = REPO / "data" / "waymo"  # where the owner puts Waymo files (gitignored)
SPRITES = REPO / "assets" / "sprites"
FPS = 60
DIM = (80, 86, 94)  # an arrow with no more options past it, or a button not ready yet
ROW, ROW_SELECTED = (40, 44, 50), (48, 54, 62)
ACCENT = (76, 110, 245)  # the Start button and the selected row's bar
SCENE_NAME_CHARS = 16  # the most a typed search keeps: enough for "20s-00500-012"
SETTINGS = ("map", "scene", "scripted", "trained", "seed", "speed", "start")


def is_name_text(text: str) -> bool:
    """Return True for a typed character that a scene's name can hold: a letter, digit, - or _."""
    return text.isalnum() or text in ("-", "_")


def waymo_ready() -> bool:
    """Return True when protobuf is installed (uv sync --group waymo), so scenes can be imported."""
    try:
        import google.protobuf  # noqa: F401
    except ImportError:
        return False
    return True


class Window:
    """The 2D window: settings first, then a run drawn from above, until the owner quits."""

    def __init__(
        self,
        map_file: FilePath,
        seed: int,
        speed: float,
        scenes: FilePath = SCENES,
        data: FilePath = DATA,
    ) -> None:
        """Open the window with the given settings preselected; scenes and data are folders."""
        pygame.init()
        pygame.display.set_caption("auto-safety-hil-ecu")
        self.screen = pygame.display.set_mode((1600, 900), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()
        self.set_fonts()
        self.maps = sorted(MAPS.glob("*.yaml"))  # the hand-made maps
        self.scene_dir, self.data_dir = scenes.resolve(), data
        self.load_scenes()
        self.scene_index, self.typed = 0, ""  # typed: what the owner typed to find a scene
        self.importing, self.import_message = None, ""  # (done, total) while importing
        self.map_index = (
            self.maps.index(map_file.resolve()) if map_file.resolve() in self.maps else 0
        )
        if map_file.resolve() in self.scenes:
            self.map_index = len(self.maps)  # the last map choice: the Waymo scenes
            self.scene_index = self.scenes.index(map_file.resolve())
        self.scripted = True  # the checkbox: True runs the scripted driver
        self.trained = list(TRAINED)  # names of the trained drivers
        self.trained_index = 0
        self.seed = seed
        self.pacer = Pacer(speed=speed)
        self.sprites = load_sprites(SPRITES)
        self.info = RunInfo(number=0)
        self.selected = len(SETTINGS) - 1  # start on "start"
        self.in_settings = True
        self.layers = dict(LAYERS)
        self.details = False  # Tab: the panel with every value
        self.show_keys = False  # H: the keys card
        self.world = None

    def set_fonts(self) -> None:
        """Make the body and the big font for the window's current height."""
        self.font = make_font(self.screen.get_height())
        self.big_font = make_font(self.screen.get_height(), BIG_FONT_PX)

    def run(self) -> int:
        """Loop until the owner quits. Return the exit code."""
        while True:
            real_seconds = self.clock.tick(FPS) / 1000
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (
                    event.type == pygame.KEYDOWN and event.key == pygame.K_q
                ):
                    pygame.quit()
                    return 0
                if event.type == pygame.VIDEORESIZE:
                    self.set_fonts()
                if self.in_settings:
                    self.settings_event(event)
                else:
                    self.run_event(event)
            if self.in_settings:
                self.draw_settings()
            else:
                self.advance(real_seconds)
                self.draw_run()
            pygame.display.flip()

    # --- settings ---

    def load_scenes(self) -> None:
        """Find the imported Waymo scenes, in name order."""
        self.scenes = sorted(self.scene_dir.glob(f"{PREFIX}*.yaml"))

    def on_scenes(self) -> bool:
        """Return True when the map row is on the Waymo scenes (its last choice)."""
        return self.map_index == len(self.maps)

    def scene_file(self) -> FilePath:
        """Return the chosen scene's map file."""
        return self.scenes[self.scene_index]

    def scene_value(self) -> str:
        """Return the scene row's text: the chosen scene, what was typed, or why it is greyed."""
        if not self.scenes:
            return "none imported: press Import"
        if not self.on_scenes():
            return "set the map to waymo scenes"
        name = self.scene_file().stem.removeprefix(PREFIX)
        if self.typed and self.typed not in name:
            return "no scene has that in its name"
        return f"{name}  ({self.scene_index + 1} of {len(self.scenes)})"

    def type_scene(self, event) -> None:
        """Add a typed character (or Backspace) and jump to the first scene that matches."""
        if event.key == pygame.K_BACKSPACE:
            self.typed = self.typed[:-1]
        else:
            self.typed = (self.typed + event.unicode)[:SCENE_NAME_CHARS]
        names = [s.stem.removeprefix(PREFIX) for s in self.scenes]
        match = next((i for i, name in enumerate(names) if self.typed in name), None)
        if self.typed and match is not None:
            self.scene_index = match

    def import_ready(self) -> bool:
        """Return True when the Import button can run: protobuf installed and a Waymo file there."""
        return waymo_ready() and bool(waymo_files(self.data_dir)) and self.importing is None

    def import_label(self) -> str:
        """Return the Import button's text: progress, the result, or what it is waiting for."""
        if self.importing:
            done, total = self.importing
            return f"Importing Waymo scenes...  {done} of {total} files"
        if not waymo_ready():
            return "Import Waymo scenes  (needs: uv sync --group waymo)"
        files = waymo_files(self.data_dir)
        if not files:
            return "Import Waymo scenes  (put a Waymo file in data/waymo/)"
        if self.import_message:
            return f"{self.import_message}  (press to add new files)"
        return f"Import Waymo scenes  ({len(files)} file{'s' if len(files) > 1 else ''})"

    def run_import(self) -> None:
        """Turn every Waymo file into scene maps, drawing the progress, then list the scenes."""
        import hilsim.waymo as waymo  # looked up here so a test can swap import_all

        def progress(done: int, total: int) -> None:
            """Redraw the settings with the progress, and keep the window answering."""
            self.importing = (done, total)
            self.draw_settings()
            pygame.display.flip()
            pygame.event.pump()

        self.importing = (0, 1)
        try:
            results = waymo.import_all(self.data_dir, self.scene_dir, progress)
        finally:
            self.importing = None
        self.load_scenes()
        self.scene_index, self.typed = 0, ""
        self.import_message = f"{results.get('imported', 0)} scenes added"

    def settings_rows(self) -> list[tuple[str, str]]:
        """Return the settings rows: (label, value); the last row is the Start button."""
        speed = "max" if self.pacer.speed == float("inf") else f"{self.pacer.speed:g}x"
        count = len(self.trained)
        trained = (
            f"{self.trained[self.trained_index]}  ({self.trained_index + 1} of {count})"
            if count
            else "none trained yet"
        )
        start = "Start run  (Enter)" if self.driver_name() else "Start run  (no driver chosen)"
        return [
            (
                "map",
                f"{self.map_name()}  ({self.map_index + 1} of {self.map_count()})",
            ),
            (f'waymo scene  "{self.typed}"' if self.typed else "waymo scene", self.scene_value()),
            ("scripted driver", "on" if self.scripted else "off"),
            ("trained driver", trained),
            ("seed", str(self.seed)),
            ("playback speed", speed),
            (start, ""),
        ]

    def map_count(self) -> int:
        """Return how many map choices there are: the hand-made maps, then the Waymo scenes."""
        return len(self.maps) + (1 if self.scenes else 0)

    def map_name(self) -> str:
        """Return the map row's text."""
        return "waymo scenes" if self.on_scenes() else self.maps[self.map_index].stem

    def driver_name(self) -> str | None:
        """Return the chosen driver: scripted when ticked, else the trained one, or None."""
        if self.scripted:
            return "scripted"
        return self.trained[self.trained_index] if self.trained else None

    def row_enabled(self, row: str) -> bool:
        """Return False for a greyed-out row: the trained driver while scripted is ticked, and the
        scene row unless the map row is on the Waymo scenes."""
        if row == "scene":
            return self.on_scenes()
        return not (row == "trained" and self.scripted)

    def can_change(self, row: str, step: int) -> bool:
        """Return True if the setting has another option that way. Lists stop at their ends."""
        if row == "map":
            return 0 <= self.map_index + step < self.map_count()
        if row == "scene":
            return self.on_scenes() and 0 <= self.scene_index + step < len(self.scenes)
        if row == "trained":
            return self.row_enabled(row) and 0 <= self.trained_index + step < len(self.trained)
        if row == "seed":
            return self.seed + step >= 0
        if row == "speed":
            return 0 <= SPEEDS.index(self.pacer.speed) + step < len(SPEEDS)
        return False

    def change(self, row: str, step: int) -> None:
        """Change a setting one step left (-1) or right (+1), if there is an option that way."""
        if not self.can_change(row, step):
            return
        if row == "map":
            self.map_index += step
        elif row == "scene":
            self.scene_index, self.typed = self.scene_index + step, ""
        elif row == "trained":
            self.trained_index += step
        elif row == "seed":
            self.seed += step
        elif row == "speed":
            self.pacer.faster() if step > 0 else self.pacer.slower()

    def settings_event(self, event) -> None:
        """Handle keys and clicks on the settings screen. The Train button does nothing yet."""
        if event.type == pygame.KEYDOWN:
            typing = SETTINGS[self.selected] == "scene" and self.on_scenes()
            if typing and (event.key == pygame.K_BACKSPACE or is_name_text(event.unicode)):
                self.type_scene(event)
            elif event.key == pygame.K_i:
                if self.import_ready():
                    self.run_import()
            elif event.key in (pygame.K_UP, pygame.K_DOWN):
                self.move_selection(-1 if event.key == pygame.K_UP else 1)
            elif SETTINGS[self.selected] == "scripted" and event.key in (
                pygame.K_LEFT,
                pygame.K_RIGHT,
                pygame.K_SPACE,
            ):
                self.scripted = not self.scripted
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                self.change(SETTINGS[self.selected], 1 if event.key == pygame.K_RIGHT else -1)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.start_run()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.import_rect().collidepoint(event.pos) and self.import_ready():
                self.run_import()
                return
            for i, rect in enumerate(self.settings_rects()):
                row = SETTINGS[i]
                if not rect.collidepoint(event.pos) or not self.row_enabled(row):
                    continue
                self.selected = i
                if row == "start":
                    self.start_run()
                elif row == "scripted":
                    self.scripted = not self.scripted
                else:
                    left, right = self.arrow_rects(rect)
                    if left.collidepoint(event.pos):
                        self.change(row, -1)
                    elif right.collidepoint(event.pos):
                        self.change(row, 1)

    def move_selection(self, step: int) -> None:
        """Move the highlight up or down one row, skipping greyed-out rows."""
        i = self.selected + step
        while 0 <= i < len(SETTINGS) and not self.row_enabled(SETTINGS[i]):
            i += step
        if 0 <= i < len(SETTINGS):
            self.selected = i

    def settings_rects(self) -> list[pygame.Rect]:
        """Return the clickable box of each setting and of the Start button, top to bottom."""
        line = self.font.get_linesize()
        width = round(self.screen.get_height() * 0.8)  # wide enough for the longest scene name
        left = (self.screen.get_width() - width) // 2
        top = self.screen.get_height() // 4
        step = 2 * line + line // 2
        rows = len(SETTINGS) - 1
        rects = [pygame.Rect(left, top + i * step, width, 2 * line) for i in range(rows)]
        rects.append(pygame.Rect(left, top + rows * step + line, width, 2 * line))
        return rects

    def train_rect(self) -> pygame.Rect:
        """Return the box of the Train button, under Start."""
        start = self.settings_rects()[-1]
        return start.move(0, start.height + self.font.get_linesize())

    def import_rect(self) -> pygame.Rect:
        """Return the box of the Import button, under Train."""
        train = self.train_rect()
        return train.move(0, train.height + self.font.get_linesize() // 2)

    def arrow_rects(self, row: pygame.Rect) -> tuple[pygame.Rect, pygame.Rect]:
        """Return the '<' and '>' boxes of a settings row; drawing and clicks share them."""
        value_left = row.left + row.width * 2 // 5
        left = pygame.Rect(value_left, row.top, row.height, row.height)
        right = pygame.Rect(row.right - row.height, row.top, row.height, row.height)
        return left, right

    def draw_settings(self) -> None:
        """Draw the settings: a title, the rows, the Start and Train buttons, and the keys."""
        screen, font, line = self.screen, self.font, self.font.get_linesize()
        pad = line // 2
        screen.fill(PANEL[:3])
        rects = self.settings_rects()
        title = self.big_font.render("New run", True, TEXT)
        screen.blit(title, (rects[0].left, rects[0].top - title.get_height() - line))
        rows = zip(SETTINGS[:-1], rects, self.settings_rows(), strict=False)
        for i, (row, rect, (name, value)) in enumerate(rows):
            enabled = self.row_enabled(row)
            ink = TEXT if enabled else DIM
            selected = i == self.selected
            pygame.draw.rect(screen, ROW_SELECTED if selected else ROW, rect)
            if selected:
                pygame.draw.rect(
                    screen, ACCENT, (rect.left, rect.top, max(2, pad // 2), rect.height)
                )
            label = font.render(name, True, ink)
            screen.blit(label, label.get_rect(midleft=(rect.left + pad + pad // 2, rect.centery)))
            left, right = self.arrow_rects(rect)
            middle = ((left.right + right.left) // 2, rect.centery)
            if row == "scripted":
                self.draw_checkbox(rect, value == "on")
                continue
            for box, arrow, step in ((left, "<", -1), (right, ">", 1)):
                mark = font.render(arrow, True, TEXT if self.can_change(row, step) else DIM)
                screen.blit(mark, mark.get_rect(center=box.center))
            text = font.render(value, True, ink if self.trained or row != "trained" else MUTED)
            screen.blit(text, text.get_rect(center=middle))
        start = rects[-1]
        ready = self.driver_name() is not None
        pygame.draw.rect(screen, ACCENT if ready else ROW, start)
        if ready and self.selected == len(SETTINGS) - 1:
            pygame.draw.rect(screen, TEXT, start, 2)
        text = font.render(self.settings_rows()[-1][0], True, TEXT if ready else DIM)
        screen.blit(text, text.get_rect(center=start.center))
        train = self.train_rect()
        pygame.draw.rect(screen, ROW, train)
        text = font.render("Train a new driver  (comes with A5)", True, DIM)
        screen.blit(text, text.get_rect(center=train.center))
        button = self.import_rect()
        ready = self.import_ready()
        pygame.draw.rect(screen, ROW, button)
        if ready:
            pygame.draw.rect(screen, ACCENT, button, 2)
        text = font.render(self.import_label(), True, TEXT if ready or self.importing else DIM)
        screen.blit(text, text.get_rect(center=button.center))
        keys = "↑↓ choose · ←→ change · type to find a scene · I import · Enter start · Q quit"
        keys = font.render(keys, True, MUTED)
        screen.blit(keys, keys.get_rect(midtop=(button.centerx, button.bottom + line)))

    def draw_checkbox(self, row: pygame.Rect, ticked: bool) -> None:
        """Draw the scripted driver's checkbox in the row's value area, with "on" or "off"."""
        line = self.font.get_linesize()
        box = pygame.Rect(0, 0, line, line)
        box.midleft = (self.arrow_rects(row)[0].centerx, row.centery)
        pygame.draw.rect(self.screen, TEXT, box, 2)
        if ticked:
            pygame.draw.rect(self.screen, ACCENT, box.inflate(-line // 3, -line // 3))
        word = self.font.render("on" if ticked else "off", True, TEXT)
        self.screen.blit(word, word.get_rect(midleft=(box.right + line // 2, row.centery)))

    # --- the run ---

    def start_run(self) -> None:
        """Load the map with the chosen seed and start a run; do nothing if no driver is chosen."""
        name = self.driver_name()
        if name is None:
            return
        if self.info.ending:
            self.info.history.append(self.info.ending)
        self.info = RunInfo(self.info.number + 1, None, self.info.history)
        self.world = load_map(
            self.scene_file() if self.on_scenes() else self.maps[self.map_index], self.seed
        )
        self.world.sense()
        self.driver = {**DRIVERS, **TRAINED}[name](self.world)
        width, height = self.screen.get_size()
        self.camera = Camera(width, height, zoom=8.0 * height / 1080)  # same view at 1080p and 4K
        self.in_settings = False

    def run_event(self, event) -> None:
        """Handle the keys and the mouse wheel during a run (the keys card lists them)."""
        if event.type == pygame.MOUSEWHEEL:
            self.camera.zoom_by(1.15**event.y)
        if event.type != pygame.KEYDOWN:
            return
        key = event.key
        if self.show_keys:  # any key closes the keys card
            self.show_keys = False
        elif key == pygame.K_SPACE:
            self.pacer.toggle_pause()
        elif key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.pacer.faster()
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.pacer.slower()
        elif key == pygame.K_f:
            self.camera.follow = not self.camera.follow
        elif pygame.K_1 <= key < pygame.K_1 + len(self.layers):
            name = list(self.layers)[key - pygame.K_1]
            self.layers[name] = not self.layers[name]
        elif key == pygame.K_TAB:
            self.details = not self.details
        elif key == pygame.K_h:
            self.show_keys = True
        elif key == pygame.K_r or (
            key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.info.ending
        ):
            self.start_run()
        elif key == pygame.K_n:
            self.seed += 1
            self.start_run()
        elif key == pygame.K_ESCAPE:
            self.info.ending = self.info.ending or "stopped"
            self.in_settings = True

    def advance(self, real_seconds: float) -> None:
        """Run the ticks the pacer owes for this frame, stopping when the run ends."""
        if self.info.ending:
            return
        for _ in range(self.pacer.ticks_for(real_seconds)):
            self.info.ending = drive_step(self.world, self.driver)
            if self.info.ending:
                return

    def draw_run(self) -> None:
        """Draw the map, then the cards over it: run line, drive card, legend, and any extras."""
        width, height = self.screen.get_size()
        px = height / 1080
        margin = round(16 * px)
        details = round(DETAILS_WIDTH * px) if self.details else 0
        self.camera.width, self.camera.height = width - details, height  # the car stays in view
        self.camera.update(self.world)
        draw_world(self.screen, self.world, self.camera, self.sprites, self.layers, self.font)
        draw_run_line(self.screen, self.font, self.world, self.info, margin)
        draw_drive_card(
            self.screen, self.font, self.big_font, self.world.car, (margin, height - margin), px
        )
        right = width - details - margin
        top = draw_playback(
            self.screen, self.font, self.pacer, self.world, (right, height - margin)
        )
        draw_legend(self.screen, self.font, self.layers, (right, top - margin // 2))
        if self.details:
            draw_details(self.screen, self.font, self.world, self.clock.get_fps(), details)
        middle = ((width - details) // 2, height // 2)
        if self.info.ending:
            above_car = (middle[0], height // 4)  # clear of the car and the goal
            draw_end_card(
                self.screen, self.font, self.big_font, self.world, self.info.ending, above_car
            )
        elif self.pacer.paused:
            draw_paused(self.screen, self.font, self.big_font, (middle[0], margin))
        if self.show_keys:
            draw_keys_card(self.screen, self.font, self.big_font, middle)

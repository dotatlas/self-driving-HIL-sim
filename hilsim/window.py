"""The window's loop: a settings screen, then the run at the chosen speed (D10 pacing).

It reads the clock to pace frames, which the simulation itself never does.
"""

import os
from pathlib import Path as FilePath

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from hilsim.drive import DRIVERS, drive_step  # noqa: E402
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

REPO = FilePath(__file__).resolve().parent.parent
MAPS = REPO / "maps"
SPRITES = REPO / "assets" / "sprites"
FPS = 60
DIM = (80, 86, 94)  # an arrow with no more options past it
SETTINGS = ("map", "driver", "seed", "speed", "start")


class Window:
    """The 2D window: settings first, then a run drawn from above, until the owner quits."""

    def __init__(self, map_file: FilePath, seed: int, speed: float) -> None:
        """Open the window with the given settings preselected."""
        pygame.init()
        pygame.display.set_caption("auto-safety-hil-ecu")
        self.screen = pygame.display.set_mode((1600, 900), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()
        self.set_fonts()
        self.maps = sorted(MAPS.glob("*.yaml"))
        self.map_index = (
            self.maps.index(map_file.resolve()) if map_file.resolve() in self.maps else 0
        )
        self.driver_name = "scripted"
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

    def settings_rows(self) -> list[tuple[str, str]]:
        """Return the settings rows: (name, value)."""
        speed = "max" if self.pacer.speed == float("inf") else f"{self.pacer.speed:g}x"
        names = list(DRIVERS)
        return [
            (
                "map",
                f"{self.maps[self.map_index].stem}  ({self.map_index + 1} of {len(self.maps)})",
            ),
            (
                "driver",
                f"{self.driver_name}  ({names.index(self.driver_name) + 1} of {len(names)})",
            ),
            ("seed", str(self.seed)),
            ("speed", speed),
            ("start", "press Enter"),
        ]

    def can_change(self, row: str, step: int) -> bool:
        """Return True if the setting has another option that way. Lists stop at their ends."""
        names = list(DRIVERS)
        if row == "map":
            return 0 <= self.map_index + step < len(self.maps)
        if row == "driver":
            return 0 <= names.index(self.driver_name) + step < len(names)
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
        elif row == "driver":
            names = list(DRIVERS)
            self.driver_name = names[names.index(self.driver_name) + step]
        elif row == "seed":
            self.seed += step
        elif row == "speed":
            self.pacer.faster() if step > 0 else self.pacer.slower()

    def settings_event(self, event) -> None:
        """Handle keys and clicks on the settings screen."""
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_UP:
                self.selected = (self.selected - 1) % len(SETTINGS)
            elif event.key == pygame.K_DOWN:
                self.selected = (self.selected + 1) % len(SETTINGS)
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                self.change(SETTINGS[self.selected], 1 if event.key == pygame.K_RIGHT else -1)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.start_run()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i, rect in enumerate(self.settings_rects()):
                if rect.collidepoint(event.pos):
                    self.selected = i
                    if SETTINGS[i] == "start":
                        self.start_run()
                        return
                    left, right = self.arrow_rects(rect)
                    if left.collidepoint(event.pos):
                        self.change(SETTINGS[i], -1)
                    elif right.collidepoint(event.pos):
                        self.change(SETTINGS[i], 1)

    def settings_rects(self) -> list[pygame.Rect]:
        """Return the clickable rectangle of each settings row."""
        line = self.font.get_linesize() * 2
        width = round(self.screen.get_width() * 0.4)
        left = (self.screen.get_width() - width) // 2
        top = self.screen.get_height() // 2 - line * len(SETTINGS) // 2
        return [pygame.Rect(left, top + i * line, width, line - 4) for i in range(len(SETTINGS))]

    def arrow_rects(self, row: pygame.Rect) -> tuple[pygame.Rect, pygame.Rect]:
        """Return the '<' and '>' boxes of a settings row; drawing and clicks share them."""
        value_left = row.left + row.width * 2 // 5
        left = pygame.Rect(value_left, row.top, row.height, row.height)
        right = pygame.Rect(row.right - row.height, row.top, row.height, row.height)
        return left, right

    def draw_settings(self) -> None:
        """Draw the settings screen: one row per setting, the selected one highlighted."""
        self.screen.fill(PANEL[:3])
        title = self.font.render("Set up a run  (arrows or click; Enter starts)", True, MUTED)
        rects = self.settings_rects()
        self.screen.blit(title, (rects[0].left, rects[0].top - 2 * self.font.get_linesize()))
        for i, (rect, (name, value)) in enumerate(zip(rects, self.settings_rows(), strict=True)):
            pygame.draw.rect(
                self.screen, (60, 66, 74) if i == self.selected else (40, 44, 50), rect
            )
            pad = self.font.get_linesize() // 2
            label = self.font.render(name, True, MUTED)
            self.screen.blit(label, (rect.left + pad, rect.centery - label.get_height() // 2))
            text = self.font.render(value, True, TEXT)
            if name == "start":
                self.screen.blit(text, text.get_rect(midright=(rect.right - pad, rect.centery)))
                continue
            left, right = self.arrow_rects(rect)
            for box, arrow, step in ((left, "<", -1), (right, ">", 1)):
                shade = TEXT if self.can_change(name, step) else DIM
                mark = self.font.render(arrow, True, shade)
                self.screen.blit(mark, mark.get_rect(center=box.center))
            middle = ((left.right + right.left) // 2, rect.centery)
            self.screen.blit(text, text.get_rect(center=middle))

    # --- the run ---

    def start_run(self) -> None:
        """Load the map with the chosen seed and start a new run."""
        if self.info.ending:
            self.info.history.append(self.info.ending)
        self.info = RunInfo(self.info.number + 1, None, self.info.history)
        self.world = load_map(self.maps[self.map_index], self.seed)
        self.world.sense()
        self.driver = DRIVERS[self.driver_name](self.world)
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

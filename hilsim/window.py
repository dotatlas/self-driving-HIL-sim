"""The window's loop: the start menu, then the run at the chosen speed (D10 pacing).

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
    NEUTRAL,
    RunInfo,
    draw_details,
    draw_drive_card,
    draw_end_card,
    draw_keys_card,
    draw_legend,
    draw_playback,
    draw_run_line,
    draw_sign,
    make_font,
)
from hilsim.mapfile import MapError, load_map  # noqa: E402
from hilsim.pacing import Pacer  # noqa: E402
from hilsim.start_menu import Menu, digit  # noqa: E402
from hilsim.view import LAYERS, Camera, draw_world, load_sprites  # noqa: E402
from hilsim.world import OFF_ROAD_LIMIT_S  # noqa: E402

REPO = FilePath(__file__).resolve().parent.parent
MAPS = REPO / "maps"
SCENES = MAPS / "local"  # imported Waymo scenes (gitignored)
DATA = REPO / "data" / "waymo"  # where the owner puts Waymo files (gitignored)
SPRITES = REPO / "assets" / "sprites"
FPS = 60


class Window:
    """The 2D window: the start menu, then a run drawn from above, until the owner quits."""

    def __init__(
        self,
        map_file: FilePath,
        seed: int,
        speed: float,
        scenes: FilePath = SCENES,
        data: FilePath = DATA,
    ) -> None:
        """Open the window with the given choices in the menu; scenes and data are folders."""
        pygame.init()
        pygame.display.set_caption("auto-safety-hil-ecu")
        self.screen = pygame.display.set_mode((1600, 900), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()
        self.set_fonts()
        self.pacer = Pacer(speed=speed)
        self.menu = Menu(self.screen, map_file, seed, self.pacer, MAPS, scenes, data)
        self.sprites = load_sprites(SPRITES)
        self.info = RunInfo(number=0)
        self.in_menu = True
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
                if event.type == pygame.WINDOWFOCUSGAINED:
                    self.menu.refresh()  # Waymo files may have been added meanwhile
                if self.in_menu:
                    if self.menu.event(event):
                        self.start_run()
                else:
                    self.run_event(event)
            if self.in_menu:
                self.menu.draw()
            else:
                self.advance(real_seconds)
                self.draw_run()
            pygame.display.flip()

    # --- the run ---

    def start_run(self) -> None:
        """Load the menu's map with its seed and start a run with its driver.

        When the map cannot be loaded, the menu opens and says why.
        """
        try:
            self.world = load_map(self.menu.map_file(), self.menu.seed)
        except MapError as error:
            self.menu.problem, self.in_menu = str(error), True
            return
        if self.info.ending:
            self.info.history.append(self.info.ending)
        self.info = RunInfo(self.info.number + 1, None, self.info.history)
        self.driver = {**DRIVERS, **TRAINED}[self.menu.driver_name()](self.world)
        width, height = self.screen.get_size()
        self.camera = Camera(width, height, zoom=8.0 * height / 1080)  # same view at 1080p and 4K
        self.pacer.paused = False  # the run before may have been left on pause
        self.in_menu = False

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
        elif digit(event) and 1 <= int(digit(event)) <= len(self.layers):
            name = list(self.layers)[int(digit(event)) - 1]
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
            self.menu.step_number(1)
            self.start_run()
        elif key == pygame.K_ESCAPE:
            self.info.ending = self.info.ending or "stopped"
            self.in_menu = True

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
        draw_world(
            self.screen,
            self.world,
            self.camera,
            self.sprites,
            self.layers,
            self.font,
            self.driver,
        )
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
            fps, estimate = self.clock.get_fps(), self.driver.estimate
            draw_details(self.screen, self.font, self.world, estimate, fps, details)
        middle = ((width - details) // 2, height // 2)
        if self.info.ending:
            above_car = (middle[0], height // 4)  # clear of the car and the goal
            draw_end_card(
                self.screen, self.font, self.big_font, self.world, self.info.ending, above_car
            )
        elif self.pacer.paused:
            top = (middle[0], margin)
            draw_sign(self.screen, self.font, self.big_font, top, "PAUSED", "Space resumes")
        elif self.world.off_road_s > 0:
            top, left = (middle[0], margin), max(0.0, OFF_ROAD_LIMIT_S - self.world.off_road_s)
            hint = f"the run ends in {left:.1f} s"
            draw_sign(self.screen, self.font, self.big_font, top, "OFF THE ROAD", hint, NEUTRAL)
        if self.show_keys:
            draw_keys_card(self.screen, self.font, self.big_font, middle)

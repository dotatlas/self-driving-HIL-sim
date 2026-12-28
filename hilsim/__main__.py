"""The command line of the simulator."""

import argparse
import math
import sys
from pathlib import Path

from hilsim.bus import Frame, open_bus
from hilsim.drive import DRIVERS, drive_headless
from hilsim.mapfile import MapError, load_map
from hilsim.pacing import SPEEDS

ECHO_FRAME = Frame(0x100, bytes([0xFE, 0x06, 0x9C, 0xFF, 0xF1, 0x3F, 0x05, 0xA5]))
ECHO_STEP_S = 0.01
ECHO_STEPS_MAX = 100


def echo(kind: str, channel: str | None) -> int:
    """Send one frame and wait for its echo. Return the exit code for main."""
    bus = open_bus(kind, channel)
    try:
        bus.send(ECHO_FRAME)
        for _ in range(ECHO_STEPS_MAX):
            bus.step(ECHO_STEP_S)
            for frame in bus.poll():
                print(f"received 0x{frame.id:03X}: {frame.data.hex(' ')}")
                return 0
    finally:
        bus.close()
    print("no reply from the ECU", file=sys.stderr)
    return 1


def drive(map_file: Path, seed: int, driver: str, render: bool, speed: float) -> int:
    """Drive one run: in the window when render is set, else headless with a printed result."""
    if render:
        from hilsim.window import Window  # pygame loads only when the window is asked for

        return Window(map_file, seed, speed).run()
    try:
        world = load_map(map_file, seed)
    except MapError as error:
        print(error, file=sys.stderr)
        return 1
    ending = drive_headless(world, DRIVERS[driver](world))
    print(f"{ending} after {world.time:.1f} s, {world.car.odometer:.0f} m driven")
    return 0


def import_waymo(data: Path, out: Path) -> int:
    """Turn every Waymo file in data into maps in out, and print what was imported or skipped."""
    from hilsim.waymo import import_all, waymo_files  # protobuf loads only for this command

    if not waymo_files(data):
        print(f"no Waymo files in {data}: see the README's Waymo section", file=sys.stderr)
        return 1
    results = import_all(data, out, lambda done, total: print(f"\r{done} of {total} files", end=""))
    print()
    for reason, count in results.most_common():
        print(f"{count:5}  {reason}")
    return 0


def main() -> int:
    """Parse the arguments and run the command."""
    parser = argparse.ArgumentParser(prog="hilsim")
    commands = parser.add_subparsers(dest="command", required=True)
    echo_parser = commands.add_parser("echo", help="send one frame and print the reply")
    echo_parser.add_argument("--bus", choices=["sil", "hil"], default="sil")
    echo_parser.add_argument("--channel", help="the COM port of the CAN adapter (hil only)")
    drive_parser = commands.add_parser("drive", help="drive one run, headless or in the window")
    drive_parser.add_argument("--map", type=Path, default=Path("maps/town.yaml"))
    drive_parser.add_argument("--seed", type=int, default=1)
    drive_parser.add_argument("--driver", choices=list(DRIVERS), default="scripted")
    drive_parser.add_argument("--render", action="store_true", help="open the 2D window")
    drive_parser.add_argument(
        "--speed", choices=[f"{s:g}" for s in SPEEDS if s != math.inf] + ["max"], default="1"
    )
    waymo_parser = commands.add_parser("import-waymo", help="turn Waymo scenes into local maps")
    waymo_parser.add_argument("--data", type=Path, default=Path("data/waymo"))
    waymo_parser.add_argument("--out", type=Path, default=Path("maps/local"))
    args = parser.parse_args()
    if args.command == "import-waymo":
        return import_waymo(args.data, args.out)
    if args.command == "drive":
        speed = math.inf if args.speed == "max" else float(args.speed)
        return drive(args.map, args.seed, args.driver, args.render, speed)
    if args.bus == "hil" and args.channel is None:
        parser.error("--bus hil needs --channel")
    return echo(args.bus, args.channel)


if __name__ == "__main__":
    sys.exit(main())

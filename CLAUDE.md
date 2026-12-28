# auto-safety-hil-ecu

A self-driving car simulator that will use a real STM32 board as its safety computer. A learning project: simple, readable code matters more than speed.

- **Part A (now):** a Python simulator and a driver that learns with PyTorch, on the PC only.
- **Part B (later):** an STM32 on a CAN bus sits between the driver and the car. It checks every command and brakes on its own when it must. The model never runs on the STM32.

**Working today:** the simulator, sensors, window, Waymo scenes and a scripted driver. The firmware only echoes a CAN frame. **Not built yet:** the learned driver, training, and the safety rules.

## How a run flows
map file (YAML) → `load_map` → `World` → each 0.01 s step: driver gives `Controls` (gas, brake, steering) → car moves → collisions checked → sensors read → until the car arrives, hits something, leaves the road or runs out of time.

The planned driver is a model that reads the sensors and route and predicts a path. A plain tracker, not learned, turns the path into `Controls`.

## Layout
| Path | What it holds |
|---|---|
| `hilsim/world.py`, `car.py`, `things.py` | The world and its fixed step, the car's motion, and everything else in the world (buildings, people, traffic, recorded tracks) |
| `hilsim/path.py`, `geometry.py` | Polylines that roads and routes follow; 2D shape maths |
| `hilsim/sensors.py` | Lidar, radar, GNSS, IMU and wheel speeds. A new sensor is one new subclass |
| `hilsim/mapfile.py` | Loads and checks map files |
| `hilsim/drivers.py`, `drive.py` | The scripted driver; the one way to drive a run, with or without the window |
| `hilsim/window.py`, `start_menu.py`, `view.py`, `hud.py`, `pacing.py` | The window: its loop, start menu, map drawing, info cards and playback speed |
| `hilsim/waymo.py` | Turns Waymo files into map files |
| `hilsim/bus.py` | CAN bus: the C core on the PC (SIL) or a real adapter (HIL) |
| `can/vehicle_hil.dbc` | Every CAN message. The only place they are defined |
| `firmware/app/` | The safety computer's logic in plain C, with no hardware code |
| `firmware/rtos/` | FreeRTOS tasks and drivers |
| `firmware/tests/` | C tests, and the build of the C core for the PC |
| `tools/` | Code generators and the `run.bat` menu |

## File formats
- **Maps** (`maps/*.yaml`): metres, radians and m/s; x is east, y is north. `maps/town.yaml` is a commented example. Tables: `roads`, `lanes` (one-way), `markings`, `buildings`, `obstacles`, `pedestrians`, `vehicles`, `replays` (recorded tracks, one state per 0.1 s), `start`, `destination`, `route`.
- **Waymo scenes:** raw files go in `data/waymo/`, converted maps in `maps/local/`. The license forbids sharing them, so both are gitignored. Never commit them.

## Commands
```
uv sync                                            # add --group waymo or --group learn when needed
uv run python -m hilsim drive --render             # the window; without --render it runs headless
uv run --group waymo python -m hilsim import-waymo # new Waymo files to maps
uv run pytest -m "not hil"                         # tests that need no board
uv run ruff check . && uv run ruff format --check .
cmake -S firmware/tests -B build/host -G Ninja && cmake --build build/host && ctest --test-dir build/host --output-on-failure
```

## Rules
- The simulation never reads the clock, and all randomness comes from the seed: same seed and controls, same run.
- The window only reads the world. It never changes it.
- Units inside the code are SI. Every function has a one-line docstring in plain English.
- Write tests first for physics, collisions, scoring and the safety logic.
- Generated, never edited by hand: `firmware/generated/` (`tools/gen_codecs.py`), `hilsim/waymo_scenario_pb2.py` (`tools/gen_waymo_protos.py`), and CubeMX code outside `USER CODE` blocks.
- Nothing learned may ever override a safety brake.
- Commits: `type(scope): summary`, one change each, with its tests.

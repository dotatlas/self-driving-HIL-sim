# auto-safety-hil-ecu

A learning project: a car that learns to drive itself in a simulator, and later a real safety computer that watches every move.

It is built in two parts.

**Part 1: the simulator and the learning driver (PC only)**
- **A simple world:** one map with a road, sidewalks, buildings, obstacles and pedestrians who walk and cross. The map is stored as data, so new maps can be made later.
- **The car** has gas, brake and steering, and the stats a self-driving car needs about itself: speed, acceleration, steering angle, heading, position and more.
- **Its sensors:** a 360° lidar, a front radar, GPS, an IMU and wheel speeds. More can be added later.
- **The driver is a planner plus a tracker.** A PyTorch model reads the sensors and the route and predicts the path the car should take over the next few seconds. A plain tracker, not learned, turns that path into gas, brake and steering. Each attempt to reach a destination is a run: arriving scores well, hitting anything scores badly, and the model learns from many runs.
- **The window draws the predicted path** as a live line ahead of the car, separate from the route.
- **Training runs without a window by default,** much faster than real time. A top-down window can be turned on to watch a run: the car on the map, every stat and sensor value, and which run it is.

**Part 2: the safety computer (an STM32 on a real CAN bus)**
- The tracker's commands no longer go straight to the car. They go over a car network to an STM32 microcontroller, the safety computer.
- On its own fixed cycle, the STM32 checks the commands and the sensor data. A good command passes through; when the car gets too close, it brakes on its own. It reports every time it steps in, and each time counts against the run's score, so the driver learns to need it less. After it steps in, the next path starts from where the car really is.

## Try it

Today the simulator and the window work, with a scripted driver; the learning driver comes next. You need [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run python -m hilsim drive --render
```

On Windows, `run.bat` shows the same commands as a menu: pick "Watch a run". In the window, press Enter to start, and H during a run to see every key. Without `--render` the run plays with no window and prints how it ended.

## How training works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/training-dark.png">
  <img alt="Training: a seed picks a random start and goal on the map. Each step the simulator feeds the sensors, the PyTorch driver tries a move, the safety ECU (its C code on the PC) checks it, and the car moves. The score of each step goes to the trainer, which updates the driver. Many runs go in parallel with no window, and the finished driver is saved with a model card." src="docs/training.png">
</picture>

Training runs on the PC only, with no window, one run per CPU core and thousands of runs. Each run starts at a random spot with a random goal. The driver tries paths, the tracker drives each one, the score says how each step went (arriving is good, crashing is bad), and the trainer makes the better paths more likely. Every command first passes the safety ECU, here its C code running on the PC (SIL), so training stays fast.

## How a trained driver runs

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/running-dark.png">
  <img alt="Running: in the window's settings panel you pick the map, the driver, the seed, and the safety ECU. A route along the roads from the start to the goal feeds the simulator and gives the driver its next waypoints. The trained driver's request and the sensor readings go to the safety ECU, either the C code on the PC (SIL), the real STM32 over USB and CAN (HIL, the default), or both compared side by side. The final command moves the car, and the top-down window shows the map, every stat and the run." src="docs/running.png">
</picture>

In the window you pick the map, the driver, the seed and the safety ECU before a run. The route follows the roads from start to goal; the driver plans a path toward its next waypoints, and the tracker steers along it. The safety ECU is the real STM32 by default (HIL). Tick SIL to use the PC copy instead, or tick both to compare their decisions step by step. The car obeys only the ECU's final command, and every time the ECU steps in, the run scores lower.

## License
MIT, see [LICENSE](LICENSE). Third-party code keeps its own license.

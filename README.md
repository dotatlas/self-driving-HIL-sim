# auto-safety-hil-ecu

Self driving car sim that uses an stm32 as a safety emergency stop computer and uses waymo open motion dataset for creating the scanerios I train the ml model on

## Waymo scenes

The Waymo data is not in this repo: its license does not allow sharing it. To use it after cloning:

1. Sign up at [waymo.com/open](https://waymo.com/open) and accept the license.
2. Put one or more Waymo Open Motion Dataset **scenario** files (v1.3.1, uncompressed) in `data/waymo/`. One file is enough (about 270 MB, a few hundred scenes), for example:
   ```
   gcloud storage cp gs://waymo_open_dataset_motion_v_1_3_1/uncompressed/scenario/validation/validation.tfrecord-00000-of-00150 data/waymo/
   ```
3. Run `uv sync --group waymo`.
4. Start the window (`uv run python -m hilsim drive --render`) and press **Import Waymo scenes**. The scenes are saved as maps in `maps/local/`. Then set the map to "waymo scenes" and pick one with the arrows, or type part of its name.

Without the window: `uv run --group waymo python -m hilsim import-waymo`.

`data/` and `maps/local/` are gitignored, so the data never gets committed.

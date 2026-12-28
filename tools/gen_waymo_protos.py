"""Compile the trimmed Waymo scene format (hilsim/waymo_scenario.proto) into Python.

Run it after changing the .proto: uv run --group waymo python tools/gen_waymo_protos.py
"""

import sys
from pathlib import Path

from grpc_tools import protoc

HILSIM = Path(__file__).resolve().parent.parent / "hilsim"


def main() -> int:
    """Write hilsim/waymo_scenario_pb2.py next to the .proto. Return protoc's exit code."""
    args = ["protoc", f"-I{HILSIM}", f"--python_out={HILSIM}", str(HILSIM / "waymo_scenario.proto")]
    return protoc.main(args)


if __name__ == "__main__":
    sys.exit(main())

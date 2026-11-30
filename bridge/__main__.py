"""python -m bridge --config bridge/config/line_v0.toml"""
from __future__ import annotations

import argparse
import logging
import time

from . import settings
from .app import Bridge


def main() -> None:
    p = argparse.ArgumentParser(prog="bridge", description="2A line bridge (docs/bridge-plan.md)")
    p.add_argument("--config", default="bridge/config/line_v0.toml")
    p.add_argument("--no-sim", action="store_true", help="do not start the simulated PLC even if [sim] enabled")
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = settings.load(args.config)
    if args.no_sim:
        cfg.setdefault("sim", {})["enabled"] = False
    bridge = Bridge(cfg)
    bridge.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        bridge.stop()


if __name__ == "__main__":
    main()

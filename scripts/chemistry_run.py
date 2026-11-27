"""Run the curated PhysicsSim chemistry experiments and write a portable record."""
import argparse
import json
from pathlib import Path

import chemistry_run_record as runs
from chemistry_workspace import make_model, packet, publish_new, restore, restore_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", default="", help="native library for models that require one")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--config", type=Path)
    source.add_argument("--resume", type=Path)
    parser.add_argument("--steps", type=int, default=0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 0 <= args.steps <= 1000000:
        parser.error("steps must be between 0 and 1000000")

    try:
        value = json.loads((args.config or args.resume).read_text())
        if args.resume and value.get("schema") == runs.SCHEMA:
            model, history = restore_run(args.library, value)
        else:
            model = (restore(args.library, value) if args.resume else
                     make_model(args.library, value))
            history = runs.start_history(model.config, model.report())
        runs.advance(model, args.steps, history)
        publish_new(args.output, runs.record(packet(model), history))
    except (ValueError, KeyError, TypeError, OSError, OverflowError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

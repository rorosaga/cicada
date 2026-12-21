"""Turn the training record on or off on this computer (ruling 115, G283, `services/training_record`).

    api/.venv/bin/python -m api.scripts.training_record on | off | status | wipe

What Cicada asks its models and what they answer, sealed, in ``$CICADA_HOME/training-record``. ``off`` keeps what was
written; ``wipe`` deletes it and its key. A running backend follows the switch from its next call.
"""
from __future__ import annotations

import argparse
import json

from api.services import training_record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=("on", "off", "status", "wipe"))
    action = parser.parse_args(argv).action
    result = {"on": training_record.turn_on, "off": training_record.turn_off, "status": training_record.status,
              "wipe": training_record.wipe}[action]()
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

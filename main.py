#!/usr/bin/env python3
"""Entry point for the 6-hour Solana memecoin paper-trading bot.

Reads the agent-fun/replay/v2 harness protocol on stdin (hello, batch,
done) and writes orders as JSON lines on stdout. All decisions live in
strategy.py; this file only wires the protocol.

Run locally with the kit's makefun-bot package on the path:
    python3 -P -s main.py
The grader invokes `python3 -P -s /bot/main.py` with PYTHONHASHSEED=0.
With -P the script's own directory is off sys.path, so this file puts both
its own directory (for strategy.py) and vendor/ (for makefun_bot.py) on
sys.path before importing either.
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.join(_HERE, "vendor"))

import makefun_bot  # noqa: E402
from strategy import create_strategy  # noqa: E402


def main():
    makefun_bot.run(create_strategy())


if __name__ == "__main__":
    main()

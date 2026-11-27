#!/usr/bin/env python3
"""Write skills/*/references/traps.md from data/traps.json (--check only compares)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dvrkit.traps import main

raise SystemExit(main())

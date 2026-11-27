#!/usr/bin/env python3
"""Regenerate data/api_classes.json from the installed Resolve stubs (--check only compares)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dvrkit.api_classes import main

raise SystemExit(main())

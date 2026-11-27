#!/usr/bin/env python3
"""Pins the OpenAPI documents of the endpoints in data/models.json; see falkit.schemas_pin."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from falkit.schemas_pin import main

if __name__ == "__main__":
    raise SystemExit(main())

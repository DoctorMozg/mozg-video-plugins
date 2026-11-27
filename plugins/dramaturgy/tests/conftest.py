"""Fixtures shared by the dramakit tests; a factory takes keyword changes to its valid default."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# The repository's pytest settings leave this folder off the path, and the tests share helpers.
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Pytest refuses plugins listed in a conftest below the root and takes a fixture by the name it has
# in this module, so the fixtures of each theme are imported here.
from fixtures_catalog import make_catalog, shipped_catalog  # noqa: F401
from fixtures_cli import broken_load, broken_pack, make_sources, run_dramakit  # noqa: F401
from fixtures_clip import plan_of  # noqa: F401
from fixtures_families import (  # noqa: F401
    faces_catalog,
    families_json,
    make_camera,
    make_faces,
    make_families,
    make_params,
    make_template,
    shipped_families,
    small_families,
)
from fixtures_names import (  # noqa: F401
    make_name_list,
    make_name_set,
    names_json,
    shipped_names,
    small_names,
)
from fixtures_package import (  # noqa: F401
    check_package,
    examples_dir,
    harbour,
    kitchen,
    make_document,
    make_package,
    make_subject,
    package_errors,
    package_schema,
    package_validator,
    suite_example,
    write_package,
)
from fixtures_profiles import (  # noqa: F401
    make_generator,
    make_voice,
    profile_files,
    profile_pack,
    shipped_profiles,
    small_profiles,
)
from fixtures_rates import (  # noqa: F401
    make_pack,
    make_rate,
    rates_json,
    shipped_pack,
    shipped_rates_text,
    small_pack,
)
from fixtures_review import review_json, small_review  # noqa: F401
from fixtures_rules import (  # noqa: F401
    make_check_rule,
    make_evidence,
    make_finding,
    make_issue,
    make_registry,
    make_rule,
    registry_json,
    shipped_registry,
    shipped_text,
    small_registry,
    today,
)
from fixtures_script import make_element, make_script, odd_text  # noqa: F401


@pytest.fixture(autouse=True)
def no_disk_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    # A real fsync waits for the disk on every atomic write; fstat still refuses a bad descriptor.
    monkeypatch.setattr(os, "fsync", os.fstat)

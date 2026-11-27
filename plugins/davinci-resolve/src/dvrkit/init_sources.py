"""What the init tools read, gathered in one place so that tests need no machine."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dvrkit.doctor import Doctor, Probes
from dvrkit.text_files import OptionalReader, read_optional_text


@dataclass(frozen=True)
class InitSources:
    """The doctor, the file reader, the environment and the project the tools work on."""

    doctor: Doctor
    read: OptionalReader
    env: Mapping[str, str]
    project_dir: Path

    def __post_init__(self) -> None:
        if not self.project_dir.is_absolute():
            raise ValueError(f"project_dir must be an absolute path, got {str(self.project_dir)!r}")

    @classmethod
    def system(cls, project_dir: Path) -> InitSources:
        return cls(Doctor(Probes.system()), read_optional_text, os.environ, project_dir)

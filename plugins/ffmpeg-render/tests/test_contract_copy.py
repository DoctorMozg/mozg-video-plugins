from __future__ import annotations

from ffkit.manifest import SUPPORTED_MAJOR, shipped_contract_version


def test_the_shipped_contract_is_a_major_version_the_reader_was_written_for() -> None:
    # A major bump of the contract is a change of shape: ffkit's reader must be revisited first.
    assert shipped_contract_version().split(".")[0] == SUPPORTED_MAJOR

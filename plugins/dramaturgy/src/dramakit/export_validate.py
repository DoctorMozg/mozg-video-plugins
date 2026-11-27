"""The last step of an export: the document must fit the contract of the plugin that reads it."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping

from dramakit.contract_schema import bundled_contract
from dramakit.export_model import WHOLE_PACKAGE, ExportKind, JsonObject, Tally

LOG = logging.getLogger(__name__)

# The entry of a section that a schema path starts with, such as `requests[3]` of `requests[3].id`.
_ENTRY = re.compile(r"[a-z_]+\[[0-9]+\]")


def fit_to_contract(
    kind: ExportKind, document: JsonObject, origins: Mapping[str, str], tally: Tally
) -> None:
    """Adds a problem for each way the document breaks its contract, at the part of the package
    the entry came from; a break means the mapping has a fault, since it checks what it can first.
    """
    found = bundled_contract(kind.value).validate(document)
    LOG.debug("%s export: %d breaks of the contract", kind.value, len(found))
    for each in found:
        entry = _ENTRY.match(each.path)
        where = origins.get(entry.group(0), WHOLE_PACKAGE) if entry else WHOLE_PACKAGE
        tally.problem(
            where,
            f"the {kind.value} export breaks its contract at {each.path or 'the document'}: "
            f"{each.message}",
        )

"""What the plan commands read besides their command line."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from falkit.clock import Today
from falkit.fetch_process import ProcessRunner, SubprocessRunner
from falkit.journal_store import Journal, JournalFactory
from falkit.ledger import Ledger, LedgerFactory
from falkit.models import Models, ModelsFactory
from falkit.plan_offers import PlanOffers
from falkit.plan_schema import SchemasFactory
from falkit.schemas import PinnedSchemas
from falkit.upload_records import UploadRecords, UploadRecordsFactory

if TYPE_CHECKING:
    from falkit.face_models import FaceModels

RunnerFactory = Callable[[], ProcessRunner]
FacesFactory = Callable[[], "FaceModels"]


def shipped_faces() -> FaceModels:
    """YuNet and AuraFace from the weights cache, fetched once from their pinned hosts."""
    # Imported here: of the plan commands only the judge reads faces, and only for some edits.
    from falkit.face_models import open_face_models
    from falkit.fetch_http import UrllibTransport
    from falkit.ml_weights import WeightsCache, weights_home

    return open_face_models(WeightsCache(weights_home(), UrllibTransport()))


@dataclass(frozen=True)
class PlanSources:
    """Each part is opened only when a run needs it, so a wrong option fails before any of them."""

    models: ModelsFactory = Models.load
    ledger: LedgerFactory = Ledger.at_default_home
    schemas: SchemasFactory = PinnedSchemas
    today: Today | None = None
    uploads: UploadRecordsFactory = UploadRecords.at_default_home
    runner: RunnerFactory = SubprocessRunner
    faces: FacesFactory = shipped_faces
    journal: JournalFactory = Journal.at_default_home
    offers: Callable[[], PlanOffers] = PlanOffers.at_default_home

"""What a check reads: the package, the script it points to and the data the plugin ships."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

from dramakit.catalog import Catalog
from dramakit.errors import Unavailable as Unavailable  # re-exported: the checks import it here
from dramakit.families import FamilyParams, Template
from dramakit.findings import Issue
from dramakit.fountain import Script
from dramakit.package import Brief, Package
from dramakit.package_artifact import Artifact
from dramakit.package_source import PackageSource
from dramakit.profile_base import Profile
from dramakit.profiles import GeneratorProfile, VoiceProfile
from dramakit.profiles_media import ImageProfile, MusicProfile
from dramakit.stages import SCRIPT_PART, writer_of

if TYPE_CHECKING:
    # The facts read the staged package, which raises Unavailable.
    from dramakit.cut_checks import CutFacts
    from dramakit.footage_files import FileFacts
    from dramakit.series_subject import CanonFacts

_REVISIONED = re.compile(r"(?P<name>[^@\s]+)@(?P<revision>[0-9]+)")

P = TypeVar("P", bound=Profile)


def unread_script() -> str:
    """Why a check has no Fountain script: the run stops before the stage that writes it."""
    return f"the Fountain script is not read yet: {writer_of(SCRIPT_PART).label} writes it"


def profile_name(ref: str | None) -> str | None:
    """The name in a reference such as `seedance-2.5@1`, or None when the brief names none."""
    return None if ref is None else ref.partition("@")[0]


def split_reference(ref: str | None, what: str) -> tuple[str, int]:
    """Name and revision of a reference such as `seedance-2.5@1`; `what` names it in a refusal."""
    if ref is None:
        raise Unavailable(f"the brief names no {what}")
    found = _REVISIONED.fullmatch(ref)
    if found is None:
        raise Unavailable(f"the {what} {ref!r} is not written as a name, @ and a revision number")
    return found["name"], int(found["revision"])


@dataclass(frozen=True)
class Subject:
    """One package under check; a lookup that fails says why the check cannot run."""

    package: Package
    # None while the stage that writes the script is still ahead; see `script`.
    fountain: Script | None
    catalog: Catalog
    # What the file system said of the clip files; None unless the run asked, as a check cannot ask.
    files: FileFacts | None = None
    # The package file as JSON and the hash of the script file, read by the command, not the check.
    source: PackageSource | None = None
    # The ids of the rules a reviewer decides; the registry knows them and a check cannot ask it.
    judged: frozenset[str] | None = None
    # What a reviewer reads of the package, to hold the quotes of recorded findings to it.
    artifact: Artifact | None = None
    # The checks of this run by their names in the registry; None when a check is called alone.
    scheduled: frozenset[str] | None = None
    # The bound cut and its measured motion; None unless the run was given a cut to read.
    cut: CutFacts | None = None
    # The canon of the episode's series; None unless the run read the bible the brief names.
    canon: CanonFacts | None = None

    def runs(self, check: str) -> bool:
        """Whether this run also puts the package to the check, so that another can leave to it
        a fault it tells.
        """
        return self.scheduled is not None and check in self.scheduled

    @property
    def script(self) -> Script:
        if self.fountain is None:
            raise Unavailable(unread_script())
        return self.fountain

    @property
    def bound(self) -> CutFacts:
        if self.cut is None:
            raise Unavailable(
                "no bound cut is read in this run; the cut checks read one that dvr-manifest bind "
                "wrote"
            )
        return self.cut

    @property
    def series(self) -> CanonFacts:
        if self.canon is None:
            link = self.brief.series
            if link is None:
                raise Unavailable("the brief names no series")
            raise Unavailable(f"the series bible {link.bible} is not read in this run")
        return self.canon

    @property
    def brief(self) -> Brief:
        return self.package.brief

    @property
    def params(self) -> FamilyParams:
        try:
            return self.catalog.families.params_of(self.brief.family)
        except ValueError as error:
            raise Unavailable(str(error)) from error

    @property
    def template(self) -> Template:
        name, revision = split_reference(self.brief.structure_template, "structure template")
        found = self.catalog.families.template(name, revision)
        if found is None:
            raise Unavailable(
                f"the structure template {name}@{revision} is not one the plugin ships"
            )
        return found

    @property
    def generator(self) -> GeneratorProfile:
        return self._profile(
            self.brief.generator_profile, "generator profile", self.catalog.profiles.generator
        )

    @property
    def voice(self) -> VoiceProfile:
        return self._profile(self.brief.voice_profile, "voice profile", self.catalog.profiles.voice)

    @property
    def image(self) -> ImageProfile:
        return self._profile(self.brief.image_profile, "image profile", self.catalog.profiles.image)

    @property
    def music(self) -> MusicProfile:
        return self._profile(self.brief.music_profile, "music profile", self.catalog.profiles.music)

    @staticmethod
    def _profile(ref: str | None, what: str, find: Callable[[str, int], P]) -> P:
        name, revision = split_reference(ref, what)
        try:
            return find(name, revision)
        except ValueError as error:
            raise Unavailable(str(error)) from error


# A check reads the subject and returns what is wrong; the rule it serves gives the issues a tier.
Evaluator = Callable[[Subject], list[Issue]]

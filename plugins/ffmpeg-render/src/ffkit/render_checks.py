"""Verification shared by ffkit render and standalone verify."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ffkit import cuts_cli
from ffkit.assfile import StyleSheet
from ffkit.captionfaces import caption_face_findings
from ffkit.captionplaces import CaptionPlaces
from ffkit.manifest import Manifest
from ffkit.manifestcaptions import CaptionBand, caption_bands
from ffkit.plan import RenderPlan
from ffkit.verify import Finding, Verifier, check_logo_sizes, check_reel_captions


@dataclass(frozen=True)
class ArtifactChecks:
    findings: list[Finding]
    coverage: dict[str, str]


@dataclass(frozen=True)
class RenderChecks:
    plan: RenderPlan
    verifier: Verifier
    cards: Sequence[tuple[float, float]]
    timeline_findings: list[Finding]
    bands: Sequence[CaptionBand]
    has_logos: bool
    is_reel: bool

    def check(self, path: Path, target_lufs: float | None = None) -> ArtifactChecks:
        findings = self.verifier.verify(path, self.plan, target_lufs, cards=self.cards)
        codes = {finding.code for finding in findings}
        has_picture = "no_video" not in codes
        coverage = {
            "streams": "checked",
            "picture": "checked" if has_picture else "no video stream",
            "loudness": "no audio stream" if "no_audio" in codes else "checked",
            "logo_size": "checked" if self.has_logos else "no logo cues",
            "reel_rules": "checked" if self.is_reel else "assembly manifest",
        }
        findings += self.timeline_findings
        if self.bands and has_picture:
            faces = caption_face_findings(path, (self.plan.width, self.plan.height), self.bands)
            skipped = next((f for f in faces if f.code == "caption_faces_unchecked"), None)
            coverage["caption_faces"] = skipped.message if skipped else "caption midpoints checked"
            findings += faces
        else:
            coverage["caption_faces"] = "no video stream" if self.bands else "no manifest captions"
        return ArtifactChecks(findings, coverage)


def checks_for(
    plan: RenderPlan,
    verifier: Verifier,
    cards: Sequence[tuple[float, float]],
    *,
    source: Path,
    manifest: Manifest | None,
    places: CaptionPlaces | None,
) -> RenderChecks:
    if manifest is None:
        findings = check_reel_captions(plan) + cuts_cli.voice_cut_findings(source, plan)
        return RenderChecks(plan, verifier, cards, findings, (), False, True)
    findings = check_logo_sizes(manifest.logo_cues, plan.width, plan.height)
    bands = caption_bands(manifest, plan, StyleSheet.load(), places) if manifest.captions else ()
    return RenderChecks(plan, verifier, cards, findings, bands, bool(manifest.logo_cues), False)

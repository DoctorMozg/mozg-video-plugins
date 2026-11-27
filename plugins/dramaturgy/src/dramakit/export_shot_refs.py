"""The media a video request takes in: plates, the end of the shot before, the voice, and the
first and last frame."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from types import MappingProxyType

from dramakit.export_context import PlanContext
from dramakit.export_eyeline import gazes_of
from dramakit.export_first_frame import (
    NoTakeEnd,
    opens_on_a_picture,
    opens_on_a_take,
    take_end_of,
)
from dramakit.export_h3_words import GENTLE_MOVE, is_h3
from dramakit.export_index import Indexed
from dramakit.export_plates import PlateMarker, Plates
from dramakit.export_refs import MediaRef, MediaRefs, RefKind
from dramakit.export_shows import Placed
from dramakit.export_speech import Speech
from dramakit.export_text import text_or_none, tidy_number
from dramakit.export_tightness import is_tight, leaves_set_unseen
from dramakit.export_video_prompt import Reach, ShotView, VoiceRef, Wearing
from dramakit.face_views import face_views_in, stand_in_view
from dramakit.package import Asset, Camera, Character, Look, NarrationLine, Shot
from dramakit.package_terms import AudioContent, CueKind, Face, Provision, Transition
from dramakit.place_setting import setting_of
from dramakit.place_view import PlaceView
from dramakit.plan_sight import unseen_from
from dramakit.profiles import GeneratorProfile
from dramakit.shot_last_frame import last_frame_form
from dramakit.shot_list import ListedShot
from dramakit.shot_picture import Pictured, PictureKind, ShotPicture, picture_of
from dramakit.shot_positions import Held
from dramakit.shot_states import ActiveState, active_state, changed_text, look_in_state
from dramakit.shot_subjects import ShotSubjects, subjects_of
from dramakit.text import spelling_key

LOG = logging.getLogger(__name__)


def _gentle(shot: Shot) -> Shot:
    """The shot with its still camera swapped for a gentle move: a locked camera drifts in about
    a quarter of the takes anyway, so a hold is asked for only where the cut depends on it.
    """
    assert shot.camera is not None
    LOG.debug("shot %s needs no fixed frame, so its take asks for a %s", shot.id, GENTLE_MOVE)
    return replace(shot, camera=replace(shot.camera, movement=GENTLE_MOVE))


@dataclass
class VideoKit:
    """What the video requests of one plan share: the profile, and the clips made so far."""

    profile: GeneratorProfile
    tier: str
    plates: Plates
    speech: Speech
    # The speech request of each character's first voiced line, by character id.
    first_lines: Mapping[str, str]
    # By the place of a shot in the shot list, the subjects its scene has put somewhere by then.
    held: Mapping[int, tuple[Held, ...]] = field(default_factory=lambda: MappingProxyType({}))
    # The id of the video request of each shot made so far, which a later shot takes the end of.
    clips: dict[str, str] = field(default_factory=dict)
    # The shots that had problems, so a shot that continues from one can say why it cannot.
    failed: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class ShotReferences:
    """A shot as the prompt says it, and the references that go with it in the order sent."""

    view: ShotView
    refs: MediaRefs
    # The picture the take opens on; it is no reference, so a shot with one sends no reference.
    first_frame: PlateMarker | None = None
    # The picture the take ends on, which goes beside the first frame and is no reference either.
    last_frame: PlateMarker | None = None
    # The lip-sync lines whose voice goes as the target audio, where the generator makes no
    # speech of its own; the voice is no reference either.
    target_voices: tuple[Indexed[NarrationLine], ...] = ()
    # Who and what the picture of the shot shows, which the request states for the judge.
    picture: ShotPicture = field(kw_only=True)
    # The markers of the pictures the request sends of each person, by the character's id.
    person_pictures: Mapping[str, tuple[str, ...]] = field(kw_only=True)


def collect_references(ctx: PlanContext, kit: VideoKit, listed: ListedShot) -> ShotReferences:
    """Gathers the references of a shot and checks them against what the generator takes."""
    return _Collector(ctx, kit, listed).collect()


def _pictures_sent(
    picture: ShotPicture, subject_refs: Mapping[str, tuple[MediaRef, ...]]
) -> Mapping[str, tuple[str, ...]]:
    """The markers of the pictures the request sends of each person."""
    sent = {
        each.character.id: tuple(ref.marker for ref in subject_refs.get(each.character.id, ()))
        for each in picture.people
    }
    return MappingProxyType(sent)


class _Collector:
    def __init__(self, ctx: PlanContext, kit: VideoKit, listed: ListedShot) -> None:
        self._ctx = ctx
        self._kit = kit
        self._shot = listed.shot
        self._place_in_list = listed.position
        self._path = listed.path
        self._refs = MediaRefs(kit.profile.request)
        # The frame carries the subjects, so their plates would be sent twice.
        self._on_frame = opens_on_a_picture(listed.shot)
        self._target_voices: list[Indexed[NarrationLine]] = []
        self._tight = False
        self._picture: ShotPicture | None = None

    def collect(self) -> ShotReferences:
        ctx, shot = self._ctx, self._shot
        in_shot = subjects_of(ctx.package, shot)
        picture = picture_of(ctx.package, shot, PictureKind.TAKE)
        self._picture = picture
        close_sizes = ctx.subject.catalog.families.camera.close_sizes
        self._tight = is_tight(shot, close_sizes, picture.people)
        place, characters, props = in_shot.location, in_shot.characters, in_shot.props
        place_view: PlaceView | None = None
        location_refs: tuple[MediaRef, ...] = ()
        # H3 takes the face from the first picture it is sent, so the people come before the place.
        people_first = is_h3(self._kit.profile.endpoints.reference_to_video)
        subject_refs, wearing = self._subject_plates(in_shot) if people_first else ({}, {})
        if place is not None:
            setting, seen_from = self._setting(place.id)
            if leaves_set_unseen(shot, self._tight, seen_from):
                self._leave_out_wide(setting)
                setting, seen_from = [], None
            location_refs = self._plates_among(setting)
            place_view = None if self._on_frame else seen_from
        if not people_first:
            subject_refs, wearing = self._subject_plates(in_shot)
        tail = self._tail()
        voices = self._voices()
        frame = (
            self._take_end()
            if opens_on_a_take(self._shot)
            else self._frame_named(self._shot.first_frame, "first_frame")
        )
        last = self._last_frame()
        # After every other reference, so that a view with no room left is the one left out.
        for who, face in self._face_views(subject_refs).items():
            subject_refs[who] = (*subject_refs.get(who, ()), face)
        self._check()
        staged = () if shot.staging is None else shot.staging.subjects
        names = {each.id: ctx.index.name_of(each.id) or each.id for each in staged}
        still = self._still_camera()
        required = still and shot.camera is not None and self._hold_required(shot.camera)
        view = ShotView(
            shot=shot if required or not still else _gentle(shot),
            style_line=ctx.brief.style_line,
            location=place,
            location_refs=location_refs,
            place_view=place_view,
            characters=characters,
            props=props,
            subject_refs=MappingProxyType(subject_refs),
            tail=tail,
            voices=voices,
            sounds=self._sounds(),
            names=MappingProxyType(names),
            wearing=MappingProxyType(wearing),
            becoming=MappingProxyType(self._becoming(characters)),
            placed=MappingProxyType(self._placed(in_shot)),
            still_camera=still,
            hold_required=required,
            close_camera=self._close_camera(),
            tight=self._tight,
            reach=self._reach(),
            vocals_only=self._vocals_only(),
            picture=picture,
            h3_words=people_first,
            identity=MappingProxyType(self._identity(characters, subject_refs)),
            gazes=gazes_of(shot, lambda each: ctx.index.name_of(each) or each),
            unseen=unseen_from(ctx.package, shot.place_view),
        )
        return ShotReferences(
            view,
            self._refs,
            frame,
            last,
            tuple(self._target_voices),
            picture=picture,
            person_pictures=self._person_pictures(picture, subject_refs),
        )

    def _leave_out_wide(self, setting: Sequence[Indexed[Asset]]) -> None:
        """A tight shot is told its place in words: a picture of the place that is no close view
        would bring its wide framing into the take.
        """
        for each in setting:
            self._ctx.tally.leave_out(
                each.path,
                f"not sent with shot {self._shot.id}: the shot is held tight, and a picture of "
                "its place that is no close view would bring its wide framing into the take; with "
                "no picture of its set the take invents one, which `falkit plan check` refuses, "
                "so give the place a close view or open the shot on a first frame drawn over the "
                "plate",
            )

    def _person_pictures(
        self, picture: ShotPicture, subject_refs: Mapping[str, tuple[MediaRef, ...]]
    ) -> Mapping[str, tuple[str, ...]]:
        """The pictures that show each person: those the request sends, or for a take on a first
        frame, which sends no plate, those the frame was drawn from, else the person's own.
        """
        views = face_views_in(self._ctx.package, self._shot)
        if not self._on_frame:
            sent = _pictures_sent(picture, subject_refs)
            # A sheet a tight shot leaves out still tells the judge whom the picture is of.
            return MappingProxyType(
                {
                    each.character.id: sent[each.character.id] or self._own_pictures(each, views)
                    for each in picture.people
                }
            )
        drawn_from = self._kit.plates.pictures.get(self._shot.first_frame or "", {})
        found: dict[str, tuple[str, ...]] = {}
        for each in picture.people:
            named = tuple(drawn_from.get(each.character.id, ()))
            if not named:
                LOG.debug(
                    "shot %s: its first frame was drawn from no picture of %s, so the plan's own "
                    "are named",
                    self._shot.id,
                    each.character.id,
                )
            found[each.character.id] = named or self._own_pictures(each, views)
        return MappingProxyType(found)

    def _own_pictures(self, each: Pictured, views: Mapping[str, Asset]) -> tuple[str, ...]:
        """The plates of a person, as a take that sends references would send them: those of the
        look they wear when it has some, else their own, then the face view that fits the staging.
        """
        worn = self._markers_of(each.look.id) if each.look is not None else ()
        plates = worn or self._markers_of(each.character.id)
        view = views.get(each.character.id)
        shown = None if view is None else self._kit.plates.markers.get(view.id)
        return tuple(plate.marker for plate in (*plates, *(() if shown is None else (shown,))))

    def _still_camera(self) -> bool:
        camera = self._shot.camera
        words = self._ctx.subject.catalog.families.camera
        return camera is not None and words.is_still(camera.movement)

    def _hold_required(self, camera: Camera) -> bool:
        """The shot says so, or the package puts an insert, a cut-in or an overlay over it: a
        slow push-in under a layer that was placed against a fixed frame would not line up.
        """
        if camera.hold_required:
            return True
        package, shot_id = self._ctx.package, self._shot.id
        covered = any(each.insert_over == shot_id for each in package.shots) or any(
            each.shot_id == shot_id for each in package.overlays
        )
        if covered:
            LOG.info("shot %s has something over it, so its camera is held", shot_id)
        return covered

    def _close_camera(self) -> bool:
        """Whether the shot is held at one of the close sizes, however the size is spelled."""
        camera = self._shot.camera
        if camera is None or camera.size is None:
            return False
        close = self._ctx.subject.catalog.families.camera.close_sizes
        return spelling_key(camera.size) in {spelling_key(word) for word in close}

    def _reach(self) -> Reach | None:
        """Wide at one of the wide sizes of a face, near at any other size of the vocabulary."""
        camera = self._shot.camera
        if camera is None or camera.size is None:
            return None
        families = self._ctx.subject.catalog.families
        size = spelling_key(camera.size)
        if size in {spelling_key(word) for word in families.faces.wide_sizes}:
            return Reach.WIDE
        if size in {spelling_key(word) for word in families.camera.sizes}:
            return Reach.NEAR
        return None

    def _vocals_only(self) -> bool:
        """Whether the take is made against the vocal stem, which a song made against carries."""
        song = self._ctx.brief.song
        return self._shot.song_sync and song is not None and song.vocal_stem is not None

    def _subject_plates(
        self, in_shot: ShotSubjects
    ) -> tuple[dict[str, tuple[MediaRef, ...]], dict[str, Wearing]]:
        """The plates of the characters then the props; a look with plates replaces its wearer's."""
        refs: dict[str, tuple[MediaRef, ...]] = {}
        wearing: dict[str, Wearing] = {}
        for character in in_shot.characters:
            look = in_shot.looks.get(character.id)
            state = self._state_sent(character)
            if state is not None:
                look = look_in_state(character, look, state.started)
            if self._sheets_stay_out(character):
                refs[character.id] = ()
                if look is not None:
                    wearing[character.id] = Wearing(look, has_plate=False)
                continue
            if look is None:
                refs[character.id] = self._plates_of(character.id)
                continue
            # The master is added first so that it is the first picture sent of the person.
            master = self._master_of(character)
            look_refs = self._state_plate(state) if state else self._plates_of(look.id)
            wearing[character.id] = Wearing(look, has_plate=bool(look_refs))
            if not look_refs:
                refs[character.id] = self._plates_of_wearer(character, look)
                continue
            # The face comes from the master and the clothes from the look plate.
            refs[character.id] = (*master, *look_refs)
        refs.update({each.id: self._plates_of(each.id) for each in in_shot.props})
        return refs, wearing

    def _state_sent(self, character: Character) -> ActiveState | None:
        """The state whose plate the shot sends in place of the old plates of the character."""
        state = active_state(self._ctx.package, self._shot, character.id)
        return state if state is not None and state.sends_plate else None

    def _state_plate(self, state: ActiveState) -> tuple[MediaRef, ...]:
        found = self._ctx.index.asset_named(state.plate)
        return () if found is None else self._plates_among([found])

    def _becoming(self, characters: Sequence[Character]) -> dict[str, str]:
        """What the shot that starts a state changes about each character, for its ending."""
        found: dict[str, str] = {}
        for character in characters:
            state = active_state(self._ctx.package, self._shot, character.id)
            text = changed_text(state.started.changes) if state and state.starts else None
            if text is not None:
                found[character.name] = text
        return found

    def _identity(
        self, characters: Sequence[Character], sent: Mapping[str, tuple[MediaRef, ...]]
    ) -> dict[str, MediaRef]:
        """The reference that fixes each person's face, for the people whose master is sent."""
        found: dict[str, MediaRef] = {}
        for character in characters:
            marker = self._kit.plates.identity.get(character.id)
            ref = next((each for each in sent.get(character.id, ()) if each.marker == marker), None)
            if ref is not None:
                found[character.id] = ref
        return found

    def _master_of(self, character: Character) -> tuple[MediaRef, ...]:
        """The picture that fixes the face of a person, as a reference, when the plan names one."""
        master = self._ctx.package.identity_master(character.id)
        if master is None:
            return ()
        return self._plates_among(
            [a for a in self._ctx.index.assets_of(character.id) if a.part.id == master.id]
        )

    def _sheets_stay_out(self, character: Character) -> bool:
        """Whether a tight shot sends none of the sheets of a person: their face is cut off by the
        frame, or a face view goes in their place. A face seen with no view keeps the sheet, which
        is told, since the sheet shows a whole figure.
        """
        if not self._tight or self._on_frame or self._picture is None:
            return False
        shown = next(
            (each for each in self._picture.people if each.character.id == character.id), None
        )
        if shown is not None and shown.face is Face.OUT_OF_FRAME:
            reason = "their face is out of frame, so a sheet of the whole figure would be drawn"
        elif character.id in face_views_in(self._ctx.package, self._shot):
            reason = "a face view of them goes in its place"
        else:
            self._ctx.tally.note(
                self._path,
                f"{self._ctx.index.name_of(character.id) or character.id} goes to a tight shot "
                "with a sheet of the whole figure; a face view (dramakit faces crop) would keep "
                "the picture to the face",
            )
            return False
        for each in self._ctx.index.assets_of(character.id):
            self._ctx.tally.leave_out(each.path, f"not sent with shot {self._shot.id}: {reason}")
        return True

    def _plates_of_wearer(self, character: Character, look: Look) -> tuple[MediaRef, ...]:
        """The plates of a character whose look has none, which show other clothes than the look."""
        LOG.debug(
            "shot %s: look %s has no plate, so %s goes with its own plates",
            self._shot.id,
            look.id,
            character.id,
        )
        return self._plates_of(character.id)

    def _placed(self, in_shot: ShotSubjects) -> dict[str, Placed]:
        """The subjects of the shot that are held somewhere, with their names."""
        people = {each.id for each in in_shot.characters}
        shown = {*people, *(each.id for each in in_shot.props)}
        moved = {entry.id for entry in self._shot.positions}
        return {
            each.subject: Placed(
                self._ctx.index.name_of(each.subject) or each.subject,
                each.at,
                self._holder(each, people, moved),
            )
            for each in self._kit.held.get(self._place_in_list, ())
            if each.subject in shown
        }

    def _holder(self, held: Held, people: set[str], moved: set[str]) -> str | None:
        """The person whose hand keeps the subject all through the shot: shown, and the shot does
        not move it, since a prop put down on purpose would read as one that vanished."""
        if held.by is None or held.by not in people or held.subject in moved:
            return None
        return self._ctx.index.name_of(held.by) or held.by

    def _setting(self, place_id: str) -> tuple[list[Indexed[Asset]], PlaceView | None]:
        """The plates of the place this shot is sent, and the view they are; a view the shot names
        that is none is a problem.
        """
        indexed = {each.part.id: each for each in self._ctx.index.assets_of(place_id)}
        chosen = setting_of(
            [each.part for each in indexed.values()],
            self._shot,
            self._ctx.subject.catalog.families,
        )
        if chosen.refusal is not None:
            self._ctx.tally.problem(f"{self._path}.place_view", chosen.refusal)
        return [indexed[each.id] for each in chosen.plates], chosen.view

    def _plates_of(self, subject_id: str) -> tuple[MediaRef, ...]:
        """The pictures of a subject the request sends, in package order, the one that fixes a
        person's face first.
        """
        assets = self._ctx.index.assets_of(subject_id)
        return self._plates_among(sorted(assets, key=lambda each: not each.part.is_identity_master))

    def _plates_among(self, assets: Sequence[Indexed[Asset]]) -> tuple[MediaRef, ...]:
        if self._on_frame:
            return ()
        return tuple(
            self._refs.add(RefKind.IMAGE, marker.marker, marker.needs)
            for marker in self._markers_among(assets)
        )

    def _markers_of(self, subject_id: str) -> tuple[PlateMarker, ...]:
        """The pictures of a subject in package order; an asset without a marker was reported."""
        return self._markers_among(self._ctx.index.assets_of(subject_id))

    def _markers_among(self, assets: Sequence[Indexed[Asset]]) -> tuple[PlateMarker, ...]:
        found = (self._kit.plates.markers.get(asset.part.id) for asset in assets)
        return tuple(marker for marker in found if marker is not None)

    def _face_views(self, sent: Mapping[str, tuple[MediaRef, ...]]) -> dict[str, MediaRef]:
        """The face view each staged character is turned to, where the shot sends references and
        has room for the picture; a view left out is told in the report. A character with no sheet
        and no view that fits (their back to the camera) goes with their stand-in view, so the
        take has an anchor for their look.
        """
        if self._on_frame:
            return {}
        found: dict[str, MediaRef] = {}
        for who, view in self._views_to_send(sent).items():
            picture = self._ctx.index.asset_named(view.id)
            marker = self._kit.plates.markers.get(view.id)
            if picture is None or marker is None:
                continue
            full = self._no_room()
            if full is not None:
                self._ctx.tally.leave_out(
                    picture.path, f"not sent with shot {self._shot.id}: {full}"
                )
                continue
            found[who] = self._refs.add(RefKind.IMAGE, marker.marker, marker.needs)
        return found

    def _views_to_send(self, sent: Mapping[str, tuple[MediaRef, ...]]) -> dict[str, Asset]:
        views = face_views_in(self._ctx.package, self._shot)
        staged = () if self._shot.staging is None else self._shot.staging.subjects
        for each in staged:
            # A face the frame cuts off needs no picture of a face: the stand-in view would bring
            # it into a fingertip or prop shot. A hidden face (the back of a head) keeps it.
            if each.id in views or sent.get(each.id) or each.face is Face.OUT_OF_FRAME:
                continue
            stand_in = stand_in_view(self._ctx.package, each.id)
            if stand_in is not None:
                LOG.debug("shot %s: %s goes with the view %s", self._shot.id, each.id, stand_in.id)
                views[each.id] = stand_in
        return views

    def _no_room(self) -> str | None:
        """Why one more picture does not fit the request, or None where it does."""
        profile, refs = self._kit.profile, self._refs
        limits = profile.reference_counts
        if refs.count(RefKind.IMAGE) >= limits.images:
            return f"it already sends {limits.images} pictures, the most {profile.name} takes"
        if len(refs) >= limits.files:
            return f"it already sends {limits.files} reference files, the most {profile.name} takes"
        return None

    def _tail(self) -> MediaRef | None:
        shot, tally = self._shot, self._ctx.tally
        if shot.transition is not Transition.CONTINUOUS:
            return None
        if self._on_frame:
            tally.problem(
                f"{self._path}.transition",
                "a shot that opens on a first frame cannot also continue the clip before it",
            )
            return None
        where = f"{self._path}.continuity_from"
        if shot.continuity_from is None:
            tally.problem(where, "a continuous shot names the shot it continues from")
            return None
        earlier = self._kit.clips.get(shot.continuity_from)
        if earlier is None:
            if shot.continuity_from in self._kit.failed:
                reason = (
                    f"{shot.continuity_from} could not be made, so the end of its clip is missing"
                )
            else:
                reason = (
                    f"{shot.continuity_from} has no generated clip before this shot to take the "
                    "end of"
                )
            tally.problem(where, reason)
            return None
        seconds = tidy_number(self._kit.profile.continuation_tail_s)
        return self._refs.add(RefKind.VIDEO, f"@tail:{earlier}:{seconds}", earlier)

    def _voices(self) -> tuple[VoiceRef, ...]:
        shot, ctx = self._shot, self._ctx
        if shot.audio_content is not AudioContent.SPEECH_LIPSYNC:
            return ()
        lines = [
            line
            for line in ctx.index.lip_sync_lines_in(shot.id)
            if line.part.id in self._kit.speech.voiced
        ]
        if not lines:
            ctx.tally.problem(
                f"{self._path}.audio_content",
                "a lip-sync shot needs a narration line of the shot in lip_sync delivery",
            )
        if not self._kit.profile.speech_audio:
            self._target_voices.extend(lines)
            return tuple(VoiceRef(ctx.index.name_of(line.part.speaker_ref), None) for line in lines)
        if self._on_frame:
            ctx.tally.problem(
                f"{self._path}.audio_content",
                f"{self._kit.profile.name} takes a voice as a reference, and a request that opens "
                "on a first frame sends no reference",
            )
            return ()
        self._check_voices(lines)
        spoken = tuple(
            VoiceRef(
                ctx.index.name_of(line.part.speaker_ref),
                self._refs.add(RefKind.AUDIO, f"@ref:{line.part.id}", line.part.id),
            )
            for line in lines
        )
        return (*spoken, *self._voice_samples(lines))

    def _voice_samples(self, lines: list[Indexed[NarrationLine]]) -> tuple[VoiceRef, ...]:
        """The first voiced line of each speaker of the shot, where the generator is sent a sample
        of every speaking character's voice and the shot does not speak that line itself.
        """
        profile, index = self._kit.profile, self._ctx.index
        if not profile.voice_reference:
            return ()
        spoken = {line.part.id for line in lines}
        room = profile.lipsync_cap_s - sum(line.part.spoken_s or 0.0 for line in lines)
        samples: list[VoiceRef] = []
        for speaker in dict.fromkeys(line.part.speaker_ref for line in lines):
            first = None if speaker is None else self._kit.first_lines.get(speaker)
            if first is None or first in spoken:
                continue
            seconds = next(line.part.spoken_s for line in index.lines if line.part.id == first)
            # The voices of a request share one length limit, so a sample that may not fit is
            # left out rather than stopping the shot.
            if seconds is None or not profile.audio_min_s <= seconds <= room:
                LOG.info("shot %s sends no sample of %s, which may not fit", self._shot.id, first)
                continue
            room -= seconds
            ref = self._refs.add(RefKind.AUDIO, f"@ref:{first}", first)
            samples.append(VoiceRef(index.name_of(speaker), ref, sample=True))
        return tuple(samples)

    def _frame_named(self, name: str | None, field: str) -> PlateMarker | None:
        """The marker of the picture a shot opens or ends on; one it cannot have is a problem."""
        if name is None:
            return None
        where = f"{self._path}.{field}"
        marker = self._kit.plates.markers.get(name)
        if marker is None:
            if any(asset.part.id == name for asset in self._ctx.index.assets):
                self._ctx.tally.problem(
                    where, f"{name} has no picture to start from, see its own problem"
                )
            else:
                self._ctx.tally.problem(where, f"names {name}, which is no asset")
        return marker

    def _take_end(self) -> PlateMarker | None:
        """The frame at the end of the take the shot opens on; one it cannot have is a problem."""
        try:
            found = take_end_of(
                self._ctx.package, self._ctx.takes, self._shot, self._kit.clips, self._kit.failed
            )
        except NoTakeEnd as error:
            self._ctx.tally.problem(f"{self._path}.{error.field}", str(error))
            return None
        return PlateMarker(found.marker, found.request)

    def _last_frame(self) -> PlateMarker | None:
        shot = self._shot
        marker = self._frame_named(shot.last_frame, "last_frame")
        if marker is not None and last_frame_form(self._ctx.package, shot) is None:
            self._ctx.tally.problem(
                f"{self._path}.last_frame",
                f"{shot.last_frame} is neither a last frame nor the first frame of another shot",
            )
            return None
        return marker

    def _check_voices(self, lines: list[Indexed[NarrationLine]]) -> None:
        profile, tally = self._kit.profile, self._ctx.tally
        total = 0.0
        for line in lines:
            seconds = line.part.spoken_s
            if seconds is None:
                continue
            total += seconds
            if seconds < profile.audio_min_s:
                tally.problem(
                    f"{line.path}.{line.part.spoken_field}",
                    f"the line runs about {seconds:g} s, and {profile.name} takes a voice of "
                    f"{profile.audio_min_s:g} s at least",
                )
        if total > profile.lipsync_cap_s:
            tally.problem(
                f"{self._path}.audio_content",
                f"the voices run about {total:g} s together, and {profile.name} takes "
                f"{profile.lipsync_cap_s:g} s at most",
            )

    def _sounds(self) -> tuple[str, ...]:
        """What the sound cues of the shot ask for, where the video is to make the sound."""
        cues = self._ctx.index.cues_in(self._shot.id, CueKind.SFX, CueKind.AMBIENCE)
        asked = (
            text_or_none(cue.part.intent)
            for cue in cues
            if cue.part.source in (Provision.GENERATE, None)
        )
        return tuple(heard for heard in asked if heard is not None)

    def _check(self) -> None:
        profile, tally, refs = self._kit.profile, self._ctx.tally, self._refs
        limits = profile.reference_counts
        kinds = (
            (RefKind.IMAGE, "picture", limits.images),
            (RefKind.VIDEO, "video", limits.videos),
            (RefKind.AUDIO, "voice", limits.audios),
        )
        for kind, noun, most in kinds:
            if refs.count(kind) > most:
                tally.problem(
                    self._path,
                    f"the shot sends {refs.count(kind)} {noun} references, and {profile.name} "
                    f"takes {most}",
                )
        if len(refs) > limits.files:
            tally.problem(
                self._path,
                f"the shot sends {len(refs)} reference files, and {profile.name} takes "
                f"{limits.files}",
            )

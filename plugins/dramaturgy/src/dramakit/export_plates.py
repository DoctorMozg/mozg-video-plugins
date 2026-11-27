"""The plates of a package: one image request for each asset the plan has to generate."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from dramakit.blockout_scene import blockout_file
from dramakit.export_budget import FRAME_REFERENCES, PROMPT_CEILING_CHARS, char_count, trim_note
from dramakit.export_context import PlanContext
from dramakit.export_frame_refs import left_out_reason, within_budget
from dramakit.export_index import Indexed, SubjectKind
from dramakit.export_judge_marks import mark_blockouts, mark_eyes
from dramakit.export_media_prompts import (
    PRODUCT_PHOTO,
    Parent,
    PlateView,
    compose_plate_prompt,
    compose_within,
    without_words,
)
from dramakit.export_model import JsonObject, needed
from dramakit.export_opening import opening_of
from dramakit.export_requests import Request, RequestKind
from dramakit.export_shows import (
    Identities,
    PersonPictures,
    identity_needs,
    shows_of_picture,
    shows_of_plate,
)
from dramakit.export_text import text_or_none
from dramakit.face_views import face_views_in, view_phrase
from dramakit.family_terms import StyleKind
from dramakit.package import Asset, Look, Prop, Shot
from dramakit.package_terms import Provision
from dramakit.place_walls import walls_sentence
from dramakit.plan_sight import unseen_from
from dramakit.profiles_media import ImageProfile
from dramakit.shot_last_frame import LastFrameForm, last_frame_form
from dramakit.shot_picture import PictureKind, ShotPicture, picture_of
from dramakit.shot_subjects import subjects_of
from dramakit.text import counted, spelling_key

LOG = logging.getLogger(__name__)

# The plates drawn on a plain ground, which a place named by the style line would crowd.
_LANDSCAPE = "16:9"
_ON_PLAIN_GROUND = (SubjectKind.CHARACTER, SubjectKind.PROP, SubjectKind.LOOK)

# A plate feeds the requests after it, so one with no priority of its own comes first.
PLATE_PRIORITY = 1
_ONE_PICTURE = 1
# Nano Banana 2.1 reasons longer over several references when asked to (fal's guide for the model);
# Nano Banana Pro always does and takes no such field.
_SEVERAL_PICTURES = 2
_THINKS = "google/nano-banana-2"


# A brief that bans lettering: "no props, text, captions or labels", "without any writing".
_FORBIDS_TEXT = re.compile(
    r"\b(?:no|without|never)\b[^.]*?\b(?:text|lettering|writing|captions?|labels?|letters)\b",
    re.IGNORECASE,
)
# A clause that points at a picture a plate no longer gets: " like the card of picture 1".
# Every prop plate ends "no props, text, captions or labels", so only a printed item counts.
_PRINTED_ITEM = re.compile(
    r"\b(?:printed|card|licen[cs]e|ticket|document|certificate|passport|banknote|newspaper|"
    r"poster|leaflet|flyer|receipt|page)\b",
    re.IGNORECASE,
)
_PICTURE_WORDS = re.compile(
    r",?\s+(?:like|as in|from|matching)\s+[^,.;:]*?\b(?:picture|image|photo)\s+\d+", re.IGNORECASE
)


@dataclass(frozen=True)
class PlateMarker:
    """Where a request finds an asset: the output of an earlier request, or a local file."""

    marker: str
    needs: str | None = None


@dataclass(frozen=True)
class Plates:
    requests: tuple[Request, ...]
    markers: Mapping[str, PlateMarker]
    # By the id of a plate request, the pictures its input holds of each person, by character id.
    pictures: Mapping[str, PersonPictures]
    # The marker of the picture that fixes each character's face, for the characters that have one.
    identity: Identities


@dataclass(frozen=True)
class _Drawn:
    request: Request
    pictures: PersonPictures


def build_plates(ctx: PlanContext) -> Plates:
    """The image requests, each after those it starts from, and the marker of every usable asset."""
    markers = _supplied(ctx)
    wanted = [asset for asset in ctx.index.assets if asset.part.source is Provision.GENERATE]
    requests: list[Request] = []
    pictures: dict[str, PersonPictures] = {}
    profile = _profile(ctx, len(wanted))
    if profile is not None:
        for asset in _in_order(ctx, wanted):
            drawn = _request(ctx, asset, profile, markers)
            if drawn is not None:
                requests.append(drawn.request)
                pictures[drawn.request.id] = drawn.pictures
                markers[asset.part.id] = PlateMarker(f"@ref:{drawn.request.id}", drawn.request.id)
    LOG.info(
        "%d plates to generate, %d assets supplied", len(requests), len(markers) - len(requests)
    )
    return Plates(
        tuple(requests),
        MappingProxyType(markers),
        MappingProxyType(pictures),
        _masters(ctx, markers),
    )


def _profile(ctx: PlanContext, wanted: int) -> ImageProfile | None:
    if not wanted:
        return None
    profile = needed(
        ctx.tally,
        "brief.image_profile",
        lambda: ctx.subject.image,
        f"the plan cannot draw {counted(wanted, 'asset')}",
    )
    if profile is not None and ctx.brief.aspect_ratio not in profile.aspect_ratios:
        ctx.tally.problem(
            "brief.aspect_ratio",
            f"{profile.name} does not draw {ctx.brief.aspect_ratio}; it draws "
            f"{', '.join(profile.aspect_ratios)}",
        )
        return None
    return profile


def _supplied(ctx: PlanContext) -> dict[str, PlateMarker]:
    """The assets the user or the library gives, which are local files, not requests."""
    markers: dict[str, PlateMarker] = {}
    for asset in ctx.index.assets:
        part = asset.part
        if part.source is Provision.GENERATE:
            if part.file is not None:
                ctx.tally.problem(
                    f"{asset.path}.file",
                    "an asset to generate has no file; only an asset the user or the library "
                    "gives names one",
                )
        elif part.file is None:
            ctx.tally.problem(
                f"{asset.path}.file",
                f"an asset from the {part.source.value} needs a file, a path from the package file",
            )
        else:
            markers[part.id] = PlateMarker(ctx.folders.file_marker(part.file))
    return markers


def _in_order(ctx: PlanContext, wanted: list[Indexed[Asset]]) -> list[Indexed[Asset]]:
    """The assets so that each follows those it starts from; the package order settles the rest."""
    generated = {asset.part.id for asset in wanted}
    waiting = list(wanted)
    done: set[str] = set()
    ordered: list[Indexed[Asset]] = []
    # A master comes before the plates that name its person, so that they can state it.
    waiting.sort(key=lambda each: not each.part.is_identity_master)
    while waiting:
        ready = next(
            (a for a in waiting if all(d in done or d not in generated for d in a.part.depends_on)),
            None,
        )
        if ready is None:
            break
        waiting.remove(ready)
        ordered.append(ready)
        done.add(ready.part.id)
    names = ", ".join(asset.part.id for asset in waiting)
    for stuck in waiting:
        ctx.tally.problem(
            f"{stuck.path}.depends_on",
            f"the assets {names} wait for one another, so none of them can be made first",
        )
    return ordered


def _request(
    ctx: PlanContext,
    asset: Indexed[Asset],
    profile: ImageProfile,
    markers: Mapping[str, PlateMarker],
) -> _Drawn | None:
    part = asset.part
    if not ctx.ids.claim(part.id, asset.path):
        return None
    brief = text_or_none(part.brief)
    if brief is None:
        ctx.tally.problem(
            f"{asset.path}.brief", "an asset to generate needs a brief, which is its prompt"
        )
        return None
    parents = _parents(ctx, asset, markers)
    parents, brief = _drawn_not_copied(ctx, asset, brief, parents)
    brief = _views_own_brief(ctx, part, brief, parents)
    blockout = _blockout_of(ctx, asset)
    aspect = ctx.brief.aspect_ratio if blockout else _aspect_of(ctx, part, profile)
    opening = None
    picture = None
    edits = False
    backdrop = False
    close = None
    shot = _framed_shot(ctx, part)
    if shot is not None:
        opening = opening_of(ctx.package, shot, ctx.subject.catalog.families.camera.close_sizes)
        picture = picture_of(ctx.package, shot, PictureKind.FRAME)
        edits = _edits_first_frame(ctx, shot, part, parents)
        parents = _with_face_views(ctx, shot, parents, markers)
        if part.is_first_frame:
            parents = _within_pictures(ctx, part.id, picture, parents)
        parents, backdrop = _people_first(ctx, shot, parents)
        close = _close_detail(ctx, shot)
    view = PlateView(
        brief=brief,
        parents=tuple(_parent_of(ctx, parent.part, part) for parent, _ in parents),
        style_line=_style_line(ctx, part, parents),
        # A frame is a composed picture of one shot: neither lit evenly nor dressed, and its brief
        # may pose and change what its start pictures show.
        shows=None if part.is_frame else ctx.index.kind_of(part.subject_id),
        look=None if part.is_frame else _look_put_on(ctx, part, parents),
        composed=part.is_frame,
        edits_first_frame=edits,
        opening=opening,
        props=_sized_props(ctx, part, picture),
        measure=None if picture is None else picture.measure,
        backdrop=backdrop,
        close_spec=close,
        place_view=None if part.is_frame else part.place_view,
        blockout=blockout is not None,
        unseen=unseen_from(ctx.package, part.id if shot is None else shot.place_view),
        walls=_walls_of(ctx, part),
        plain_ground=_on_plain_ground(ctx, part),
        style_cleared=ctx.subject.catalog.families.style is not None,
        portrait_edit=bool(parents) and not edits and _is_portrait(aspect),
    )
    if (
        view.portrait_edit
        and part.is_frame
        and any(not parent.part.is_frame for parent, _ in parents)
    ):
        ctx.tally.note(
            asset.path,
            f"{part.id} is drawn at {aspect} from pictures drawn at "
            f"{ctx.brief.aspect_ratio.partition(':')[2]}:{ctx.brief.aspect_ratio.partition(':')[0]}"
            "; a crop of each in the shape of the frame would keep the model from stacking them "
            "(UNTESTED)",
        )
    request_input: dict[str, object] = {"prompt": _prompt_of(ctx, asset, view, profile)}
    pictures_in = [*([blockout] if blockout else []), *(marker.marker for _, marker in parents)]
    if pictures_in:
        request_input["image_urls"] = pictures_in
    request_input["aspect_ratio"] = aspect
    request_input["resolution"] = profile.plate_resolution
    request_input["num_images"] = _ONE_PICTURE
    if len(pictures_in) >= _SEVERAL_PICTURES and profile.endpoints.edit.startswith(_THINKS):
        request_input["thinking_level"] = "high"
    pictures = _pictures_of_people(ctx, parents)
    shows = _shows(ctx, part, picture, pictures, _masters(ctx, markers, skip=part.id))
    if opening is not None:
        mark_eyes(shows, opening.gazes)
    place_id = part.subject_id if picture is None else _place_id(picture)
    mark_blockouts(ctx, shows, place_id, part.id if shot is None else shot.place_view)
    request = Request(
        id=part.id,
        kind=RequestKind.IMAGE,
        endpoint=profile.endpoints.edit if pictures_in else profile.endpoints.generate,
        input=request_input,
        origin=asset.path,
        depends_on=tuple(
            dict.fromkeys(
                [
                    *(m.needs for _, m in parents if m.needs is not None),
                    *identity_needs(shows),
                ]
            )
        ),
        links={"asset_id": part.id},
        priority=PLATE_PRIORITY if part.priority is None else part.priority,
        shows=shows,
    )
    return _Drawn(request, pictures)


def _blockout_of(ctx: PlanContext, asset: Indexed[Asset]) -> str | None:
    """The `@file:` marker of the blockout a view is drawn over, which keeps the film's aspect as
    the camera of its takes; none for a view with no plan camera or a run that reads no folder.
    """
    view = asset.part.place_view
    if view is None or view.plan_camera is None or ctx.folders.package is None:
        return None
    relative = blockout_file(asset.part.subject_id or "", view.plan_camera)
    if not (ctx.folders.package / relative).is_file():
        ctx.tally.note(
            asset.path,
            f"{asset.part.id} is drawn over the plan camera {view.plan_camera}, whose blockout "
            f"{relative} is not drawn yet, so the view is drawn from words; `dramakit blockout "
            f"render <package> --place {asset.part.subject_id}` draws it",
        )
        return None
    LOG.debug("view %s starts from its blockout %s", asset.part.id, relative)
    return ctx.folders.file_marker(relative)


def _drawn_not_copied(
    ctx: PlanContext,
    asset: Indexed[Asset],
    brief: str,
    parents: list[tuple[Indexed[Asset], PlateMarker]],
) -> tuple[list[tuple[Indexed[Asset], PlateMarker]], str]:
    """A plate of a printed prop that forbids text is drawn from the brief's words, not edited from
    a source photo: an edit of a photo of a printed item copied the item, its lettering included.
    """
    part = asset.part
    photos = [parent for parent, _ in parents if parent.part.is_source_photo]
    # An ad's product is sold by its label, so its plates stay edits of the photo, words and all.
    if (
        not photos
        or _is_product(ctx, part.subject_id)
        or part.is_frame
        or ctx.index.kind_of(part.subject_id) is not SubjectKind.PROP
        or not _FORBIDS_TEXT.search(brief)
        or not _PRINTED_ITEM.search(f"{brief} {_spec_of(ctx, part)}")
    ):
        return parents, brief
    ctx.tally.note(
        asset.path,
        f"{part.id} is drawn from its brief, not edited from the source photo "
        f"{', '.join(photo.part.id for photo in photos)}: its brief forbids text, and an edit of "
        "a photo of a printed item copies the item and its lettering; the photo stays the "
        "owner's reference only. To keep an edit, blank its printed text in a copy and point "
        "the exported request at that copy by hand (UNTESTED beyond one card)",
    )
    LOG.info("plate %s is drawn, not edited, from its source photo", part.id)
    kept = [pair for pair in parents if not pair[0].part.is_source_photo]
    return kept, _PICTURE_WORDS.sub("", brief)


def _spec_of(ctx: PlanContext, part: Asset) -> str:
    prop = ctx.package.prop(part.subject_id or "")
    return "" if prop is None or prop.spec is None else prop.spec


def _views_own_brief(
    ctx: PlanContext,
    part: Asset,
    brief: str,
    parents: list[tuple[Indexed[Asset], PlateMarker]],
) -> str:
    """The brief of a view without the spec and the light of the whole place, where it repeats
    them word for word and a plate of that place is sent as the reference for them. Without such a
    plate the brief is the only picture of the place and stays whole.
    """
    place = None if part.place_view is None else ctx.package.location(part.subject_id or "")
    if place is None:
        return brief
    if not any(
        _is_place(ctx, parent.part) and parent.part.subject_id == part.subject_id
        for parent, _ in parents
    ):
        LOG.debug("view %s starts from no plate of %s: brief kept whole", part.id, place.id)
        return brief
    stripped = brief
    for whole in (text_or_none(place.spec), text_or_none(place.lighting)):
        if whole is not None and whole in stripped:
            LOG.debug("view %s leaves out the words of the whole of %s", part.id, place.id)
            stripped = _without(stripped, whole)
    return brief if stripped == brief else _mended(stripped)


def _without(text: str, piece: str) -> str:
    for form in (f"{piece}, ", f", {piece}", piece):
        if form in text:
            return text.replace(form, "", 1)
    return text


def _mended(text: str) -> str:
    """Closes the gap a removed clause leaves: stray colons and commas, doubled stops and spaces,
    and an opening 'The same' that lost the noun it pointed at."""
    text = re.sub(r"[:,]\s+(?=[.;,])", "", text)
    text = re.sub(r"\s+([.,;:])", r"\1", text)
    text = re.sub(r"(?<!\.)\.\.(?!\.)", ".", text)  # an ellipsis of three stays
    text = re.sub(r"\s{2,}", " ", text).strip()
    return re.sub(r"^The same (?=(?:seen|viewed|shown|drawn)\b)", "The place ", text)


def _walls_of(ctx: PlanContext, part: Asset) -> str | None:
    """What a plate of a whole place says of the walls that hold its doors, windows and stairs. A
    view moves the camera, so the sides its base plate names would not hold in it.
    """
    if part.subject_id is None or part.place_view is not None or not _is_place(ctx, part):
        return None
    place = ctx.package.location(part.subject_id)
    return None if place is None or place.spec is None else walls_sentence(place.spec)


def _on_plain_ground(ctx: PlanContext, part: Asset) -> bool:
    return not part.is_frame and ctx.index.kind_of(part.subject_id) in _ON_PLAIN_GROUND


def _is_portrait(aspect: str) -> bool:
    width, _, height = aspect.partition(":")
    return width.isdigit() and height.isdigit() and int(height) > int(width)


def _aspect_of(ctx: PlanContext, part: Asset, profile: ImageProfile) -> str:
    """A picture that only serves as a reference is drawn landscape for a portrait film: 9:16
    references failed 8 times in 23 against once in 35 at 16:9 in one audit, UNTESTED as a cause.
    A frame keeps the aspect of the film, since it is the picture a take starts from.
    """
    wanted = ctx.brief.aspect_ratio
    if part.is_frame or not _is_portrait(wanted) or _LANDSCAPE not in profile.aspect_ratios:
        return wanted
    return _LANDSCAPE


def _prompt_of(
    ctx: PlanContext, asset: Indexed[Asset], view: PlateView, profile: ImageProfile
) -> str:
    """The prompt of a plate; that of a first frame is trimmed only past the ceiling."""
    if not asset.part.is_first_frame:
        return compose_plate_prompt(view, profile.prompt_parts)
    prompt, before, step = compose_within(view, profile.prompt_parts, PROMPT_CEILING_CHARS)
    if before:
        ctx.tally.note(
            asset.path,
            trim_note(
                f"the prompt of {asset.part.id}",
                before,
                char_count(prompt),
                PROMPT_CEILING_CHARS,
                step,
            ),
        )
    return prompt


def _style_line(
    ctx: PlanContext, part: Asset, parents: list[tuple[Indexed[Asset], PlateMarker]]
) -> str | None:
    """The style line of a plate. A plate of a person, a look or a prop stands on a plain ground,
    so the clauses that name a place stay out; one that redraws a person from a picture of that
    person also leaves out the clauses that name a colour, so the edit keeps the picture's colours.
    """
    line = ctx.brief.style_line
    words = ctx.subject.catalog.families.style
    if words is None:
        LOG.debug("plate %s keeps the whole style line: the family table lists no words", part.id)
        return line
    kept = line
    if _on_plain_ground(ctx, part):
        kept = without_words(kept, words, StyleKind.SETTING)
    if _redraws_a_person(ctx, part, parents):
        # Measured once: an edit under a near-monochrome line kept 8 % of its sheet's saturation.
        kept = without_words(kept, words, StyleKind.COLOUR)
    if kept != text_or_none(line):
        LOG.info("plate %s leaves clauses of the style line out of its prompt", part.id)
    return kept


def _redraws_a_person(
    ctx: PlanContext, part: Asset, parents: list[tuple[Indexed[Asset], PlateMarker]]
) -> bool:
    """Whether a plate shows a person, or a look of one, and starts from a picture of them."""
    person = None if part.is_frame else _owner_id(ctx, part.subject_id)
    return person is not None and any(
        _owner_of_picture(ctx, parent.part) == person for parent, _ in parents
    )


def _sized_props(ctx: PlanContext, part: Asset, picture: ShotPicture | None) -> tuple[Prop, ...]:
    """The props whose sizes a plate states: those of the shot a frame shows, or a prop plate's own;
    a character or a place plate states none.
    """
    if picture is not None:
        return picture.props
    prop = None if part.is_frame else ctx.package.prop(part.subject_id or "")
    return () if prop is None else (prop,)


def _place_id(picture: ShotPicture) -> str | None:
    return None if picture.place is None else picture.place.id


def _shows(
    ctx: PlanContext,
    part: Asset,
    picture: ShotPicture | None,
    pictures: PersonPictures,
    identities: Identities,
) -> JsonObject:
    if picture is not None:
        return shows_of_picture(picture, pictures, identities=identities)
    if part.is_frame:
        return {}
    return shows_of_plate(
        ctx.package, ctx.index, part.subject_id, pictures, part.place_view, identities
    )


def _masters(
    ctx: PlanContext, markers: Mapping[str, PlateMarker], skip: str | None = None
) -> Identities:
    """The marker of the master of each character that has one the plan can find, apart from the
    picture `skip`, which cannot state itself as the master of its own face.
    """
    found: dict[str, str] = {}
    for character in ctx.package.characters:
        master = ctx.package.identity_master(character.id)
        if master is None or master.id == skip:
            continue
        if (marker := markers.get(master.id)) is None:
            LOG.debug("the master %s of %s has no picture yet", master.id, character.id)
            continue
        found[character.id] = marker.marker
    return MappingProxyType(found)


def _pictures_of_people(
    ctx: PlanContext, parents: list[tuple[Indexed[Asset], PlateMarker]]
) -> PersonPictures:
    """The start pictures that show one person, by the id of the character: a sheet, a face view
    or a look plate. A frame is a composed picture and a place or a prop sheet shows no person.
    """
    found: dict[str, list[str]] = {}
    for parent, marker in parents:
        owner = _owner_of_picture(ctx, parent.part)
        if owner is not None:
            found.setdefault(owner, []).append(marker.marker)
    return MappingProxyType({who: tuple(markers) for who, markers in found.items()})


def _parent_of(ctx: PlanContext, picture: Asset, plate: Asset) -> Parent:
    """A start picture as the prompt names it; a face view says which side of the face it shows,
    and a source photo of a plate of an ad's product is named as the product's, so its label stays.
    """
    kind = picture.kind if picture.view is None else f"{view_phrase(picture.view)} face view"
    if picture.is_source_photo and _is_product(ctx, picture.subject_id or plate.subject_id):
        kind = PRODUCT_PHOTO
    return Parent(kind, ctx.index.name_of(picture.subject_id))


def _is_product(ctx: PlanContext, subject_id: str | None) -> bool:
    prop = ctx.package.prop(subject_id or "")
    return prop is not None and prop.product


def _close_detail(ctx: PlanContext, shot: Shot) -> str | None:
    """The close detail of the place of a shot held at a close size, when the place names one."""
    camera = shot.camera
    if camera is None or camera.size is None:
        return None
    close = {spelling_key(word) for word in ctx.subject.catalog.families.camera.close_sizes}
    if spelling_key(camera.size) not in close:
        return None
    place = subjects_of(ctx.package, shot).location
    return None if place is None else text_or_none(place.close_spec)


def _framed_shot(ctx: PlanContext, part: Asset) -> Shot | None:
    """The shot a frame opens or closes, which its framing, people and face light come from."""
    shot = _opening_shot(ctx, part)
    return shot if shot is not None else _closing_shot(ctx, part)


def _opening_shot(ctx: PlanContext, part: Asset) -> Shot | None:
    """The shot a first frame opens."""
    if not part.is_first_frame:
        return None
    shot = ctx.index.opening_shot(part.id)
    if shot is None:
        LOG.debug("first frame %s is named by no shot, so its prompt knows no framing", part.id)
    return shot


def _closing_shot(ctx: PlanContext, part: Asset) -> Shot | None:
    """The shot a last frame closes."""
    if not part.is_last_frame:
        return None
    shot = ctx.index.closing_shot(part.id)
    if shot is None:
        LOG.debug("last frame %s is named by no shot, so its prompt knows no framing", part.id)
    return shot


def _edits_first_frame(
    ctx: PlanContext,
    shot: Shot,
    part: Asset,
    parents: list[tuple[Indexed[Asset], PlateMarker]],
) -> bool:
    """Whether the frame is the edit of the first frame of its shot, which then is picture 1."""
    if not part.is_last_frame or last_frame_form(ctx.package, shot) is not LastFrameForm.EDIT:
        return False
    return bool(parents) and parents[0][0].part.id == shot.first_frame


def _with_face_views(
    ctx: PlanContext,
    shot: Shot,
    parents: list[tuple[Indexed[Asset], PlateMarker]],
    markers: Mapping[str, PlateMarker],
) -> list[tuple[Indexed[Asset], PlateMarker]]:
    """The start pictures and, behind them, the face view each person of the shot is turned to."""
    held = {parent.part.id for parent, _ in parents}
    added: list[tuple[Indexed[Asset], PlateMarker]] = []
    for view in face_views_in(ctx.package, shot).values():
        picture, marker = ctx.index.asset_named(view.id), markers.get(view.id)
        if picture is not None and marker is not None and view.id not in held:
            LOG.debug("the frame of shot %s also starts from %s", shot.id, view.id)
            added.append((picture, marker))
    return [*parents, *added]


def _within_pictures(
    ctx: PlanContext,
    frame: str,
    picture: ShotPicture,
    parents: list[tuple[Indexed[Asset], PlateMarker]],
) -> list[tuple[Indexed[Asset], PlateMarker]]:
    """The start pictures of a first frame kept to its budget, the ones that add least first out."""
    kept, given_up = within_budget(
        ctx.package,
        picture,
        parents,
        FRAME_REFERENCES,
        lambda each: _owner_of_picture(ctx, each),
    )
    for dropped, why in given_up:
        ctx.tally.leave_out(dropped.path, left_out_reason(frame, FRAME_REFERENCES, why))
    return kept


def _people_first(
    ctx: PlanContext,
    shot: Shot,
    parents: list[tuple[Indexed[Asset], PlateMarker]],
) -> tuple[list[tuple[Indexed[Asset], PlateMarker]], bool]:
    """For a shot at a size that puts people first, the pictures of its people ahead of its place
    plate, whose camera an edit takes from the first picture; and whether a place plate is sent.
    """
    camera = shot.camera
    if camera is None or not ctx.subject.catalog.families.camera.puts_people_first(camera.size):
        return parents, False
    first_place = next(
        (at for at, (parent, _) in enumerate(parents) if _is_place(ctx, parent.part)), None
    )
    if first_place is None:
        return parents, False
    behind = sorted(
        parents[first_place:], key=lambda each: _owner_of_picture(ctx, each[0].part) is None
    )
    ordered = [*parents[:first_place], *behind]
    if ordered != parents:
        LOG.debug(
            "shot %s is framed close, so its frame starts from the people before the place: %s",
            shot.id,
            [parent.part.id for parent, _ in ordered],
        )
    return ordered, True


def _is_place(ctx: PlanContext, picture: Asset) -> bool:
    """Whether a picture is a plate of a place; a frame is composed and so is none."""
    return not picture.is_frame and ctx.index.kind_of(picture.subject_id) is SubjectKind.LOCATION


def _look_put_on(
    ctx: PlanContext, part: Asset, parents: list[tuple[Indexed[Asset], PlateMarker]]
) -> Look | None:
    """The look a plate shows, when it starts from a picture of the person who wears it."""
    if part.subject_id is None:
        return None
    look, wearer = ctx.package.look(part.subject_id), ctx.package.wearer(part.subject_id)
    if look is None or wearer is None:
        return None
    if wearer.id not in {_owner_id(ctx, parent.part.subject_id) for parent, _ in parents}:
        LOG.debug(
            "plate %s shows the look %s but starts from no picture of %s",
            part.id,
            look.id,
            wearer.id,
        )
        return None
    return look


def _owner_of_picture(ctx: PlanContext, picture: Asset) -> str | None:
    """The id of the character a picture shows; a frame, a place or a prop sheet shows none."""
    return None if picture.is_frame else _owner_id(ctx, picture.subject_id)


def _owner_id(ctx: PlanContext, subject_id: str | None) -> str | None:
    """The id of the character a subject is, or whose look it is."""
    if subject_id is None:
        return None
    owner = ctx.package.character(subject_id) or ctx.package.wearer(subject_id)
    return None if owner is None else owner.id


def _parents(
    ctx: PlanContext, asset: Indexed[Asset], markers: Mapping[str, PlateMarker]
) -> list[tuple[Indexed[Asset], PlateMarker]]:
    """The assets this one starts from that can be used; one that cannot has its own problem."""
    found: list[tuple[Indexed[Asset], PlateMarker]] = []
    for place, name in enumerate(asset.part.depends_on):
        parent = ctx.index.asset_named(name)
        if parent is None:
            ctx.tally.problem(
                f"{asset.path}.depends_on[{place}]", f"names {name}, which is no asset"
            )
        elif name in markers:
            found.append((parent, markers[name]))
    return found

"""CHR-036: one prop is the product, it has a plate, each generated plate of it starts from the
user's photo when there is one, and every packshot shows it."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence

from dramakit.findings import FixKind, Issue
from dramakit.package import Asset, Package, Prop, Shot
from dramakit.package_terms import Provision
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def product_prop(subject: Subject) -> list[Issue]:
    """CHR-036: the plates of the product are what keeps it the same from shot to shot, so a
    second product, a product with no plate or a plate drawn past the photo breaks the likeness."""
    package = subject.package
    products = [(place, prop) for place, prop in enumerate(package.props) if prop.product]
    shots = _shots(package)
    packshots = [(place, shot) for place, shot in enumerate(shots) if shot.packshot]
    if not products and not packshots:
        raise Unavailable("no prop is the product and no shot is a packshot")
    issues = [_second(place, prop, products[0][1]) for place, prop in products[1:]]
    if products:
        product = products[0][1]
        issues.extend(_plates(package.assets, product))
        issues.extend(
            _unshown(place, shot, product)
            for place, shot in packshots
            if product.id not in shot.props
        )
    else:
        issues.extend(_no_product(place, shot) for place, shot in packshots)
    LOG.debug(
        "%d product props, %d packshots, %d faults", len(products), len(packshots), len(issues)
    )
    return issues


def _shots(package: Package) -> Sequence[Shot]:
    try:
        return package.shots
    except Unavailable as unwritten:
        LOG.debug("the packshots wait for the shots: %s", unwritten)
        return ()


def _plates(assets: Sequence[Asset], product: Prop) -> Iterator[Issue]:
    own = [(place, asset) for place, asset in enumerate(assets) if asset.subject_id == product.id]
    photos = {asset.id for _, asset in own if asset.is_source_photo}
    plates = [
        (place, asset) for place, asset in own if not asset.is_source_photo and not asset.is_frame
    ]
    if not plates:
        yield Issue(
            "assets",
            f"The product {shown(product.id)} has no plate, so no shot can be sent a picture of it "
            "and each take draws it anew.",
            f"no asset of subject_id {product.id} is a plate",
            FixKind.CREATIVE,
            "Plan one plate of the product: an edit of the user's photo when there is one, else a "
            "clean studio plate on a plain ground.",
        )
    if not photos:
        return
    for place, plate in plates:
        if plate.source is Provision.GENERATE and not photos & set(plate.depends_on):
            path = f"assets[{place}].depends_on"
            yield Issue(
                path,
                f"The plate {shown(plate.id)} of the product is drawn without the user's photo of "
                "it, so its label, shape and colours are invented.",
                f"{path} names none of {', '.join(sorted(photos))}",
                FixKind.MECHANICAL,
                f"Name {shown(sorted(photos)[0])} in depends_on of {shown(plate.id)}, so the "
                "plate is an edit of the photo.",
            )


def _second(place: int, prop: Prop, first: Prop) -> Issue:
    path = f"props[{place}].product"
    return Issue(
        path,
        f"The props {shown(first.id)} and {shown(prop.id)} are both the product, and an ad "
        "sells one.",
        f"{path} is true, as is the product flag of {first.id}",
        FixKind.CREATIVE,
        "Keep the product flag on the one prop the ad sells; another object is a plain prop.",
    )


def _unshown(place: int, shot: Shot, product: Prop) -> Issue:
    path = f"shots[{place}].props"
    return Issue(
        path,
        f"The packshot {shown(shot.id)} does not list the product {shown(product.id)} among its "
        "props, so its take is sent no plate of it.",
        f"shots[{place}].packshot is true; {path} lacks {product.id}",
        FixKind.MECHANICAL,
        f"Add {shown(product.id)} to the props of {shown(shot.id)}.",
    )


def _no_product(place: int, shot: Shot) -> Issue:
    path = f"shots[{place}].packshot"
    return Issue(
        path,
        f"The shot {shown(shot.id)} is a packshot, and no prop of the package is the product.",
        f"{path} is true; no prop has product true",
        FixKind.CREATIVE,
        "Mark the prop the ad sells as the product in the bible, or make the shot a plain one.",
    )

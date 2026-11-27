# Ads and versions

<!-- toc:start -->

## Contents

- The ad shot plan
- Aspects
- Cut-downs
- At the gate

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`. This reference applies when the brief is an ad: family `ad`, with a product prop, a `call_to_action`, `brand`, `versions` or `aspects`. A piece with none of them skips every rule named here.

## The ad shot plan

Plan the four ad moments before the first shot, in the targets table, and cut the shots around them:

1. **The product or the brand early.** In the master and in each version, the first shot that lists the product prop, the first packshot or the first brand logo overlay starts by the family's brand second (TIM-022; `dramakit data show family brand_by_s`). Open on the product, or show it in the hook, rather than hold it for the end; the hook deadline of the family still stands.
1. **The packshot window.** One of the last two main-line shots of the master is a packshot: `packshot: true`, the product in `props`, no character in `characters` (SHT-097, CHR-036). It shows the product alone, lit and framed to sell. The end card may sit on it, or on the shot after it.
1. **The end card sits on the last shot.** The shot that carries it lasts at least the end card hold of the family (`dramakit data show family end_card_s`), measured on the stretch a version keeps, so a last shot is not trimmed below it. `drama-audio` writes the overlay and its words come from the brief alone (PKG-021); this skill leaves the room.
1. **The product looks the same.** List the product in `props` of every shot that shows it, so each shot carries its plate, and never describe it again in `action`: shape, colours, label and words stay those of the record and of the user's photo (SHT-098, judged).

An ad that sells a product and shows it in no shot, or in none as a packshot, gets the SHT-097 and TIM-022 warnings: fix the shots, not the check.

## Aspects

Other aspect ratios in `brief.aspects` are reframes of the master's takes, with no generation and no spend. The exporter marks each shot with `keep_in_frame` itself: `faces` for a shot with characters, `product` for a packshot or a shot that lists the product prop, so the reframe keeps them inside the safe area. The shots stage supplies what the marks read:

- List the product in `props` of each shot that shows it and set `packshot` on the packshot, or the crop is not told to keep it.
- Frame the product and the faces near the centre of the master. A product pushed to a side of a 16:9 frame is cut out of a 9:16 crop whatever the mark says, so that shot is redone, not reframed (it does not always keep it: in one 16:9 take of 2026-11-19 a phone staged right of centre was cut near its middle by the 9:16 crop, and the manifest keeps only faces in frame, so no check finds the product in the crop).

## Cut-downs

`brief.versions` lists the lengths; this skill writes the cut of each in the package's top-level `versions`: `{id, shots: [{shot_id, in_s, out_s}]}` in the order the master plays them. A cut-down generates nothing: each stretch is a window of a master take, and its manifest reuses the take (`drama-package`, 'Exports').

- **Main line only.** A cut keeps shots of the master's main line, each once. `in_s` and `out_s` are seconds from the start of the shot and lie inside it; absent means the whole shot (TIM-023).
- **The stretches add up** to the version's `runtime_s` within a frame; the version is not below the shortest cut-down of the family and is below the master (TIM-023, TIM-024; `dramakit data show family version_min_s`).
- **Pick by what a short cut cannot lose.** Keep the hook shot, the first shot of the product or the brand, the packshot, then shots by `criticality`, `must` before `should` before `may`. Drop `may` shots and trim long holds before cutting a beat in half.
- **Each version has its own brand second and its own packshot.** TIM-022 is measured on the version's timeline, the kept stretches counted, and SHT-097 asks each version to keep a packshot.
- **The end card closes the version:** the master's card over the last shot the version keeps, or a card of the version's own, which `drama-audio` writes. Keep enough of that last shot for the card hold (TIM-021).
- **Narration and supers follow their shots.** A narration line stays in a version whenever its shot is kept, so keep a shot that carries a line whole and let a trim fall on a shot without one (a version manifest keeps the line at its full length on the trimmed shot and `dvr-manifest check` warns stem_beyond_shot, fixture of 2026-11-19). Each legal line is shown in every version, so the shot of a legal super is kept, or the version gets a super of its own (PKG-023, SND-019).
- **A version asked for and not cut, or cut and not asked for,** is an error (TIM-023): add the cut, or take the version out of the brief with the user's say.

## At the gate

The shot list message names, for an ad: the packshot and the shots that show the product, the second the product or the brand first appears, and for each version its length, the shots it keeps and the shots it drops. A change to a version length goes back to `drama-brief`.

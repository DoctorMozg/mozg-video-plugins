# Ads and aspect versions

## Cues drawn from the manifest

A manifest written for an ad holds `end_card` and `legal` cues and `project.brand` (name, first colour, logo, font); any manifest may hold `caption` and `logo` cues. `ffkit render` draws each of these itself, so the render line needs no `--graphics` file for them:

- `end_card`: the `end_card` template, with the brand and the call to action of the cue, and its `link` under the tagline. Without a brand the call to action alone leads. On a portrait frame the card's `size` grows by the height-to-width ratio (9 becomes 16 at 9:16), and `verify` counts the black of an end card's build as planned.
- `legal`: the `legal_super` template, the brief's line centred at the foot of the frame for the seconds the plan gives the cue.
- `caption`, in any manifest: burned in by libass in the `caption` style of `data/text_styles.json`, each cue for its own seconds (from the start of its shot where it names one), in capitals and without edge punctuation (a number keeps its `%` or currency sign) as the reel captions are. The script is written once to the graphics cache as `captions-<hash>.ass` and reused while the cues stay the same; `ffkit plan` says how many cues the render burns. A caption over a face or over the graphic of its shot moves with `--caption-places FILE` (`side-files.md`). The cues' timing is dramaturgy's, from the voice lines, so nothing is transcribed. For word-by-word captions with a highlight, transcribe the voice and lay cards instead (`fonts-and-captions.md`, ff-montage `references/captions.md`).
- `logo`, in any manifest, ad or not: the `logo` template, the cue's picture in its corner at its width and with its fades, for the cue's range, such as a watermark over the whole film. `ffkit plan` and `ffkit verify` warn (`logo_small`) when a logo is drawn narrower than 0.15 of the frame's short side, where a wordmark's letters blur (one film judged by eye, UNTESTED beyond it); the size is the package's, so it is raised there and never by ffkit.

All of them sit inside the safe area of the frame's aspect, the widest margin of every placement in `data/aspect_safe.json`. The figures and their sources are in the changelog and the data file; those for TikTok are a third party's measure and UNTESTED. `ffkit plan` counts a legal cue as drawn.

Graphics of the user's own (a title, a lower third) still go through `--graphics`, and are laid together with these.

## An aspect version

`dramakit package export PACKAGE --assembly-manifest OUT --version ID --aspect RATIO` writes one manifest for a cut-down version at an aspect. Bind it as any manifest, then:

```bash
ffkit reframe-film MANIFEST --aspect 9:16 --out DIR/reframe-916
ffkit reframe-film MANIFEST --aspect 9:16 --box S04=1.5:820,300,260,260 --out DIR/reframe-916
ffkit render MANIFEST --out DIR --name NAME-916 --reframe DIR/reframe-916/reframe.json
```

- `reframe-film` writes one crop path for each take the manifest shows and `reframe.json`, the map `--reframe` reads. It needs OpenCV and never overwrites a file.
- `--box SHOT=T:X,Y,W,H` names the thing to follow in the take of a shot, in source pixels at T seconds of its file; repeat it to re-seed. A box for a shot with no take stops the run.
- A shot whose `keep_in_frame` holds the product and that has no `--box` is warned of: no detector finds a product, so its crop follows faces or motion. Look at that crop before the version goes on.
- Verify the version with the options of its render, as for any render.

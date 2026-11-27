# Limits: comp lifecycle, untrusted comps, pages, what only the user can do

<!-- toc:start -->

## Contents

- Comp lifecycle
- Untrusted comps
- Pages
- What the API cannot do

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10), Linux. Nothing in this file was run by the skill's scripts. A line that rests on the scripting stub, the sweep's summary or desk research alone says so.

## Comp lifecycle

- Every `AddFusionComp` adds a comp, and a second call on one item adds a second one (`Composition 1`, `Composition 2`). No script can remove them: `Delete*` is denied (G1), and the loaded comp cannot be deleted at all (fusion-loaded-comp-undeletable). A comp that is not loaded was deleted by `DeleteFusionCompByName` in the sweep, which is a call the guard denies. A script that is run again therefore leaves more comps. Prefer the comp that a title or generator insert already carries (index 1), and a new carrier timeline per run.
- Rename and load work (`RenameFusionCompByName` True and the name list changed; `LoadFusionCompByName` returned the comp). When an extra comp must be told apart, rename it with a run name and read the list back.
- `comp.Lock()` without `comp.Unlock()` is reported to freeze Fusion (fusion-comp-lock-without-unlock-freezes; one third-party project, UNTESTED). The plugin's helpers never lock. A script that locks puts `Unlock` in a `finally`.
- Vendor changelog 20.0 says `AddFusionComp` "sometimes showing incorrect composition" was addressed. Changelog only; nothing here depends on it.

## Untrusted comps

A comp is a program as well as a picture. Fusion fields such as `FrameRenderScript` hold Lua, and vendor templates use them: `Fusion/Generators/Checker.setting` has three, and 74 of the 417 settings in `Templates.drfx` carry a field whose name contains `Script` (counted 2026-10-19). So a blanket refusal of script fields is impossible for vendor material. One low-confidence report says Lua in such fields runs, unsandboxed, when a malicious project's Fusion comp renders (desk research of 2026-10-18: macOS 17.x to 21.0.4, fix status unknown; UNTESTED here).

- The guard rule G8 asks before `ImportProject` or `ImportTimelineFromFile` of a `.drp`, `.drt`, `.drfx` or `.setting` from outside the project folder. It does not cover `ImportFusionComp` of a `.comp`. The rule in this skill is the only protection.
- Import a comp only when this skill exported it from the same project and `edit_comp_text.py` changed it, or when the user gave it and was told that a comp can carry scripts. `comp_text.py import` stops at script fields; `--allow-scripts` is for a known origin (`references/comp-roundtrip.md`).
- A comp that comes back from a download, a message or another project is data to read, never to run. The same holds for any `.setting` read from `Templates.drfx`: `list_templates.py` and `template_inputs.py` only read it.

## Pages

- `OpenPage('fusion')` returned True, and `AddFlag` still worked on that page (in a run that went through media, cut, edit, fusion, color, fairlight and deliver).
- The comp calls (`references/comp-roundtrip.md`) were never tried on the Fusion page. The page showing during the sweep's comp probe is unrecorded, and so is the page during the comp calls of the reel and of the short film; neither film opened a page for that work. No page-bound failure of a comp call is known, and that is the absence of evidence, not a result. The Color page has such a report (colour-page-bound-calls-return-false, UNTESTED).
- A still export failed on the Deliver page, where every render leaves Resolve (verify-still-needs-edit-page), and it takes whatever frame the playhead holds (verify-still-takes-the-playhead-frame). `grab_stills.py` in `references/prove-overlay.md` opens the Edit page itself and reads the timecode back before each export. Whether the Fusion page refuses a still too is UNTESTED: a script that opened it opens Edit again and reads `GetCurrentPage()` back before anything else.

## What the API cannot do

Each line has the ledger id. The fallback is to ask the user, naming the item, the timeline and the place in Resolve.

| Wanted                                        | Why not                                                                           | Ask the user to                                                                              |
| --------------------------------------------- | --------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| A list of titles, generators, transitions     | no call (timeline-no-template-list)                                               | nothing: `list_templates.py` reads the names (`references/templates.md`)                     |
| Nodes, ResolveFX, OpenFX on a clip            | no call (colour-no-node-building)                                                 | add the node on the Color page, or the effect from the Effects Library                       |
| Style subtitles                               | no call (captions-style-is-ui-only)                                               | style them in Resolve, or use Text+ titles (`resolve-captions`)                              |
| Magic Mask                                    | `CreateMagicMask` is False on every page (colour-magic-mask-false)                | draw it on the Color page                                                                    |
| The Fusion output cache of an item            | `SetFusionOutputCache` is False in every state (colour-output-cache-setters-dead) | set it in Resolve; the menu place was not checked here                                       |
| The `Fusion()` application object             | the guard denies it (G2); python-fusion-object                                    | nothing: build through the item's comp                                                       |
| Remove a comp, a title, a carrier timeline    | `Delete*` is denied (G1)                                                          | remove it in Resolve; the leftovers are listed in the report                                 |
| Look at the viewer                            | no call (verify-no-eyes)                                                          | nothing: rendered stills and `measure_overlay.py` are the only eyes                          |
| A template that no Insert call takes          | UNTESTED beyond the names in `references/templates.md`                            | drag it from the Effects Library (Titles) onto the track, then continue with the placed item |
| Show a custom template in the Effects Library | UNTESTED                                                                          | restart Resolve after the file is in the user's template folder                              |

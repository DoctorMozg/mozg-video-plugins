# Traps: fusion

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- fusion-comp-lock-without-unlock-freezes: comp.Lock without Unlock
- fusion-comp-script-fields-run: ImportFusionComp of a comp with script fields
- fusion-addmodifier-plants-frame-zero-key: Fusion tool AddModifier BezierSpline
- fusion-color-bars-checker-not-insertable: InsertFusionTitleIntoTimeline for Fusion/* templates
- fusion-enabled-element-inputs-appear-late: Fusion tool SetInput on Text+ element inputs
- fusion-importfusioncomp-adds-or-replaces: TimelineItem.ImportFusionComp
- fusion-importfusioncomp-needs-wrapper: TimelineItem.ImportFusionComp of a template .setting
- fusion-macro-title-inputs-unproven: Fusion tool SetInput and FindTool on macro titles
- fusion-managed-colour-fill-is-scene-linear: Text+ and Background fill on a colour-managed project
- fusion-setinput-returns-none: Fusion tool SetInput
- fusion-textplus-center-y-from-bottom: Text+ Center
- fusion-addfusioncomp-piles-up: TimelineItem.AddFusionComp
- fusion-insert-default-length: InsertFusionTitleIntoTimeline item length
- fusion-loaded-comp-undeletable: Fusion comp delete
- fusion-saver-names-inner-tool: Saver (MediaOut) of an imported template comp
- fusion-text-title-has-no-comp: InsertTitleIntoTimeline Text

<!-- toc:end -->

## fusion-comp-lock-without-unlock-freezes: comp.Lock without Unlock

Severity: hang. Status: UNTESTED.
Happens: One report from a single-author 21.1 project says that a script that calls comp.Lock() and never calls comp.Unlock() freezes Fusion.
Do: Pair every comp.Lock() with comp.Unlock(), including when the script fails midway.
Evidence: https://github.com/brunocbreis/monet-resolve

## fusion-comp-script-fields-run: ImportFusionComp of a comp with script fields

Severity: destructive. Status: UNTESTED.
Happens: A comp can carry Lua in script fields such as FrameRenderScript, and vendor templates do (74 of 417 settings in Templates.drfx have a field with Script in its name). One low-confidence 2026-10-18 report says such Lua runs unsandboxed when a malicious project's comp renders; fix status unknown.
Do: Import only comps this project exported. List script fields before ImportFusionComp and refuse them unless the user vouches for the origin. Guard rule G8 does not look at ImportFusionComp of a .comp.
Evidence: desk research 2026-10-18 (confidence low): Lua in FrameRenderScript runs on render, macOS 17.x to 21.0.4; Templates.drfx counted 2026-10-19: 74 of 417 settings carry a field with Script in its name; Fusion/Generators/Checker has three FrameRenderScript fields; guard_rules.py G8, read 2026-10-19: asks for ImportProject and ImportTimelineFromFile with a .drp, .drt, .drfx or .setting path from outside the project

## fusion-addmodifier-plants-frame-zero-key: Fusion tool AddModifier BezierSpline

Severity: silent. Status: UNTESTED.
Happens: A film reports that AddModifier(name, 'BezierSpline') plants a key at frame 0 holding the input's current value, so the first value is set before the modifier is added. No sweep run covers it.
Do: Write the first value, call AddModifier, set each key with SetInput(name, value, frame) and read frame 0 and every key back (dvrkit.fusion.animate does).
Evidence: phone-footage reel build, animate helper: AddModifier plants a frame-0 key with the current value, so the first value is set before it; phone-footage reel build, animate helper: a stray key shows up as a wrong value at frame 0 or at a key, so all of them are read back

## fusion-color-bars-checker-not-insertable: InsertFusionTitleIntoTimeline for Fusion/* templates

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Color Bars and Checker, two Fusion/Generators templates in Templates.drfx, answered None to all five Insert calls (Title, FusionTitle, Generator, FusionGenerator, OFXGenerator). The other 141 Fusion/* settings were not tried, so which of them an Insert call takes is unknown.
Do: Do not expect an Insert call to take every name in Templates.drfx. On None, ask the user to drag the template from the Effects Library, or build the picture in a comp from Background and Merge tools.
Evidence: sandbox sweep of 2026-10-17: Color Bars and Checker gave None from InsertTitle, InsertFusionTitle, InsertGenerator, InsertFusionGenerator and InsertOFXGenerator; Templates.drfx read 2026-10-19: both names sit in Fusion/Generators, among 143 Fusion/* settings

## fusion-enabled-element-inputs-appear-late: Fusion tool SetInput on Text+ element inputs

Severity: silent. Status: UNTESTED.
Happens: Two films report that enabling a Text+ element (Enabled1 to Enabled3) makes its inputs appear, and that early writes to a freshly enabled element vanish silently. Both write with a read-back and a retry. No sweep run isolated this.
Do: Set every EnabledN first, then write each input and read it back, repeating a few times with a short pause (dvrkit.fusion.put does: 10 tries, 0.02 s).
Evidence: short film build, style helper: enabling an element makes its inputs appear, so all three are switched before anything else is set; phone-footage reel build: inputs appear lazily and writes can vanish silently; put retries until the value reads back

## fusion-importfusioncomp-adds-or-replaces: TimelineItem.ImportFusionComp

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The stub says the import adds a new composition, yet in the first sweep the item listed one name after it. With a template wrapped in Composition { ... } the names grew by one, the call returned the comp and the picture rendered from it (2026-11-06).
Do: Compare GetFusionCompNameList() before and after the import, load the wanted comp by name and prove the picture with a rendered still.
Evidence: sandbox sweep of 2026-10-17: ImportFusionComp returned a comp with 4 tools; the item then listed ['Composition 1']; DaVinciResolveScript.pyi 21.1.1.10: ImportFusionComp imports a composition by creating and adding a new composition for the item; sandbox sweep of 2026-10-17: a rendered frame changed as the graph said (frames not kept); sandbox probe of 2026-11-06 (a sandbox project): rendered frames read back

## fusion-importfusioncomp-needs-wrapper: TimelineItem.ImportFusionComp of a template .setting

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A title template is a .setting that holds a bare Tools table. ImportFusionComp took it as a composition only after it was wrapped in Composition { ... } with a Saver; how the bare file fails was not recorded.
Do: Wrap the template's Tools in a Composition with a Saver (MediaOut1) that names the macro's inner output tool, write it to a file the import can read and compare GetFusionCompNameList() before and after.
Evidence: sandbox probe of 2026-11-06 (a sandbox project): rendered frames read back; the wrapped template imported, its inputs took the text and a rendered frame carried it

## fusion-macro-title-inputs-unproven: Fusion tool SetInput and FindTool on macro titles

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A template macro (a GroupOperator publishing Input1, Input2 as InstanceInputs) took its text through SetInput on the macro tool, found by FindTool; each input read back and a rendered frame carried the text (one template, 2026-11-06). Vendor titles such as Clean and Simple were not opened: UNTESTED.
Do: Import the template as in fusion-importfusioncomp-needs-wrapper, write each slot by its published id, read it back and measure a still. For a vendor macro title do the same on a carrier before relying on it.
Evidence: Templates.drfx read 2026-10-19: 79 of 111 Edit/Titles settings and all 23 Edit/Generators hold a GroupOperator with InstanceInput blocks; sandbox sweep of 2026-10-17: Clean and Simple accepted by InsertFusionTitleIntoTimeline; its comp was not opened; sandbox probe of 2026-11-06 (a sandbox project): rendered frames read back

## fusion-managed-colour-fill-is-scene-linear: Text+ and Background fill on a colour-managed project

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: On the reel's colour-managed project (davinciYRGBColorManagedv2) Fusion colour is scene-linear: a fill of 1.0 showed as a diffuse white card at about 72 percent, so the reel used 12 for white on 32-bit float tools. On the short film's davinciYRGB project fill values were display values (0.5 showed as half grey).
Do: Read colorScienceMode before choosing a fill, run image tools in 32-bit float, render a still and measure the ink. Do not assume that 1.0 is white.
Evidence: phone-footage reel build, captions and graphics: 1.0 shows as a diffuse white card at about 72 percent, so text white is 12, on 32-bit float tools; phone-footage reel build, overlay helper: Fusion RGB is scene-linear here, white needs 10 or more; WHITE is (12, 12, 12); short film build, overlay helper: Fusion colours are display values on this project, 0.5 shows as half grey

## fusion-setinput-returns-none: Fusion tool SetInput

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: SetInput returns None whether or not it worked.
Do: Read the value back or compare rendered pixels.
Evidence: sandbox sweep of 2026-10-17: fusion

## fusion-textplus-center-y-from-bottom: Text+ Center

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Text+ Center is a point in fractions of the frame: x counts from the left and y from the bottom, so y 0.1 is near the bottom edge, not the top. The reel converts pixel layouts with y = 1 - pixel_y / height; the short film states its heights as fractions counted from the bottom.
Do: Convert pixel positions with x / width and 1 - y / height, then measure the ink on a rendered still against the wanted box.
Evidence: phone-footage reel build, fusion_center helper: Fusion counts x from the left and y from the bottom, both as a fraction of the frame; short film build, overlay helper: heights are Text+ Center values, a fraction of the frame counted from the bottom

## fusion-addfusioncomp-piles-up: TimelineItem.AddFusionComp

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Each AddFusionComp call adds one more comp to the item (Composition 1, then Composition 2). Rename and load work, but a script cannot remove comps: the guard denies Delete* and the loaded comp cannot be deleted at all. A script that runs again leaves more comps. GetAttrs COMPS_Name differs from the listed name.
Do: Use the comp an Insert call already carries (index 1), call AddFusionComp once per item and rename extras with a run name. Identify a comp by the item's name list, not by COMPS_Name. Leave removing comps to the user.
Evidence: sandbox sweep of 2026-10-17: two AddFusionComp calls listed Composition 1 and Composition 2; rename True, load returned the comp; sandbox sweep of 2026-10-17: delete of the loaded comp False, delete of a comp that was not loaded True; sandbox sweep of 2026-10-17, two runs: comp attrs COMPS_Name Composition4 and Composition6 against the listed Composition 1 and 2

## fusion-insert-default-length: InsertFusionTitleIntoTimeline item length

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Titles and generators made by the Insert calls came in 150 frames long (5 s at the sweep timeline's 30 fps), whatever the neighbouring clips lasted (60 frames each). Text, Text+, Solid Color and Background were all 150 frames.
Do: Read GetDuration() of the returned item. To set the length, mark in and out on an empty carrier timeline before the insert (the reel and the short film did), then read the duration back.
Evidence: sandbox sweep of 2026-10-17: Text, Text+, Solid Color and Background each 150 frames, inserted beside two 60-frame clips at 108000 and 108060; sandbox sweep of 2026-10-17: Text+ inserted at the playhead of a timeline holding a 90-frame clip landed on V1, 150 frames long

## fusion-loaded-comp-undeletable: Fusion comp delete

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Deleting or renaming comps works, except that the loaded comp cannot be deleted.
Do: Add and load a new comp. Leave deleting to the user.
Evidence: sandbox sweep of 2026-10-17: fusion

## fusion-saver-names-inner-tool: Saver (MediaOut) of an imported template comp

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A Saver whose input names the macro group's own MainOutput1 renders nothing: the render fails with 'No frame available for MediaOut1'. One that names the inner tool the group's output comes from (for example FinalMerge.Output) renders.
Do: Read the tool the macro's MainOutput1 InstanceOutput points at (SourceOp) and connect the Saver to that tool.
Evidence: sandbox probe of 2026-11-06 (a sandbox project): rendered frames read back; two renders of the carrier failed with the group's output named; the one with the inner tool rendered

## fusion-text-title-has-no-comp: InsertTitleIntoTimeline Text

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The Text title made by InsertTitleIntoTimeline is a generator item with 0 Fusion comps, so there is no comp to read or style. InsertFusionTitleIntoTimeline('Text') answered with a video item, and Text+ gives a video item with 1 comp. Solid Color is a generator with 0 comps as well.
Do: Insert Text+ with InsertFusionTitleIntoTimeline for anything that must be styled or read back. Check GetFusionCompCount() on the returned item before reaching for a comp.
Evidence: sandbox sweep of 2026-10-17: Text from InsertTitleIntoTimeline is a generator, 150 frames, 0 comps; Text+ video, 1 comp; Solid Color generator, 0 comps; sandbox sweep of 2026-10-17, two runs: Text accepted by Title (generator) and by FusionTitle (video); the comp count of the second was not read

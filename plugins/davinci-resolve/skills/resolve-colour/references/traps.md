# Traps: colour

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- colour-getnodegraph-none-after-openpage: GetNodeGraph right after OpenPage
- colour-copygrades-overwrites-grade: CopyGrades
- colour-ai-colour-tools-have-no-call: Studio AI colour tools in the scripting API
- colour-cube-has-no-colour-space: A .cube LUT and the project's colour space
- colour-default-version-name-varies: GetVersionNameList and the default colour version
- colour-drx-edit-offline: ApplyGradeFromDRX
- colour-drx-frame-header-descriptor: zstd frame header of an edited DRX body
- colour-graph-handle-per-version: LoadVersionByName
- colour-hlg-clips-without-output-drt: outputDRT for an HLG clip on a Rec.709 timeline
- colour-lut-must-be-in-library: SetLUT
- colour-magic-mask-false: CreateMagicMask
- colour-mcp-lut-tools-wrong-folder: generate_lut
- colour-no-node-building: adding nodes
- colour-output-cache-setters-dead: SetColorOutputCache
- colour-setcdl-no-readback: SetCDL
- colour-timeline-graph-drx-does-nothing: ApplyGradeFromDRX on Timeline.GetNodeGraph()
- colour-validate-dctl-shallow: ValidateDCTL
- colour-analyze-dolby-vision-false: Timeline.AnalyzeDolbyVision
- colour-exportlut-reads-cdl-back: ExportLUT as a read-back of a grade
- colour-grabstill-leaves-a-still: Timeline.GrabStill adds a still to the gallery
- colour-page-bound-calls-return-false: ExportLUT and other Color-page calls
- colour-removed-group-stays-in-project: RemoveFromColorGroup and the project's colour groups

<!-- toc:end -->

## colour-getnodegraph-none-after-openpage: GetNodeGraph right after OpenPage

Severity: crash. Status: UNTESTED.
Happens: A single-author 21.1 project reports that GetNodeGraph returns None right after OpenPage('color'), with two Resolve crashes there and one crash from a script's LoadProject.
Do: Save the project and wait after OpenPage('color') before calling GetNodeGraph, and treat a None result as not ready.
Evidence: https://github.com/brunocbreis/monet-resolve; sandbox check of 2026-11-05: Timeline.GetNodeGraph() right after OpenPage('color') returned a graph of 0 nodes, not None, and nothing crashed; a clip's graph at that moment was not tried

## colour-copygrades-overwrites-grade: CopyGrades

Severity: destructive. Status: UNTESTED.
Happens: A third-party project reports on 21.1.0.14 that TimelineItem.CopyGrades replaces the target item's grade wholesale, returns True and creates no version. The stubs describe it as copying the current node stack layer grade to the same layer of each target item.
Do: Treat CopyGrades as destructive and unversioned: back up the project first and confirm the target item on a rendered frame.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp; stubs 21.1.1.10, read 2026-10-19: CopyGrades docstring

## colour-ai-colour-tools-have-no-call: Studio AI colour tools in the scripting API

Severity: silent. Status: UI-ONLY.
Happens: The 21.1.1.10 stub declares no call for relight, depth map, face refinement, auto colour, colour match or the colour warper. The only AI-style colour calls, CreateMagicMask and RegenerateMagicMask, answered False on the Color page. Stub search only; nothing was run for the tools themselves.
Do: Treat these tools as UI-only: script the base grade, then tell the user which tool to open in the Color page and the value to aim at.
Evidence: stubs 21.1.1.10, searched 2026-10-19: no declaration matches relight, depth map, face refinement, colour match or warper; AutoColor matches only the setting isAutoColorManage; sandbox sweep of 2026-10-17: CreateMagicMask('F'), ('B'), ('BI') and RegenerateMagicMask answered False on the Color page

## colour-cube-has-no-colour-space: A .cube LUT and the project's colour space

Severity: silent. Status: UNTESTED.
Happens: SetLUT takes a name and the cube headers seen here carry a size, not a colour space. The phone-footage reel's 65-point cube was made for its managed DaVinci WG/Intermediate project, the short film's 33-point cube is a display-referred grade for an unmanaged one. What a cube does in the other kind of project was not measured.
Do: Read the project's colour settings before SetLUT, put the space into the file name, stop when the settings differ from what the look assumes, and prove the look on stills.
Evidence: phone-footage reel build, look: make_look renders a 65-point .cube in DaVinci Intermediate for the davinciYRGBColorManagedv2 project; short film build, look: a display-referred grade on 0..1 colours, written for a project without colour management; cube headers seen: LUT_3D_SIZE 17 only (generate_lut, sandbox sweep of 2026-10-17); no run applied a cube in the other kind of project

## colour-default-version-name-varies: GetVersionNameList and the default colour version

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The unnamed first version read as 'Version 1' under the local type for the phone clip (two runs). On fresh clips of a generated file the local list held only the added names and 'Version 1' sat under the remote type (two other runs). The cause was not isolated.
Do: Read GetVersionNameList(0), GetVersionNameList(1) and GetCurrentVersion() before any version call and use the names that came back. Never load or rename the default version by an assumed name.
Evidence: sandbox sweep of 2026-10-17: GetCurrentVersion {'versionName': 'Version 1', 'versionType': 0}; GetVersionNameList(0) ['Version 1']; sandbox sweep of 2026-10-17: versions {'names': ['Version 1', 'cap-warm'], current cap-warm}; sandbox sweep of 2026-10-17: AddVersion local read back ['agent-local']; AddVersion remote read back ['Version 1', 'agent-remote']; sandbox sweep of 2026-10-17: AddVersion local read back ['first-local']; AddVersion remote read back ['Version 1', 'first-remote']

## colour-drx-edit-offline: ApplyGradeFromDRX

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A DRX grade is XML whose body blobs are one byte followed by a zstd frame of a protobuf. Editing the floats and re-encoding with zstd -1 --no-check gave the edited picture (white (128,255,205) for a requested (128,255,204)); re-encoding through a pipe changes the frame header, zstd -d accepted it, but the picture did not change.
Do: Re-encode to a file with zstd -1 --no-check, apply it with Graph.ApplyGradeFromDRX, and compare rendered pixels.
Evidence: sandbox sweep of 2026-10-17: colour

## colour-drx-frame-header-descriptor: zstd frame header of an edited DRX body

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Resolve's DRX bodies are zstd frames with header descriptors 0x60 and 0x20; zstd -1 -q -f --no-check from a file reproduces both byte for byte. A pipe gave 0x04. The edit with a 0x04 frame was ignored and the 0x60 edit took effect (two runs), both answering True. The header is the suspected cause.
Do: Pack an edited message to a file with zstd -1 -q -f --no-check and check that the descriptor equals the original's before applying; prove the grade on stills. Refines colour-drx-edit-offline.
Evidence: offline check 2026-10-19, zstd 1.5.5, exports of the two runs: both bodies (265 and 129 bytes) reproduced by zstd -1 -q -f --no-check from a file; same check: the default file form gave descriptors 0x64 and 0x24, a pipe gave 0x04 (136 bytes for body 2); neither matched Resolve's frame; patched files read 2026-10-19: the first run edited body descriptor 0x04, white stayed (255,255,255); the second run 0x60, white (128,255,205) for a wanted (128,255,204); no run applied both packings of one message, so the header is not isolated as the cause

## colour-graph-handle-per-version: LoadVersionByName

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A node graph handle belongs to the version it was fetched under. AddVersion makes the new version current, and the current version cannot be deleted.
Do: Fetch the graph again after LoadVersionByName or AddVersion.
Evidence: sandbox sweep of 2026-10-17: colour

## colour-hlg-clips-without-output-drt: outputDRT for an HLG clip on a Rec.709 timeline

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: In the reel's colour-managed project (Rec.2100 HLG input, DaVinci WG/Intermediate timeline, Rec.709 Gamma 2.2 output) about 19 percent of the HLG phone clip's pixels clipped without the DaVinci tone-mapping DRT. With it the final stills read clipping 0 to 0.06 percent. How the 19 percent was counted is not recorded.
Do: Read colorScienceMode, colorSpaceInput, colorSpaceTimeline, colorSpaceOutput and outputDRT first; for HLG on Rec.709 ask the user to set outputDRT to DaVinci, then measure the clipped share on stills.
Evidence: phone-footage reel build, look: input Rec.2100 HLG, timeline DaVinci WG/Intermediate, output Rec.709 Gamma 2.2 with the DaVinci tone-mapping DRT; without the DRT about 19 percent of the pixels clip; phone-footage reel build, look check: the real run measured luma 66 - 112, clipping 0 - 0.06 percent, shadow cast 0.6 - 3.6; phone-footage reel build, stage settings check: the five colour keys, outputDRT being DaVinci, are refused when they differ

## colour-lut-must-be-in-library: SetLUT

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: SetLUT and GetLUT belong to the node graph (item.GetNodeGraph()). A LUT must lie inside Resolve's LUT library (/opt/resolve/LUT, user-writable) and is named relative to it; any other path is invisible and SetLUT returns False.
Do: Copy the .cube into /opt/resolve/LUT/<own folder>/, call RefreshLUTList(), wait about a second, SetLUT(1, '<folder>/name.cube') and confirm with GetLUT(1).
Evidence: sandbox sweep of 2026-10-17: colour; sandbox test of 2026-10-17: colour

## colour-magic-mask-false: CreateMagicMask

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: CreateMagicMask('F'), ('B') and ('BI') and RegenerateMagicMask returned False on the Color page (one run); 'X' joined them in two other runs that did not record the page. No run made a mask.
Do: Do not plan on Magic Mask from a script. Ask the user to make it in the Color page.
Evidence: sandbox sweep of 2026-10-17: colour; sandbox sweep of 2026-10-17: OpenPage color True, then CreateMagicMask F, B, BI and RegenerateMagicMask all False; sandbox sweep of 2026-10-17, two runs: CreateMagicMask F, B, BI, X and RegenerateMagicMask all False, page not recorded

## colour-mcp-lut-tools-wrong-folder: generate_lut

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: generate_lut and update_dctl, tools of a Resolve MCP server registered by hand, wrote a valid 17-point .cube (4,913 rows, every point matched the transform) and a .dctl (byte for byte) into ~/.local/share/DaVinciResolve/LUT/MCP/, where SetLUT finds nothing by relative name or absolute path. Whether a restart changes this is untested.
Do: Write the cube with dvr-make-look, copy it into /opt/resolve/LUT/<own folder>/, then RefreshLUTList, SetLUT by the relative name and read GetLUT back. A file made by either tool needs the same copy.
Evidence: sandbox sweep of 2026-10-17: MCP server; sandbox test of 2026-10-17: MCP route

## colour-no-node-building: adding nodes

Severity: silent. Status: UI-ONLY. Builds: 21.1.1.10 confirmed.
Happens: No call adds a node, creates a mask or applies a ResolveFX or OpenFX plug-in to a clip; only Fusion comps are addressable. Whether a DRX or DRT carrying effects imports was not tried.
Do: Author grades as data (CDL, LUT, DRX) and apply them. Leave node building to the user.
Evidence: sandbox sweep of 2026-10-17: what the API cannot do

## colour-output-cache-setters-dead: SetColorOutputCache

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The item-level SetColorOutputCache and SetFusionOutputCache return False in every state. The node cache modes on the graph (-1 auto, 0 off, 1 on) read back exactly.
Do: Use the graph's cache modes and read them back.
Evidence: sandbox sweep of 2026-10-17: colour

## colour-setcdl-no-readback: SetCDL

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: SetCDL is exact in pixels but has no read-back; its return value says nothing about the picture.
Do: Render a frame (ExportCurrentFrameAsStill or a short render) and compare pixels against the ungraded source.
Evidence: sandbox sweep of 2026-10-17: colour; sandbox test of 2026-10-17: colour

## colour-timeline-graph-drx-does-nothing: ApplyGradeFromDRX on Timeline.GetNodeGraph()

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The timeline's own graph reads 0 nodes on the Edit and Color pages. ApplyGradeFromDRX of a CDL grade on it returns True, the graph still reads 0 nodes, and the render is ungraded (means within 1-3 code values of the source); the same DRX on a clip's graph grades the render. A timeline graph a person has graded once was not tried.
Do: Apply a DRX to each clip's graph (item.GetNodeGraph()) in a new version and judge it by a rendered frame. A timeline grade, a grain node included, is the user's in the Color page.
Evidence: sandbox check of 2026-11-05: a warm CDL grabbed as a DRX, applied to the timeline graph of a three-clip 24 fps timeline and, as the control, to one clip's graph; both rendered and measured

## colour-validate-dctl-shallow: ValidateDCTL

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Resolve.ValidateDCTL only checks that a main transform exists.
Do: Do not read True as proof that a DCTL renders correctly. Render a frame and compare pixels.
Evidence: sandbox sweep of 2026-10-17: MCP server

## colour-analyze-dolby-vision-false: Timeline.AnalyzeDolbyVision

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Timeline.AnalyzeDolbyVision([item], DLB_BLEND_SHOTS) answered False on a sandbox timeline in two runs; DLB_BLEND_SHOTS read 1.0. The cause was not isolated and no run set up a Dolby Vision project first.
Do: Treat Dolby Vision analysis as UI-only until a Dolby Vision setup is tried; ask the user to analyse in the Color page.
Evidence: sandbox sweep of 2026-10-17, two runs: DLB_BLEND_SHOTS 1.0, Timeline.AnalyzeDolbyVision False; sweep script read 2026-10-19: one short clip on a new timeline and one call, no project setting changed first

## colour-exportlut-reads-cdl-back: ExportLUT as a read-back of a grade

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: item.ExportLUT(EXPORT_LUT_33PTCUBE, new path) on the Color page wrote a 33-point cube of 35,937 rows for a clip whose CDL slope was 0.7 1.0 1.3. The mid-grey row read 0.349996 0.499992 0.649989, so a CDL comes back as numbers, which SetCDL cannot give (colour-setcdl-no-readback).
Do: Export to a new absolute path and read the mid-grey row (index 16 + 33 * (16 + 33 * 16)); still prove the look on stills.
Evidence: sandbox sweep of 2026-10-17, ExportLUT 33-point True: size 33, 35937 entries, mid-gray (0.5,0.5,0.5) maps to 0.349996 0.499992 0.649989 for the cool CDL; sweep script read 2026-10-19: SetCDL(COOL) with slope 0.7 1.0 1.3 on the first clip, then ExportLUT of that clip, all on the Color page

## colour-grabstill-leaves-a-still: Timeline.GrabStill adds a still to the gallery

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Each GrabStill adds one still to the current album: 5 to 6 in one run, 1 to 2 in another. The still stays in the project's gallery. The sweep removed its stills with DeleteStills, a Delete* call that the plugin's guard denies (G1), so a script of the plugin cannot clean up.
Do: Label the still with SetLabel (it reads back) so the user can find it, name it in the report and leave deleting to the user.
Evidence: sandbox sweep of 2026-10-17: GrabStill adds one still (album 5 to 6, readback PASS); DeleteStills True; ImportStills of a .drx and of a .png each read back 6; sandbox sweep of 2026-10-17: GetStills before 1 still, after one GrabStill 2 stills; sandbox sweep of 2026-10-17: SetLabel True and the label read back as 'agent-label'; DeleteStills True, album 0; guard engine run offline 2026-10-19: DeleteStills in a run_script text is denied by G1

## colour-page-bound-calls-return-false: ExportLUT and other Color-page calls

Severity: quirk. Status: UNTESTED.
Happens: A third-party project reports that ExportLUT needs the Color page and that AddVersion and ApplyGradeFromDRX return False on Edit; none was tried here off Color. Its ExportStills claim failed here (a run exported on Edit); its thumbnail claim held (GetCurrentClipThumbnailImage None on Edit in four runs).
Do: Open the Color page with OpenPage before ExportLUT, AddVersion and ApplyGradeFromDRX, as the sweep did, and read each result back. Thumbnails need the Color page too.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp; sandbox sweep of 2026-10-17: right after OpenPage edit, GrabAllStills, SetLabel and ExportStills answered True and the exported still file was found; sandbox sweep of 2026-10-17, four runs: GetCurrentClipThumbnailImage None on the Edit page; a 288x162 dict on the Color page in three of them

## colour-removed-group-stays-in-project: RemoveFromColorGroup and the project's colour groups

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: RemoveFromColorGroup answered True in one run (the group held 1 clip and 1 pre-clip node before) and the group stayed in the project: the group list in a later run still held it. DeleteColorGroup answered True and removed a group there; the plugin's guard denies Delete* (G1).
Do: Give each run a new group name, read GetColorGroupsList() before a group call, name the group in the report and leave deleting to the user.
Evidence: sandbox sweep of 2026-10-17: AddColorGroup, AssignToColorGroup, RemoveFromColorGroup True; group note {'clips': 1, 'pre-clip nodes': 1}; sandbox sweep of 2026-10-17, a later run: DeleteColorGroup True; the list afterwards held only the group left from the earlier run, and the item read no group; guard engine run offline 2026-10-19: DeleteColorGroup in a run_script text is denied by G1

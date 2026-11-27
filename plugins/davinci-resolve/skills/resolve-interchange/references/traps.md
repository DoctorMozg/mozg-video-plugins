# Traps: interchange

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

## interchange-aaf-track-placement: AAF import

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: By default an AAF import puts the cuts on V2 and A2. insertAdditionalTracks False puts them on V1, and insertWithOffset is added on top of the start timecode ('01:00:05:00' gave 02:00:05:00).
Do: Pass insertAdditionalTracks False when V1 is wanted, and subtract the start timecode from any offset.
Evidence: sandbox sweep of 2026-10-17: interchange

## interchange-edl-loses-detail: EDL export

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: An EDL loses markers, turns 200 % into 250 %, and carries one video track only.
Do: Use OTIO or DRT when markers, retimes or several tracks matter.
Evidence: sandbox sweep of 2026-10-17: interchange; Lua run of 2026-10-15 on the free edition: export a timeline file

## interchange-fcp7-vertical-size: FCP7 XML export

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: FCP7 XML exports 1920x1080 for a vertical timeline.
Do: Do not use it for vertical timelines. Use OTIO or DRT.
Evidence: sandbox sweep of 2026-10-17: interchange

## interchange-otio-hand-written-shape: OTIO file shape

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: A generated OTIO file imports online with audio when it uses Clip.2 with media_references and an ExternalReference whose target_url is a bare absolute path. On Studio 21.1.1.10 the older Clip.1 shape imported online as well, with the same items; an earlier Lua run (2026-10-15, free edition) found Clip.2 the shape that worked. Editing the OTIO JSON (split, ripple) and importing it again works.
Do: Generate Clip.2 clips with media_references, import with importSourceClips True, and compare the imported items with the plan.
Evidence: sandbox sweep of 2026-10-17: interchange; Lua run of 2026-10-15 on the free edition: build a timeline from a script with OTIO; sandbox sweep of 2026-10-17: authored-clip2 and authored-clip1 gave the same online items and 3 audio items

## interchange-otio-offline-media: ImportTimelineFromFile

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: An OTIO import with importSourceClips False leaves the video items without a source frame (offline); with True both clips came online and the Media Pool gained clips. The stub documents True as the default, but the omitted key was never run.
Do: Pass importSourceClips True in the import options, and check that the imported items are online.
Evidence: sandbox sweep of 2026-10-17: interchange; sandbox sweep of 2026-10-17: explicit False, source frames None; sandbox sweep of 2026-10-17: explicit True, source frames 0 and 119, media matched

## interchange-otio-rate-and-in-point: OTIO import

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The frame rate stored in the OTIO file is ignored on import, and the in-point is one frame early at non-zero starts on 29.97 media. Markers and speed survive.
Do: Import OTIO only into a project at the cut's rate: the rate is fixed after the first timeline (timeline-frame-rate-fixed). Send a cut at another rate through FCPXML 1.10 (kept 30.0, 1080x1920 and exact 200 %) or DRT, and compare lengths and in-points.
Evidence: sandbox sweep of 2026-10-17: interchange; sandbox sweep of 2026-10-17: the OTIO of a 30 fps cut came back at 24.0 with 60-frame items, FCPXML 1.10 at 30.0; sandbox sweep of 2026-10-17: SetSetting timelineFrameRate 30 answered False on the imported timeline; sandbox sweep of 2026-10-17: project.SetSetting timelineFrameRate answered False in a project that has timelines

## interchange-drt-lossless-name: DRT import

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: DRT is the only lossless re-import, and its import ignores timelineName.
Do: Rename the imported timeline afterwards, and check the name is new before importing.
Evidence: sandbox sweep of 2026-10-17: interchange; stubs 21.1.1.10: ImportOptions.timelineName, 'not valid for DRT import'; the sweep log has no read-back of the name the DRT import gave; the DRT file stores the exported timeline's name in project.xml

## interchange-fcpxml-110-package: FCPXML 1.10 export

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: FCPXML 1.10 is exported as a package directory holding Info.fcpxml. The target must not exist yet.
Do: Pass a new path and read Info.fcpxml inside the directory.
Evidence: sandbox sweep of 2026-10-17: interchange; Lua run of 2026-10-15 on the free edition: export a timeline file

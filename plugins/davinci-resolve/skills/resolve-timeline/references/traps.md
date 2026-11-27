# Traps: timeline

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- timeline-duplicate-name-dialog: CreateTimelineFromClips
- timeline-delete-clips-scope: DeleteClips
- timeline-addtrack-audio-default-mono: AddTrack audio without a subtype
- timeline-append-end-frame-exclusive: AppendToTimeline
- timeline-append-errored-chunk-lost-on-save: AppendToTimeline chunked appends
- timeline-append-fifty-pictures-per-call: AppendToTimeline with up to 50 video clip infos in one call
- timeline-append-missing-track-lands-on-v1: AppendToTimeline
- timeline-append-overlap-trimmed: AppendToTimeline
- timeline-append-picture-only-upper-track: AppendToTimeline mediaType 1 with trackIndex 2 or higher
- timeline-constants-not-in-name-order: retime and zoom constants
- timeline-create-from-clips-drops-repeats: CreateTimelineFromClips
- timeline-fractional-rate-plan-blocked: timelineFrameRate and frame ids at 23.976, 29.97 or 59.94 fps
- timeline-insert-template-kind: InsertFusionTitleIntoTimeline
- timeline-item-pan-tilt-fitted-pixels: TimelineItem.SetProperties Pan and Tilt
- timeline-item-properties-clip-silently: SetProperties
- timeline-marker-frame-is-relative: AddMarker
- timeline-multicam-smart-switch-inert: PerformMulticamSmartSwitch
- timeline-no-track-subtype-setter: the layout of an existing audio track
- timeline-output-blanking-is-a-rectangle: output blanking
- timeline-recordframe-before-start-renders-empty: AppendToTimeline recordFrame before the start
- timeline-set-speed-replaces-item: SetSpeed
- timeline-set-speed-semantics: SetSpeed
- timeline-settings-order: timeline settings order
- timeline-smart-reframe-analysis-only: SmartReframe
- timeline-smartreframe-preconditions: SmartReframe preconditions and polling
- timeline-srt-needs-empty-timeline: SRT import
- timeline-still-ignores-in-out: AppendToTimeline of a still
- timeline-sync-needs-constants-and-tracks: AutoSyncAudio
- timeline-unique-id-new-on-duplicate: TimelineItem.GetUniqueId
- timeline-append-audio-range-unit: AppendToTimeline startFrame and endFrame of an audio-only media pool item
- timeline-append-video-sound-range: AppendToTimeline mediaType 2 for a video file with startFrame and endFrame
- timeline-duplicate-carries-grade: DuplicateTimeline
- timeline-frame-rate-fixed: project frame rate
- timeline-marker-red-yellow-readback: AddMarker with Red and Yellow, and the keys GetMarkers returns
- timeline-marker-refusals: AddMarker
- timeline-no-api-silence-removal-tools: Ripple Delete Silence, Remove Silence, IntelliCut
- timeline-no-template-list: titles, generators and transitions list
- timeline-picture-clip-default-properties: GetProperties
- timeline-playhead-read-after-set: SetCurrentTimecode
- timeline-retimed-source-end-slack: retimed clip source range
- timeline-set-start-timecode-shifts: SetStartTimecode
- timeline-srt-cue-start-rounding-other-rates: SRT cue start read back as a timeline frame at a rate other than 30 fps
- timeline-track-enabled-false-when-not-current: Timeline.GetIsTrackEnabled
- timeline-transitions: AddTransition

<!-- toc:end -->

## timeline-duplicate-name-dialog: CreateTimelineFromClips

Severity: hang. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A timeline name that already exists opens a blocking 'Unable to Create Timeline' dialog that freezes the API.
Do: List the existing timeline names first and use a new one, for every call that creates a timeline.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; sandbox sweep of 2026-10-17: modal dialogs

## timeline-delete-clips-scope: DeleteClips

Severity: destructive. Status: WORKAROUND. Builds: 21.1.1.10 confirmed. Guard: G1.
Happens: DeleteClips touches only the item passed (linked audio stays) and a ripple closes the gap. DeleteTrack refuses a locked track.
Do: Leave deleting to the user. To restructure a cut, build a new timeline from the items to keep.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-addtrack-audio-default-mono: AddTrack audio without a subtype

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: AddTrack('audio') with no subtype adds a mono track, although A1 of a new timeline is stereo. With a subtype it adds stereo, mono, 5.1 or quad as asked, GetTrackSubType reads it back, and DuplicateTimeline keeps every subtype.
Do: Always pass the subtype to AddTrack and read GetTrackSubType back before placing stems.
Evidence: sandbox check of 2026-11-04: AddTrack audio with stereo, mono, 5.1, none and quad read back stereo, mono, 5.1, mono and quad; the duplicate timeline read the same six subtypes

## timeline-append-end-frame-exclusive: AppendToTimeline

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: endFrame is exclusive and nothing is validated: an endFrame past the media end or a negative start makes an item longer than its media (the extra frames freeze), and start == end returns None. The call returns only the video items.
Do: Compute endFrame as last frame + 1, clamp it to the media's frame count, and check GetDuration() of what came back.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; sandbox test of 2026-10-17: timeline and marker

## timeline-append-errored-chunk-lost-on-save: AppendToTimeline chunked appends

Severity: silent. Status: UNTESTED.
Happens: A third-party project reports that an AppendToTimeline chunk that errored looks present in the live session but is lost when the project is saved (573 items came back as 500).
Do: Check the return value of every AppendToTimeline chunk, and compare the item counts again after SaveProject instead of trusting the live session.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp

## timeline-append-fifty-pictures-per-call: AppendToTimeline with up to 50 video clip infos in one call

Severity: silent. Status: UNTESTED.
Happens: The capability sweep appended at most 9 clips in one call. dvr-conform apply sends the pictures of a plan in chunks of 50 (PICTURE_CHUNK) and stops the run when the answer is shorter than the chunk or holds a None. Whether Resolve places all 50 of a chunk, in order, with the recordFrame of each, was never run against the real application.
Do: Apply one plan of more than 50 shots to a disposable project once and compare the item count and the start of the last item with the plan; if Resolve answers short, lower PICTURE_CHUNK in dvrkit.conform_build.
Evidence: dvrkit.conform_build.TimelineBuilder._place_pictures, chunks of PICTURE_CHUNK = 50; a short or None-holding answer raises BuildError (tests/test_conform_build_placement.py, fake Resolve only); no run against the real Resolve: dvr-conform apply was built against the fakes of tests/resolve_fakes

## timeline-append-missing-track-lands-on-v1: AppendToTimeline

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A trackIndex that names a track that does not exist lands on V1 without a word.
Do: Call AddTrack first and check GetTrackTypeAndIndex() of the appended item.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-append-overlap-trimmed: AppendToTimeline

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Overlaps are trimmed, not dropped: a second item whose recordFrame lies inside the first starts after it and loses its head. On separate video tracks both pictures stay in full, but the sound of both goes to A1 and the second sound is trimmed there.
Do: Put overlapping material on separate tracks, and read back start and duration of every item on the video and the audio tracks.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; sandbox sweep of 2026-10-17: overlap on one track and on two tracks

## timeline-append-picture-only-upper-track: AppendToTimeline mediaType 1 with trackIndex 2 or higher

Severity: silent. Status: UNTESTED.
Happens: dvr-conform apply puts each insert on V2 or higher as a picture alone, over a V1 that already holds the shots. The sweep measured pictures with their sound on two video tracks and mediaType 1 on V1; a picture alone on an upper track was never run, so its track, record frame and source range are not known.
Do: Apply one plan with an insert over two shots to a disposable project and read the insert back with GetItemListInTrack; the apply audit compares every insert with the plan and fails the run on a difference.
Evidence: follows from the plan format and the conform build, not from a Resolve run; ledger timeline-append-overlap-trimmed covers two video tracks with sound; timeline-append-missing-track-lands-on-v1 is why the tracks are added first; modelled on the fake Resolve only

## timeline-constants-not-in-name-order: retime and zoom constants

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: DYNAMIC_ZOOM_EASE_IN_AND_OUT and RETIME_OPTICAL_FLOW are 3, MOTION_EST_SPEED_WARP_BETTER is 5 and MOTION_EST_SPEED_WARP_FASTER is 6: the numbers do not run in the order the names suggest.
Do: Use the module constants by name, never literal numbers.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-create-from-clips-drops-repeats: CreateTimelineFromClips

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: It conforms to the project rate and silently drops a pool item that appears twice.
Do: Append repeated clips with AppendToTimeline and explicit ranges, and compare the item count with the plan.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-fractional-rate-plan-blocked: timelineFrameRate and frame ids at 23.976, 29.97 or 59.94 fps

Severity: silent. Status: UNTESTED.
Happens: dvr-conform plan counts whole frames only. A manifest timeline_fps that is not a whole number is read at the nearest whole rate and the plan is blocked (fractional_fps), because how Resolve sets timelineFrameRate and counts frame ids at the fractional rate was not measured.
Do: Set timeline_fps to the whole rate (24, 30, 60), or measure Resolve at the fractional rate before the plan may build it. A clip at 24000/1001 in a 24 fps timeline is not retimed in v1.
Evidence: follows from the code of dvrkit.conform_plan, not from a Resolve run: the manifest checker's fractional_fps warning is raised to a blocker and the plan counts frames at the nearest whole rate; the gate measures clips against the manifest's own rate, so a 24000/1001 clip in a 23.976 project gives one blocker, not one per clip (tests/test_conform_plan_layout.py, TestFractionalRate)

## timeline-insert-template-kind: InsertFusionTitleIntoTimeline

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Each Insert call takes only names of its own kind and answers None for the rest: Text+, Clean and Simple, Background Reveal and Digital Glitch are Fusion titles, Noise Gradient and Starfield Fusion generators, Solid Color a plain generator. Text is the exception: both title calls took it, the plain one as a generator with 0 comps. Color Bars and Checker took none of the five calls.
Do: Look the kind of a template up first and use the matching call; None means no item was made. A title that must be styled is Text+ from InsertFusionTitleIntoTimeline.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; sandbox sweep of 2026-10-17, two runs: the five Insert calls tried on ten names, the answers tabulated; sandbox sweep of 2026-10-17: InsertTitleIntoTimeline('Text') was a generator with 0 comps, Text+ a video item with 1 comp

## timeline-item-pan-tilt-fitted-pixels: TimelineItem.SetProperties Pan and Tilt

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Pan and Tilt count timeline pixels at the size the item is fitted to the frame, not at the file's size: pixels = Pan * fitted width / frame width. The fitted size follows the timeline's input scaling (a 640 by 320 PNG on 1920 by 1080 is 1920 by 960 under scaleToFit and 2160 by 1080 under scaleToCrop). Tilt is positive upward.
Do: Compute Pan, Tilt and zoom from the fitted size for the scaling the timeline has, set them with SetProperties, read GetProperties back and measure a rendered frame.
Evidence: sandbox probe of 2026-11-06 (a sandbox project): rendered frames read back; a logo placed with the fitted-size formula landed within 2 px of the planned corner under scaleToCrop (fill); the first build, computed for scaleToFit, sat flush against the corner

## timeline-item-properties-clip-silently: SetProperties

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Pan right and Tilt up are positive and a positive RotationAngle is counter-clockwise. Values clip silently, and one unknown key makes the whole call False.
Do: Set one key per call and read it back with GetProperties.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-marker-frame-is-relative: AddMarker

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A timeline marker's frameId counts from the timeline start, while item positions and recordFrame are absolute (a timeline starts at frame 86400 at 24 fps and 108000 at 30 fps, both 01:00:00:00).
Do: Add timeline.GetStartFrame() to a relative frame and subtract it the other way.
Evidence: sandbox measurement of 2026-10-18: frames; sandbox test of 2026-10-17: timeline and marker; sandbox sweep of 2026-10-17: absolute frame 108010 keyed at 108010; sandbox sweep of 2026-10-17: timeline start frame 108000 at 30 fps

## timeline-multicam-smart-switch-inert: PerformMulticamSmartSwitch

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: PerformMulticamSmartSwitch never produced a cut.
Do: Do not use it. Cut a multicam clip by item ranges instead.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-no-track-subtype-setter: the layout of an existing audio track

Severity: silent. Status: UI-ONLY. Builds: 21.1.1.10 confirmed.
Happens: No call changes the subtype of an audio track once it exists: AddTrack sets it, GetTrackSubType reads it, and there is no setter. A stereo clip on a track made mono by mistake plays its first channel only, 3 dB down on each side.
Do: Change the layout by hand in Resolve, or run dvr-tracks, which rebuilds the tracks on a copy of the timeline, names the level change of every clip it moves and leaves the old tracks for the user to remove.
Evidence: stub of 21.1.1.10 searched 2026-11-05: AddTrack, DeleteTrack, GetTrackSubType, SetTrackEnable, SetTrackLock and SetTrackName exist on a timeline, and no call sets a subtype; a film master of 2026-11 rendered with stereo clips on mono tracks: a sum of the first channel 3 dB down on each side nulled against it at -136 dB

## timeline-output-blanking-is-a-rectangle: output blanking

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Output blanking is a visible rectangle in pixels, not margins: zero values blank the whole frame.
Do: Pass the visible rectangle, and check a rendered frame.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-recordframe-before-start-renders-empty: AppendToTimeline recordFrame before the start

Severity: silent. Status: UNTESTED.
Happens: A third-party project reports that a recordFrame before the timeline start (for example 0 on a timeline that starts at frame 86400) reads back as placed, yet the item renders about zero frames and the render job still ends Complete, with a stub file.
Do: Add GetStartFrame() to every relative frame before it becomes a recordFrame, and ffprobe each render: Complete does not prove content.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp (issue 164)

## timeline-set-speed-replaces-item: SetSpeed

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: SetSpeed replaces the timeline item: the handle held from before the call is stale and answers None, while the new item sits at the same position.
Do: Look the item up again after every speed change (clip_at), then add properties and transitions to the fresh item.
Evidence: phone-footage reel build: the lookup after each speed change; phone-footage reel build: StaleHandle, a fake that models only what was measured

## timeline-set-speed-semantics: SetSpeed

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: SetSpeed keeps the in-point and tries to keep the timeline duration, and it does not round-trip. 0.0 freezes at the playhead and splits the item, and a negative speed reverses.
Do: Set the speed once, then read the item's start, end and duration back and fix the range.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-settings-order: timeline settings order

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Custom timeline settings take effect only in order: useCustomSettings first, then resolution and frame rate, and all of it before the first clip.
Do: Set the keys in that order, assert each return value, and only then append clips.
Evidence: sandbox test of 2026-10-17: timeline and marker; sandbox measurement of 2026-10-18: settings order

## timeline-smart-reframe-analysis-only: SmartReframe

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: SmartReframe runs its analysis but applies nothing: the render equals the control.
Do: Do not use it. Reframe with the item's own pan, tilt and zoom properties and check a rendered frame.
Evidence: sandbox sweep of 2026-10-17: speech and AI

## timeline-smartreframe-preconditions: SmartReframe preconditions and polling

Severity: silent. Status: UNTESTED.
Happens: Since 21.1.1 SmartReframe is asynchronous (Initializing, Analyzing, Complete, Failed). The manual requires a duplicated timeline at the target aspect, scaleToCrop as the input mismatch behavior and a source that does not already match; the output is pan/tilt keyframes. The earlier sandbox run saw no change.
Do: Re-test the inert result of timeline-smart-reframe-analysis-only with status polling, a duplicated 9:16 timeline set to scaleToCrop and a landscape clip; if nothing applies, repeat the step in the GUI first.
Evidence: https://digitalproduction.com/2026/10/06/davinci-resolve-21-1-1/; https://tryuncle.com/learn/davinci-resolve/davinci-resolve-smart-reframe-not-working.md; stubs 21.1.1.10, read 2026-10-19: GetSmartReframeStatus is declared

## timeline-srt-needs-empty-timeline: SRT import

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Subtitle cues keep their own times only when the SRT item is appended while the timeline is still empty; appended after video they queue after the last clip, and recordFrame is ignored for subtitles. Russian text, guillemets and line breaks survive.
Do: Add a subtitle track, append the SRT first, then pin the video with recordFrame.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; Lua run of 2026-10-15 on the free edition: captions from an SRT file

## timeline-still-ignores-in-out: AppendToTimeline of a still

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A still (a PNG) ignores startFrame and endFrame; with no marks it lasts 120 frames at 24 fps. Its length comes from MediaPoolItem.SetMarkInOut(0, n - 1, 'video'), which has to be cleared (ClearMarkInOut('all')) before the next use of the same pool item.
Do: Mark the pool item, append with mediaType 1, clear the marks, then read back the duration of the placed item. Place stills of one track one after another: overlapping stills trim each other.
Evidence: sandbox probe of 2026-11-06 (a sandbox project): rendered frames read back; a 144 frame still placed with marks 0..143 lasted 144 frames

## timeline-sync-needs-constants-and-tracks: AutoSyncAudio

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: AutoSyncAudio ran with a settings dict keyed by the module constants and fixed a recorder 18 frames off (Synced Audio and Audio Offset 18.00 read back, and a render proved it); the stub's string keys (syncMode, channelNumber) were not tried. AutoAlignClips by waveform aligned the audio items of two cameras on separate audio tracks and answered False for video items.
Do: Key the settings dict by the module constants (the form that ran), put each camera's audio on its own track, align the audio items for a waveform, and verify with a render.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; sandbox sweep of 2026-10-17: AutoSyncAudio with constant keys, offset 0.0 s in the render; sandbox sweep of 2026-10-17, two runs: AutoAlignClips on audio and on video items

## timeline-unique-id-new-on-duplicate: TimelineItem.GetUniqueId

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: GetUniqueId gives a UUID that survives moving the item to another track by hand, but DuplicateTimeline gives every item of the copy a new id while it copies volume and fades. Items appended as audio only or video only report no linked items.
Do: Key records by item id only within one timeline; after DuplicateTimeline match items by track and start.
Evidence: sandbox check of 2026-11-04: an audio item dragged by hand from A2 to A4 kept its id; the four audio items of a duplicate timeline carried four new ids with the same volume and fades

## timeline-append-audio-range-unit: AppendToTimeline startFrame and endFrame of an audio-only media pool item

Severity: quirk. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: AppendToTimeline reads startFrame and endFrame of an audio-only item in timeline frames, end exclusive: on a 24 fps timeline a 48 kHz file appended with 24 and 120 became a 96-frame item whose GetSourceStartFrame and GetSourceEndFrame read 24 and 120.
Do: Give audio source ranges in timeline frames, as for video, and read GetDuration back after the append. A file at another sample rate or a timeline rate with a fractional sample count per frame was not tried.
Evidence: sandbox check of 2026-11-04: 48 kHz stereo file on a 24 fps timeline, startFrame 24 and endFrame 120

## timeline-append-video-sound-range: AppendToTimeline mediaType 2 for a video file with startFrame and endFrame

Severity: quirk. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: AppendToTimeline with mediaType 2 reads startFrame and endFrame of a video file's sound in timeline frames, end exclusive: a 24 fps take appended with 24 and 120 became a 96-frame audio item with source start 24, in sync with its picture to 1 sample at 44.1 kHz and exactly at 48 kHz.
Do: Give the sound's range in timeline frames, as for its picture, and read start and length back after the append, as dvr-conform apply does. A file at another rate than the timeline was not tried.
Evidence: sandbox check of 2026-11-05: a take's picture (mediaType 1) and its sound alone (mediaType 2), startFrame 24 and endFrame 120, 44.1 and 48 kHz copies; sound aligned by FFT correlation, picture by PSNR; ledger timeline-append-audio-range-unit is the same question for the sound files of the stems

## timeline-duplicate-carries-grade: DuplicateTimeline

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: DuplicateTimeline carries the LUT, CDL, volumes, fades and markers into the copy.
Do: Build variants of a finished cut (the reel with and without music) as copies, and edit the copy.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-frame-rate-fixed: project frame rate

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The frame rate of a project is fixed after its first timeline, and setting timelineFrameRate is refused after a timeline import.
Do: Decide the rate before the first timeline or import, and set custom timeline settings before the first clip.
Evidence: sandbox sweep of 2026-10-17: projects, database and backup

## timeline-marker-red-yellow-readback: AddMarker with Red and Yellow, and the keys GetMarkers returns

Severity: quirk. Status: UNTESTED.
Happens: dvr-conform apply adds the markers a plan lists (Red for a gap, Yellow for on-screen text, Blue for a shot start) and the audit compares color, name, note and duration of each GetMarkers entry with the plan. The sweep exercised other colours; Red and Yellow, and the key names GetMarkers uses for them, were never read back from the real Resolve.
Do: Apply a plan with one marker of each colour to a disposable project and print GetMarkers; if a key or a colour name differs, fix MarkerColor in dvrkit.conform_values and the audit comparison.
Evidence: dvrkit.conform_audit.TimelineAuditor._markers, warning marker_differs per differing key (tests/test_conform_audit.py, fake Resolve only); ledger timeline-marker-refusals: an invalid colour is refused, so a wrong name shows as marker_refused

## timeline-marker-refusals: AddMarker

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Duplicate markers on one frame, a zero duration and an invalid colour are refused. Markers on clips, timelines and items round-trip custom data.
Do: Check the return value, and pick a free frame and one of the valid colours.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata

## timeline-no-api-silence-removal-tools: Ripple Delete Silence, Remove Silence, IntelliCut

Severity: quirk. Status: UI-ONLY. Builds: 21.1.1.10 confirmed.
Happens: Ripple Delete Silence, Fairlight Remove Silence, IntelliCut, Text Based Editing and IntelliScript have no scripting method: the stubs, README and CHANGELOG of 21.1.1.10 hold no such name. MediaPoolItem.GetTranscription marks silence as '(...)' in the word text.
Do: Cut silence and retakes in the agent: read word times from GetTranscription and append the keep-ranges with AppendToTimeline.
Evidence: stubs, README and CHANGELOG 21.1.1.10 searched 2026-10-19 for these names: no match; web research 2026-10-18: Resolve AI features for vertical edits; stubs 21.1.1.10: TranscriptionWord.text, '(...)' denotes silence

## timeline-no-template-list: titles, generators and transitions list

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: No API lists titles, generators or transitions.
Do: Read the names from /opt/resolve/Fusion/Templates/Templates.drfx (per folder on this build: 111 titles, 67 transitions, 23 generators and 29 effects; subfolders add 18 subtitles, 5 animated subtitles and 21 stinger transitions).
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; Templates.drfx recounted per folder 2026-10-19

## timeline-picture-clip-default-properties: GetProperties

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A picture clip always reports DynamicZoomEnabled, DynamicZoomEase, RetimeProcess and MotionEstimation (False, 0, 0, 0 until set). An audio clip reports none of them.
Do: Do not read a default value as a setting someone made.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-playhead-read-after-set: SetCurrentTimecode

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: GetCurrentTimecode returned the timecode just given to SetCurrentTimecode on the first read in 23 of 23 moves on a 772-frame timeline, Speed Warp frames included (about 4 ms for the set, 3.5 ms for the read, no wait needed).
Do: Read the playhead back after every move before an action that depends on it.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-retimed-source-end-slack: retimed clip source range

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Resolve reports the source end of a 300 percent clip one frame short.
Do: Allow one frame of slack when auditing the source ranges of retimed clips.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-set-start-timecode-shifts: SetStartTimecode

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: SetStartTimecode shifts the items together with the start.
Do: Set the start timecode before adding items, or read the item positions again afterwards.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing

## timeline-srt-cue-start-rounding-other-rates: SRT cue start read back as a timeline frame at a rate other than 30 fps

Severity: quirk. Status: UNTESTED.
Happens: The sweep appended an SRT on a 30 fps timeline only. dvr-conform apply writes cue times from plan frames at the plan rate and, after the build, compares the start of each subtitle item with the plan within one frame (CAPTION_TOLERANCE); a larger difference is a warning, not a failure. How Resolve rounds an SRT time to a frame at 24, 25 or 60 fps was not measured.
Do: Apply a plan with captions at 24 fps to a disposable project and read the subtitle item starts back; if they move by more than a frame, widen the tolerance or shift the cue times in cues_to_srt.
Evidence: dvrkit.conform_audit.TimelineAuditor._captions, warning caption_start when a start differs by more than 1 frame (tests/test_conform_audit.py, fake Resolve only); ledger timeline-srt-needs-empty-timeline: the sweep ran at 30 fps

## timeline-track-enabled-false-when-not-current: Timeline.GetIsTrackEnabled

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: GetIsTrackEnabled returns False for every track of a timeline that is not the current one, so it cannot tell a switched-off track there.
Do: Make the timeline current with SetCurrentTimeline before reading its track switches.
Evidence: sandbox run of 2026-11-05: a timeline and its retyped copy, every audio track and V1 read with each made current in turn

## timeline-transitions: AddTransition

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: AddTransition accepts names such as 'simple/Cross Dissolve' and 'fusion/Block Glitch', and on audio items the crossfades 'audio/Cross Fade +3 dB' and 'audio/Cross Fade -3 dB'; 'Cross Fade +0 dB' and an unknown name return None. A video transition then shows up as an item on V1 with GetType() 'transition' and empty GetProperties(), centred on the cut.
Do: Do not count transitions as clips (a cut of 11 clips and 2 dissolves lists 13 items), and read GetStart() and GetEnd() as spanning the cut.
Evidence: sandbox sweep of 2026-10-17: timeline structure and editing; sandbox sweep of 2026-10-17: two audio crossfades accepted on audio items, +0 dB refused

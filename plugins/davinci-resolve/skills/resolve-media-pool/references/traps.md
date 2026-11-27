# Traps: media-pool

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- media-pool-aac-input-silent: AAC audio import
- media-pool-addsubfolder-duplicate-name: AddSubFolder
- media-pool-clip-name-returns-false: SetClipProperty
- media-pool-clone-status-complete-after-refusal: GetCloneStatus
- media-pool-frames-property-of-plain-video: GetClipProperty Frames and FPS of an imported video file
- media-pool-growing-file: growing file
- media-pool-import-dict-form-none: ImportMedia
- media-pool-import-empty-list: ImportMedia
- media-pool-replaceclip-regenerated-shot: ReplaceClip
- media-pool-unsupported-audio-files: ogg opus ac3 import
- media-pool-clone-mounted-volumes: StartCloneMedia
- media-pool-metadata-keys: SetMetadata
- media-pool-png-type-still: MediaPool.ImportMedia of a PNG
- media-pool-remove-motion-blur-output: RemoveMotionBlur
- media-pool-start-tc-breaks-flags: SetClipProperty
- media-pool-subrange-endframe-inclusive: AddItemListToMediaPool
- media-pool-vfr-phone-clip-rate: variable frame rate clip

<!-- toc:end -->

## media-pool-aac-input-silent: AAC audio import

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: AAC audio in any container imports but renders as silence; only the Resolve log says 'Failed to decode the audio samples'. PCM, FLAC and MP3 decode.
Do: Convert AAC to PCM with ffmpeg (-c:a pcm_s24le; pcm_s16le also read as sound) before import, and measure the audio of a render.
Evidence: sandbox sweep of 2026-10-17: media decoding on Linux Studio; sandbox run of 2026-11-05: a timeline built on AAC mp4 takes rendered digital silence, and dvr-render failed the master with silent_window

## media-pool-addsubfolder-duplicate-name: AddSubFolder

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: AddSubFolder with the name of an existing bin left two bins with that name and reported no error, so a lookup by name may reach the wrong one.
Do: Use a new bin name per run, check that no bin carries the name before the call, and count the bins that carry it afterwards: exactly one.
Evidence: sandbox sweep of 2026-10-17: AddSubFolder with an existing name, 2 bins counted

## media-pool-clip-name-returns-false: SetClipProperty

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: SetClipProperty('Clip Name', x) returns False although the name changed.
Do: Read GetClipProperty('Clip Name') back instead of trusting the return value.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata

## media-pool-clone-status-complete-after-refusal: GetCloneStatus

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: After StartCloneMedia returned False for a target outside the mounted volumes, GetCloneStatus read Complete at 100 percent although no file was written.
Do: Never read the status or the percentage as success; compare the files and the hashes of source and target.
Evidence: sandbox sweep of 2026-10-17: clone status Complete 100.0, cloned files empty

## media-pool-frames-property-of-plain-video: GetClipProperty Frames and FPS of an imported video file

Severity: silent. Status: UNTESTED.
Happens: dvr-conform apply refuses a file whose Frames property is smaller than the last source frame the plan reads, and warns when FPS differs from the plan by more than 0.01. The sweep read these two properties for a PNG sequence and a phone clip only; their text form (decimal string or number) for an H.264 or ProRes file made by ffmpeg was not read.
Do: Import one ffmpeg-made H.264 and one ProRes clip into a disposable project and print Frames and FPS; the importer already accepts the strings 24, 24.0 and the numbers 24 and 24.0.
Evidence: dvrkit.conform_build.ClipImporter._check_frames and _check_rate (tests/test_conform_build.py, fake Resolve and stub clips only); ledger media-pool-vfr-phone-clip-rate: Resolve's own frame count and rate are the ones placement must use

## media-pool-growing-file: growing file

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A fragmented mp4 that is still being written imports as []. A growing MXF imports and MonitorGrowingFile returns True, yet its frame count never changes.
Do: Import only finished files and do not rely on MonitorGrowingFile.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata

## media-pool-import-dict-form-none: ImportMedia

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: ImportMedia([{'FilePath': p}]), the form the vendor README recommends, returns None for a plain file.
Do: Pass a list of plain path strings, or use AddItemListToMediaPool.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata; sandbox sweep of 2026-10-17, two runs

## media-pool-import-empty-list: ImportMedia

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A relative path, a missing file or a non-media file returns [] with no message. A folder imports flat, and a PNG folder or a %03d dict becomes one sequence clip at the project rate.
Do: Use absolute paths, compare the length of the result with what was asked, and read GetClipProperty('Type') of each item.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata

## media-pool-replaceclip-regenerated-shot: ReplaceClip

Severity: silent. Status: UNTESTED.
Happens: The stubs say ReplaceClip replaces the underlying asset and metadata of a pool item with a new absolute path. Whether timeline items keep grade, retime and Super Scale when the new file has a different frame count is untested, and reconforming does not bring back remote grades or manually edited metadata.
Do: Test ReplaceClip in the sandbox project, read back duration and FPS after each swap, rebuild from the manifest when the duration changes, and do not call a regeneration flow idempotent until it has run.
Evidence: stubs 21.1.1.10, read 2026-10-19: ReplaceClip docstring; web research 2026-10-18: AI-generated media into Resolve

## media-pool-unsupported-audio-files: ogg opus ac3 import

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: .ogg, .opus and .ac3 files do not import. WebM with Opus imports video only, and AC3 in mkv plays about 25 dB too loud.
Do: Convert audio to wav or flac with ffmpeg first, and check GetClipProperty('Type') after import.
Evidence: sandbox sweep of 2026-10-17: media decoding on Linux Studio

## media-pool-clone-mounted-volumes: StartCloneMedia

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The clone tool works inside mounted volumes only; it wrote a bit-identical copy plus an MHL.
Do: Clone only between folders under a path from GetMediaStorage().GetMountedVolumeList().
Evidence: sandbox sweep of 2026-10-17: media pool and metadata

## media-pool-metadata-keys: SetMetadata

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Standard metadata keys take unicode, newlines and values of 5000 characters, and an unknown key is refused. ExportMetadata writes a UTF-16 CSV with 22 columns.
Do: Use SetThirdPartyMetadata for agent bookkeeping, since it adds without replacing, and read the CSV as UTF-16.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata

## media-pool-png-type-still: MediaPool.ImportMedia of a PNG

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A PNG with alpha imports as a clip whose Type property reads 'Still', not 'Video'.
Do: Accept 'Still' when a picture file is imported; keep 'Video' and 'Video + Audio' for footage.
Evidence: sandbox probe of 2026-11-06 (a sandbox project): rendered frames read back; GetClipProperty('Type') of the imported logo read 'Still'

## media-pool-remove-motion-blur-output: RemoveMotionBlur

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: RemoveMotionBlur takes 20 to 29 s for a 1 s clip and returns a new pool item. The output lands in <media location>/<Project>/Renders/, which the API cannot change.
Do: Budget the time per second of footage and expect the extra files next to the media.
Evidence: sandbox sweep of 2026-10-17: speech and AI

## media-pool-start-tc-breaks-flags: SetClipProperty

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: After SetClipProperty('Start TC', ...), AddFlag on that clip's timeline item returns False for good.
Do: Flag the media pool item instead of the timeline item.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata

## media-pool-subrange-endframe-inclusive: AddItemListToMediaPool

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A sub-range import with startFrame 10 and endFrame 40 made one clip with Frames 31, Start 10 and End 40, so endFrame is inclusive here, while AppendToTimeline treats endFrame as exclusive.
Do: Pass the last wanted frame, not the exclusive end, when a range moves from AppendToTimeline to this call, and read Start, End and Frames back.
Evidence: sandbox sweep of 2026-10-17: sub-range clip Frames 31, Start 10, End 40; sandbox sweep of 2026-10-17: endFrame exclusive

## media-pool-vfr-phone-clip-rate: variable frame rate clip

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A 30/1 variable-frame-rate HEVC 10-bit HLG phone clip imports as Video + Audio, but Resolve reads it as 29.97 fps and 2184 frames. A 30 fps timeline takes it without a dialog.
Do: Take frame rate and frame count for placement from Resolve's clip properties, and use ffprobe only for the source file.
Evidence: sandbox sweep of 2026-10-17: media pool and metadata; sandbox test of 2026-10-17: timeline and marker

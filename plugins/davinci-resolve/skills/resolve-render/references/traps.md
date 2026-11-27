# Traps: render

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- render-quick-export-crash: RenderWithQuickExport
- render-close-project-mid-render-wedges-queue: CloseProject during rendering
- render-target-outside-media-storage: SetRenderSettings TargetDir
- render-aac-not-selectable: SetRenderSettings AudioCodec
- render-audio-codec-true-but-pcm: SetRenderSettings AudioCodec
- render-audio-only-start-refused: StartRendering
- render-autosave-postpones-scripted-actions: AddRenderJob refused during auto-save
- render-colour-tags-other-output-spaces: colour tags of a ProRes master by colorSpaceOutput
- render-fractional-rate-master-unmeasured: ProRes master of a 23.976, 29.97 or 59.94 fps timeline
- render-job-list-order-unmeasured: GetRenderJobList order
- render-job-record-check: GetRenderJobList
- render-jobstatus-follows-ui-language: GetRenderJobStatus
- render-load-preset-audio-only-inert: LoadRenderPreset
- render-master-recipe-leaves-subtitle-keys: SetRenderSettings
- render-no-video-item-no-job: AddRenderJob
- render-quick-export-flag-inert: SetQuickExportEnabledForRenderPreset
- render-settings-inherit-loaded-preset: SetRenderSettings after LoadRenderPreset
- render-settings-persist-in-project: SetRenderSettings
- render-settings-true-false-only: SetRenderSettings
- render-size-estimate-from-one-measurement: size of a ProRes 422 HQ master
- render-timeline-settings-keys-read-live: Timeline.GetSettings() keys of a render plan
- render-timeline-without-sound-master: master of a timeline with no audio clip
- render-unknown-key-in-dict-dropped: SetRenderSettings
- render-wait-ended-render-keeps-running: dvr-render run stopped by the time limit or Ctrl-C
- render-apv-webp-unreadable-by-ffprobe: SetCurrentRenderFormatAndCodec
- render-audio-only-container: SetRenderSettings ExportVideo
- render-av1-listed-not-selectable: AV1 codec
- render-avi-codec-list: AVI format
- render-codecs-keyed-by-label-not-id: GetRenderCodecs
- render-export-preset-makes-folder: ExportRenderPreset
- render-frame-range-needs-marks: SetRenderSettings
- render-growing-master-not-probeable: ffprobe on a master that is still being rendered
- render-individual-clips-file-per-item: SetCurrentRenderMode
- render-preset-blank-codec: LoadRenderPreset
- render-saved-preset-blocks-format: SetCurrentRenderFormatAndCodec
- render-stop-leaves-partial-file: StopRendering

<!-- toc:end -->

## render-quick-export-crash: RenderWithQuickExport

Severity: crash. Status: WORKAROUND. Builds: 21.1.1.10 confirmed. Guard: G2.
Happens: RenderWithQuickExport killed Resolve (SIGABRT, SmRecordManager.cpp:746 GetRecord) in a run of bad SetRenderSettings calls, a finished render job and three LoadRenderPreset calls, and replaying it crashed Resolve again within a second. A quick export alone ran clean, so the trigger is not isolated.
Do: Never call it. Render through the queue (AddRenderJob, StartRendering). Its file would be <CustomName>.mov with H.264 and PCM, whatever the preset name says.
Evidence: sandbox sweep of 2026-10-17: crash; sandbox test of 2026-10-17: quick export

## render-close-project-mid-render-wedges-queue: CloseProject during rendering

Severity: hang. Status: UNTESTED. Guard: G2.
Happens: A third-party project reports that closing a project in the middle of a render wedges rendering: IsRenderingInProgress stays True, new jobs sit at 0% and quitting Resolve is refused.
Do: Never close the open project while a job renders; the guard denies CloseProject (G2). Wait until GetRenderJobStatus shows Complete or Failed first.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp

## render-target-outside-media-storage: SetRenderSettings TargetDir

Severity: hang. Status: WORKAROUND. Builds: 21.1.1.10 confirmed. Guard: G6.
Happens: A render folder outside every mounted Media Storage volume opens a modal 'Render Path Inaccessible' dialog that freezes the API.
Do: Render only under a path from GetMediaStorage().GetMountedVolumeList(), to a file name that does not exist yet.
Evidence: sandbox sweep of 2026-10-17: modal dialogs; sandbox test of 2026-10-17: render

## render-aac-not-selectable: SetRenderSettings AudioCodec

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: SetRenderSettings with AudioCodec 'aac' returns False for mp4 and mov, with H.264 or H.265, at 16 or 24 bit, in every capitalisation, although GetAudioRenderCodecs lists AAC.
Do: Render with flac and remux: ffmpeg -i rendered.mp4 -c:v copy -c:a aac -b:a 192k deliver.mp4 (the video packets are copied untouched).
Evidence: sandbox test of 2026-10-17: audio codec trap; sandbox sweep of 2026-10-17: render and deliver

## render-audio-codec-true-but-pcm: SetRenderSettings AudioCodec

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: AudioCodec mp3 returns True and the job record says mp3, but the file held pcm_s24be; lpcm also returns True and is not rendered. For video containers only flac took effect.
Do: Use flac and remux to AAC, and ffprobe the output file.
Evidence: sandbox test of 2026-10-17: audio codec trap; sandbox check of 2026-11-04: mov with ProRes422, AudioCodec lpcm, AudioBitDepth 24 and AudioSampleRate 48000 rendered pcm_s24le, 2 channels, 48 kHz

## render-audio-only-start-refused: StartRendering

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Starting an audio-only render is unreliable. The rule 'the first start after SetCurrentTimeline returns False and leaves the job Ready; call AddRenderJob again' held for 22 starts, then 20 starts in a row were refused with records identical to those that worked. No cause was found, and ProRes video renders never showed it. Every refusal leaves a Ready job that a script cannot remove.
Do: Do not loop or build a check on it. Read GetRenderJobStatus, and measure sound by rendering the master (ProRes with PCM) and measuring that file.
Evidence: sandbox sweep of 2026-10-17: render and deliver; sandbox test of 2026-10-17: audio-only render

## render-autosave-postpones-scripted-actions: AddRenderJob refused during auto-save

Severity: silent. Status: UNTESTED.
Happens: Unconfirmed cause of refused render starts: auto-save and timeline backups hold a database transaction. The Resolve log on the install machine holds 452 lines 'Database transaction is ongoing, user initiated action X is postponed' (446 for SmActIOCPSigInvoker, 6 for Sync Asset Map); a link to refused starts is unproven.
Do: Do not retry a refused start in a loop; read GetRenderJobStatus and the log for 'is postponed' lines. Whether turning off Live Save and Timeline backups prevents refusals is untested.
Evidence: https://forum.blackmagicdesign.com/viewtopic.php?t=183315; Resolve log on the install machine, counted 2026-10-19

## render-colour-tags-other-output-spaces: colour tags of a ProRes master by colorSpaceOutput

Severity: silent. Status: UNTESTED.
Happens: Two output colour spaces have tags the master check judges: Rec.709 Gamma 2.2 (bt709, bt470m, bt709) and Rec.709 (Scene) (bt709 all three, read from one master only). For every other output colour space dvr-render shows the probed tags and judges none of them (colour_not_judged). ffprobe prints transfer bt470m for a file tagged gamma22, so the names in a report differ from the ones asked for.
Do: Render one short master per further output colour space in use, probe it and add its tags to OUTPUT_SPACE_TAGS. Until then read the colour line of the report by eye, and expect bt470m where the setting says Gamma 2.2. Treat the Rec.709 (Scene) row as one sample until a second project confirms it.
Evidence: ffprobe 6.1.1 run 2026-10-21, no Resolve involved: a 64x36 ProRes file written by ffmpeg with -color_trc gamma22 reads back as color_space=bt709 color_transfer=bt470m color_primaries=bt709; The render report of one film master with colorSpaceOutput Rec.709 (Scene) in a DaVinci YRGB project, read 2026-11-02: color_space, color_transfer and color_primaries all bt709; The tags of masters rendered with any other colorSpaceOutput were not measured

## render-fractional-rate-master-unmeasured: ProRes master of a 23.976, 29.97 or 59.94 fps timeline

Severity: silent. Status: UNTESTED.
Happens: No master at a fractional rate has been rendered through dvr-render. A frame of 29.97 fps holds 1601.6 sound samples, so the sound of a master may end on either neighbouring sample; the check accepts both. Whether Resolve takes the job with a float rate is not measured.
Do: Render a few seconds of a 29.97 fps timeline once and record the probed frame rate, frame count and audio_samples here. The plan warns (fractional_rate) until then; if Resolve refuses the job, the job record check names the miss.
Evidence: Arithmetic, no Resolve involved: 2 frames at 29.97 fps (30000/1001) last 2002/30000 s, which is 3203.2 samples at 48 kHz, so 3203 and 3204 both pass the check; dvr-render plan tests 2026-10-21 (stubbed reader, no Resolve): the warning fractional_rate for 23.976, 29.97 and 59.94 fps, none for 24, 25, 30, 50 and 60 fps; A real render at a fractional rate and its ffprobe facts were not made

## render-job-list-order-unmeasured: GetRenderJobList order

Severity: silent. Status: UNTESTED.
Happens: dvr-render status shows the newest 20 jobs and dvr-render run takes its own record as the last new entry that names its file and folder. Both assume Resolve lists the jobs oldest first. That order, and the job status words in a non-English UI, were not checked on a live Resolve.
Do: Queue three jobs in a scratch project and read the list. If it is newest first, take the first entries instead of the last. Never decide that a render has ended from a status word alone.
Evidence: The fake job list keeps the order of queuing; the order of the real list is not measured; render-jobstatus-follows-ui-language is the ledger entry for the status words

## render-job-record-check: GetRenderJobList

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: AddRenderJob returns the id and GetRenderJobList already holds the job's record: TimelineName, TargetDir, OutputFilename, VideoCodec, size, rate, audio settings, MarkIn and MarkOut. It spells some values differently (FrameRate is the string '30', VideoFormat is QuickTime for mov, VideoCodec is 'Apple ProRes 422 HQ' for ProRes422HQ), and MarkOut is the last frame, one under the exclusive end.
Do: Compare the record with the request before StartRendering. A job still Ready after StartRendering did not start, whatever the call answered.
Evidence: sandbox sweep of 2026-10-17: render and deliver

## render-jobstatus-follows-ui-language: GetRenderJobStatus

Severity: silent. Status: UNTESTED.
Happens: A third-party issue reports that the JobStatus text follows the Resolve UI language (Concluso on an Italian UI), so a poll that waits for Complete, Failed or Cancelled never ends on a non-English UI.
Do: Poll a language-free signal such as IsRenderingInProgress, log the raw status string, and verify the output file with ffprobe instead of branching on status text.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp (issue 191); stubs 21.1.1.10, read 2026-10-19: IsRenderingInProgress is declared

## render-load-preset-audio-only-inert: LoadRenderPreset

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: LoadRenderPreset('Audio Only') returns True but leaves format and codec at mp4 and H264_NVIDIA, read after each of three loads and after a pause. SetCurrentRenderFormatAndCodec with wav, flac or mp3 returns False for every codec string tried, so no audio-only format can be selected.
Do: Use ExportVideo False with AudioFormat and AudioCodec on a video format (render-audio-only-container), or cut the sound out of the master with ffmpeg; read the format back after every LoadRenderPreset.
Evidence: sandbox sweep of 2026-10-17: three LoadRenderPreset('Audio Only') calls returned True and GetCurrentRenderFormatAndCodec read mp4 and H264_NVIDIA after each; set calls for wav (5 codec strings), flac and mp3 returned False

## render-master-recipe-leaves-subtitle-keys: SetRenderSettings

Severity: silent. Status: UNTESTED.
Happens: The ProRes master recipe (prores_master in dvrkit.renders) pins 13 render keys and none of ExportSubtitle, SubtitleFormat or DataBurnIn. Render settings persist in the project, so a project whose last render burned subtitles in may burn them into the next master, and the master check, which reads codec, size, rate, tags and sound, would not see it. Never tested.
Do: After any subtitle or data burn-in render set ExportSubtitle to False in the same session, and decode one frame of every master from a project that ever rendered subtitles.
Evidence: src/dvrkit/renders.py prores_master, read 2026-10-21: the settings dict holds 13 keys, none of the three; render-settings-persist-in-project: persistence is measured for format, codec and sound only

## render-no-video-item-no-job: AddRenderJob

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A timeline without any video item cannot be queued for a video render: AddRenderJob returns an empty string. Audio-only jobs on it were accepted when this was measured.
Do: Check that the returned id is not empty, and use an audio-only render for audio timelines.
Evidence: sandbox sweep of 2026-10-17: render and deliver

## render-quick-export-flag-inert: SetQuickExportEnabledForRenderPreset

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: It does nothing observable: True on an own preset, False on the built-in 'YouTube - 720p' and 'Presentations', in both directions, and the quick-export list never changes.
Do: Do not use it.
Evidence: sandbox sweep of 2026-10-17: application presets

## render-settings-inherit-loaded-preset: SetRenderSettings after LoadRenderPreset

Severity: silent. Status: UNTESTED.
Happens: A third-party project reports that render settings inherit what the loaded preset left behind (an mp4 job held only audio after the 'Audio Only' preset). An empty or None CustomName makes the whole SetRenderSettings return False, and neither CustomName nor TargetDir can be cleared.
Do: Load a known preset first, set every render key explicitly for each job, always pass a non-empty CustomName and TargetDir, and ffprobe the output.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp

## render-settings-persist-in-project: SetRenderSettings

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Render settings persist in the project, and a render inherits the previous audio codec (flac in mp4 here, which many players reject).
Do: Set every video and audio setting explicitly for each render and restore the previous values afterwards.
Evidence: sandbox test of 2026-10-17: audio codec trap

## render-settings-true-false-only: SetRenderSettings

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: It answers only True or False and never says which key it refused. ExportAlpha False is refused for codecs without alpha, and FormatWidth 99999 is accepted without effect.
Do: Apply keys one at a time to find the culprit, and compare the queued job's record with the request.
Evidence: sandbox sweep of 2026-10-17: render and deliver; sandbox test of 2026-10-17: audio codec trap

## render-size-estimate-from-one-measurement: size of a ProRes 422 HQ master

Severity: silent. Status: UNTESTED.
Happens: The only measured master is 26 s of 1080x1920 at 30 fps, 709 MB. dvr-render plan scales it by pixels and frames, adds the PCM sound and 25 percent. Other sizes, rates and busy shots are not measured, and ProRes frames can grow faster than the pixel count.
Do: After the first real render at another size or rate, put the file size beside the plan's estimate and keep both here. Widen the 25 percent margin if a file is larger than its estimate; meanwhile keep more than --min-free-gib free.
Evidence: install measurement: a 26 s ProRes 422 HQ master is 709 MB, 2026-10-18; the single point the estimate is scaled from; dvr-render arithmetic, no Resolve involved: that timeline is estimated at 886250000 bytes with margin; 1920x1080 at 24 fps for 120 s at 3280947693; 3840x2160 at 24 fps for 120 s at 12994190770; No master of any other size or rate was rendered or measured, so how far the scaling is off is unknown

## render-timeline-settings-keys-read-live: Timeline.GetSettings() keys of a render plan

Severity: silent. Status: UNTESTED.
Happens: dvr-render plan reads timelineResolutionWidth, timelineResolutionHeight, timelineFrameRate and colorSpaceOutput from Timeline.GetSettings(). The scripting README says the call returns the project settings when useCustomSettings is 0. The keys and their text values were not read on a live Resolve.
Do: Run dvr-render plan on a real timeline once and compare its size, rate and colour space with the project settings page. A plan that fails with states no usable names the key Resolve left out.
Evidence: Resolve Developer/Scripting/README.md, lines 230-233: Timeline.GetSettings() returns the project settings when the timeline setting useCustomSettings is 0; Only fakes were used: Resolve was not contacted for this tool, so the live key names and values are unverified

## render-timeline-without-sound-master: master of a timeline with no audio clip

Severity: silent. Status: UNTESTED.
Happens: It is not known whether Resolve writes a PCM stream for a timeline that holds no audio. dvr-render run fails such a file with master_no_sound, because the check asks for 24-bit PCM at 48 kHz; the file is kept. For a picture-only timeline that failure could be a false alarm.
Do: Render a timeline with video only once and probe it. If the file has no audio stream, add an explicit picture-only option to the tool instead of adding a silent track.
Evidence: Deliverer.probe on a 64x36 ProRes file without sound made by ffmpeg 6.1.1, 2026-10-21, no Resolve: DeliveryError silent.mov has no audio stream, which dvr-render turns into the finding master_no_sound; A render of a timeline without audio through Resolve was not made

## render-unknown-key-in-dict-dropped: SetRenderSettings

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A key Resolve does not know, inside a dict with valid keys, is dropped without notice: the call returns True and the valid keys are applied (the queued job read the new TargetDir and file name). The same key alone returns False, so a misspelled key hides behind its neighbours.
Do: Take key names from the stub's RenderSettings list, apply keys one at a time when a call is in doubt, and compare the queued job record: a True does not prove that every key was known.
Evidence: sandbox sweep of 2026-10-17: TargetDir, CustomName and NoSuchKey in one dict returned True and the job record held the new OutputFilename and TargetDir; NoSuchKey alone returned False

## render-wait-ended-render-keeps-running: dvr-render run stopped by the time limit or Ctrl-C

Severity: silent. Status: UNTESTED.
Happens: dvr-render never stops a job, because StopRendering leaves a partial file. When the wrapper limit (exit 124) or Ctrl-C (exit 130) ends the wait, Resolve goes on rendering, the file keeps growing and no report is written. A second run would meet the busy render and fail its plan.
Do: Run dvr-render status --file <master> to see the queue, the size and the age. When Resolve no longer renders, probe the file with dvr-verify; do not start a new render while IsRenderingInProgress is true.
Evidence: Tests on the fake project 2026-10-21: an interrupt during the wait gives exit 130, a hint that names status --file and no report file; A real render left running past the time limit was not made

## render-apv-webp-unreadable-by-ffprobe: SetCurrentRenderFormatAndCodec

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A 2 s mp4 with APVYUV422_10 (label 'YUV 422 10-bit', 34.6 MB) shows a video stream that ffprobe cannot name, and a webp render probes as 0x0 with no length, so neither is proven by ffprobe. The label of DNxHRHQ says 12-bit while ffprobe reads yuv422p.
Do: Prefer ProRes, DNxHR, H.264 or H.265, whose streams ffprobe reads; for APV or WebP decode a frame with another tool before calling the file good, and take the file, not the label, as the answer.
Evidence: sandbox sweep of 2026-10-17: apv422 'V unknown to ffprobe None' 34.6MB; webp 'V webp None 0x0' 0.00s 1.9MB; dnxhr_hq 'Avid DNxHR HQ 12-bit: V dnxhd yuv422p'

## render-audio-only-container: SetRenderSettings ExportVideo

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: With ExportVideo False the container follows AudioFormat: wav with lpcm gives a 24-bit .wav, flac a .flac, mp3 a .mp3. Without AudioFormat the file is a video container with no video stream.
Do: Set AudioFormat and AudioCodec together, and put ExportVideo back to True afterwards.
Evidence: sandbox sweep of 2026-10-17: render and deliver

## render-av1-listed-not-selectable: AV1 codec

Severity: quirk. Status: UNTESTED.
Happens: GetRenderCodecs lists AV1, but selecting it returned False in the capability sweep. An earlier note listed AV1 encoders for mp4 and mov. The two are unsettled.
Do: Check the return value and ffprobe the output; fall back to H.265.
Evidence: sandbox sweep of 2026-10-17: render and deliver; sandbox measurement of 2026-10-18: encoders listed

## render-avi-codec-list: AVI format

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: GetRenderFormats lists AVI, but GetRenderCodecs('avi') offers only GoPro CineForm, Grass Valley HQ and HQX at fixed landscape sizes (720x480 to 1920x1080), and uncompressed RGB and YUV 4:2:2. There is no H.264, MPEG-4 or MJPEG, and uncompressed 4:2:2 at 1080x1920 is about 4.1 MB a frame.
Do: For a compact AVI render a ProRes master and encode it with ffmpeg (-f avi).
Evidence: sandbox sweep of 2026-10-17: render and deliver

## render-codecs-keyed-by-label-not-id: GetRenderCodecs

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: GetRenderCodecs returns {description: codec name}, for example 'H.264 NVIDIA' to 'H264_NVIDIA'; SetCurrentRenderFormatAndCodec needs the name, not the description. Third parties see AV1 encode listed for mov, mp4 and mkv on Nvidia; here AV1 returned False (render-av1-listed-not-selectable), and which string the sweep passed is not recorded.
Do: Pass the value from GetRenderCodecs, never its key, and retest a rejected codec by name in all three containers on a clean preset state before calling it unavailable.
Evidence: sandbox test of 2026-10-17: render recipe looks the codec up by description and passes the name; stubs 21.1.1.10, read 2026-10-19: GetRenderCodecs returns codec description -> codec name; https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_21_Supported_Codec_List.pdf

## render-export-preset-makes-folder: ExportRenderPreset

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: ExportRenderPreset(name, path) makes path a folder holding <name>.xml.
Do: Pass a path that does not exist yet, and read the .xml inside it.
Evidence: sandbox sweep of 2026-10-17: application presets

## render-frame-range-needs-marks: SetRenderSettings

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A range renders only with SelectAllFrames False and MarkIn and MarkOut as absolute frames (the timeline start plus the offset); the stub says the marks are ignored while SelectAllFrames is True. Image sequences carry the absolute frame number as suffix: marks at start plus 10 gave _00108010 on a timeline starting at 108000.
Do: Add GetStartFrame() to every offset, remember that MarkOut is the last frame, set SelectAllFrames back to True afterwards, and count the files written.
Evidence: sandbox sweep of 2026-10-17: jpg, png, tif, exr and dpx sequences with MarkIn and MarkOut at start+10 to +12 wrote three files each, suffixed _00108010 to _00108012; stubs 21.1.1.10, read 2026-10-21: SelectAllFrames 'Select all frames (MarkIn/MarkOut ignored when True)'

## render-growing-master-not-probeable: ffprobe on a master that is still being rendered

Severity: quirk. Status: UNTESTED.
Happens: A QuickTime file cut off before its index fails in ffprobe with moov atom not found and prints an empty JSON object. Whether the file Resolve is writing is probeable before the render ends is not measured, so status --file may show only the size and age while a render runs.
Do: Follow a running render by the size growth and IsRenderingInProgress, and probe the file only once the render has ended. Read the file_unreadable warning of status --file as not yet, not as damage.
Evidence: ffprobe 6.1.1 run 2026-10-21, no Resolve involved: the first 60 percent of a 64x36 ProRes .mov made by ffmpeg gives moov atom not found, Invalid data found when processing input, exit status 1, and an empty { } on stdout; The file Resolve writes while rendering was not probed

## render-individual-clips-file-per-item: SetCurrentRenderMode

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Mode 0 (individual clips) writes one file per timeline item, each name suffixed with a frame count; mode 1 writes one file. Three consecutive 30-frame segments gave _00000000.mp4, _00000030.mp4 and _00000060.mp4 in mode 0 and a single file in mode 1. The mode reads back with GetCurrentRenderMode.
Do: Set the mode on purpose before every render (mode 1 for a single file), read it back, and list the render folder afterwards; assume the mode persists in the project like the other settings.
Evidence: sandbox sweep of 2026-10-17: mp4 H264_NVIDIA without sound on a 3-item timeline, files listed per mode, mode set back to 1

## render-preset-blank-codec: LoadRenderPreset

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: LoadRenderPreset takes 50 to 130 ms. Presets whose codec lies outside the API's table read back with a blank codec.
Do: Read the codec from the output file, not from the preset.
Evidence: sandbox sweep of 2026-10-17: application presets

## render-saved-preset-blocks-format: SetCurrentRenderFormatAndCodec

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Right after SaveAsNewRenderPreset the call was refused twice in the long first session until another preset was loaded, but it was accepted at once, twice, in a freshly started Resolve. The cause is not isolated.
Do: Check the return value; if False, LoadRenderPreset of another preset and retry.
Evidence: sandbox sweep of 2026-10-17: application presets

## render-stop-leaves-partial-file: StopRendering

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: StopRendering ends a job as Cancelled and leaves a partial file.
Do: Render to a new name next time, and leave removing the partial file to the user.
Evidence: sandbox sweep of 2026-10-17: render and deliver

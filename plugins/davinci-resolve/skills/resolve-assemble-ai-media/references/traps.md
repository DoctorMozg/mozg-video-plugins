# Traps: assemble-ai-media

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- assemble-ai-media-aac-decodes-past-picture: AAC converted to PCM beside its picture
- assemble-ai-media-apply-exit-one-three-ways: dvr-conform apply exit status 1
- assemble-ai-media-avg-fps-drift: avg_frame_rate versus r_frame_rate
- assemble-ai-media-bind-exit-zero-with-holes: dvr-manifest bind exit status
- assemble-ai-media-chain-tools-not-gated-by-hook: dvr-conform apply under the guard hook
- assemble-ai-media-clip-length-vs-plan: generator clip duration and frame count
- assemble-ai-media-closing-gap-shortens-cut: gap at the end of the cut in dvr-conform apply
- assemble-ai-media-fit-scaling-unrendered: timelineInputResMismatchBehavior on a conform timeline
- assemble-ai-media-flattened-export-not-input: flattened pipeline export
- assemble-ai-media-fps-filter-changes-frame-count: frame count after ffmpeg fps= on a variable-rate clip
- assemble-ai-media-header-frame-count-is-a-claim: nb_frames and duration of a truncated MP4
- assemble-ai-media-hevc-copy-into-mov-keeps-hev1: codec tag of an HEVC picture stream-copied into MOV
- assemble-ai-media-length-misses-held-frame: ffprobe duration of an mp4 whose last frame is held
- assemble-ai-media-lipsync-speech-baked-in: lip-sync clips and narration overlay
- assemble-ai-media-missing-shots-normal: refused or missing generator shots
- assemble-ai-media-mixed-fps-source-ranges: AppendToTimeline ranges with mixed-fps sources
- assemble-ai-media-mixed-frame-rate-none: mixed frame rate handling
- assemble-ai-media-mkv-duration-only-in-tags: ffprobe stream duration of a Matroska file
- assemble-ai-media-mov-drops-container-tags: container tags of a file written to MOV by ffmpeg
- assemble-ai-media-prepare-skips-manifest-hash: dvr-prepare apply on a take changed after the bind
- assemble-ai-media-prores-drops-range-tag: colour range of a file encoded to ProRes by ffmpeg
- assemble-ai-media-scale-bends-pixel-aspect: ffmpeg scale and pad to a fixed size
- assemble-ai-media-still-shot-becomes-gap: still shot in dvr-conform plan
- assemble-ai-media-truncated-wav-probes-short: ffprobe duration of a WAV cut off in the middle
- assemble-ai-media-24fps-master-no-delivery: dvr-deliver of a master at 24 fps
- assemble-ai-media-avg-fps-last-packet: avg_frame_rate below r_frame_rate
- assemble-ai-media-clip-property-variance: generator clip size, colour tags, audio
- assemble-ai-media-conform-does-not-retime: dvr-conform plan with clips off the timeline rate
- assemble-ai-media-cover-art-is-a-video-stream: attached_pic cover art in an audio file
- assemble-ai-media-path-resolve-symlink-loop: pathlib.Path.resolve on a symlink loop (Python 3.11)
- assemble-ai-media-pcm-in-mp4-is-ipcm: pcm_s24le written into an mp4 and read back by ffprobe
- assemble-ai-media-prepare-plan-pin-optional: dvr-prepare apply without --plan
- assemble-ai-media-prores-bits-per-pixel: size of a prores_ks profile 2 file by frame size
- assemble-ai-media-report-pinned-to-manifest: dvr-prepare report after a manifest edit
- assemble-ai-media-sound-claim-on-silent-file: audio_content on a shot whose file has no sound
- assemble-ai-media-still-image-reports-25-fps: ffprobe on a PNG or JPEG still
- assemble-ai-media-truncated-mp4-moov-missing: ffprobe of an mp4 or mov cut off before its moov atom
- assemble-ai-media-vp9-av1-not-copyable-into-mov: ffmpeg -c copy of a VP9 or AV1 picture into MOV

<!-- toc:end -->

## assemble-ai-media-aac-decodes-past-picture: AAC converted to PCM beside its picture

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A 2.000 s AAC stream (88 packets) beside a 48-frame picture at 24 fps decodes to 96967 samples at 48 kHz, 2.0201 s, about 20 ms past the picture, and a plain pcm_s24le conversion keeps it. aresample, apad=whole_len=N and atrim=end_sample=N give exactly N samples from a longer, equal or shorter source.
Do: Fit converted sound to the written picture: -af aresample=<rate>,apad=whole_len=N,atrim=end_sample=N, N = round(seconds x rate) for a copy, round(frames / R x rate) for fps=R, frames = floor(seconds x R + 1/2). Count nb_frames of a PCM track or decode it; the stated duration can be short.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: testsrc2 128x72 24 fps 2 s with sine 44100 Hz mono as aac: ffprobe aac duration=2.000000 nb_frames=88, h264 nb_frames=48; -map 0:V:0 -map 0:a:0 -c:v copy -c:a pcm_s24le -ar 48000, then ffmpeg -i out.mov -map 0:a:0 -f s24le - | wc -c: 290901 bytes, 96967 samples; the same with -af aresample=48000,apad=whole_len=96000,atrim=end_sample=96000: 288000 bytes, 96000 samples; sources of 1 s and 3 s sound under the 2 s picture: 96000 samples both; dvr-prepare 2026-10-24: s03 of the ai-batch, re-timed to 97 frames at 24 fps, got 194000 samples (194484 before, 10 ms past the picture); dvr-prepare 2026-10-24: a 3 s drift clip written with atrim=end_sample=146000 states duration_ts 145998, while nb_frames and the decoded count are 146000; 2026-10-24, ffmpeg 6.1.1, 1.5 s of PCM at 48 kHz: nb_frames was the sample count, 72000, in MOV, MP4 and AVI (the AVI header stated 72856), and N/A in MKV, WAV, MXF and NUT; not tested: where Resolve places the unfitted sound, or whether 20 ms shows after a render

## assemble-ai-media-apply-exit-one-three-ways: dvr-conform apply exit status 1

Severity: silent. Status: UNTESTED.
Happens: By the code, exit 1 means one of three things: apply was refused before Resolve (blocked plan, changed media: nothing touched); the build failed (the bin and a parked timeline stay, report status failed); or the build passed its audit but the report could not be written (the timeline stays, no report file).
Do: On exit 1 read stderr and stdout first: 'so nothing was changed' is a refusal; 'report written' with status failed means a parked timeline in bin dvr RUN; 'the report could not be written' means a built timeline and the stdout page as the only record.
Evidence: follows from the code of dvrkit.conform_cli (_apply returns 0 only when the status is built and the report is written) and conform_apply, not from a Resolve run; tests/test_conform_cli.py, test_conform_apply_run.py and test_conform_apply.py: 196 passed offline on 2026-11-19, and each of the three causes is exercised against the fake Resolve; a live Resolve run is still open

## assemble-ai-media-avg-fps-drift: avg_frame_rate versus r_frame_rate

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A clip whose rate changes shows it in ffprobe 6.1.1: 1 s at 30 fps then 2 s at 15 fps gives r_frame_rate=30/1, avg_frame_rate=10000000/488889 (20.455), 60 frames and 2.933 s, so frames over r_frame_rate say 2.0 s and the clock 2.933 s. The 44 drifted films of the 226-file sweep (23.87-23.97 against 24/1) are not reproduced.
Do: Warn when avg_frame_rate and r_frame_rate are apart (dvr-probe: frame_rate_drift), and take no timeline rate or planned length from such a clip without --fps; convert it to constant frame rate first.
Evidence: ffprobe 6.1.1 run 2026-10-21, no Resolve involved: 64x36 H.264 mp4 from concat of testsrc2 30 fps 1 s and 15 fps 2 s, -fps_mode vfr: r_frame_rate=30/1 avg_frame_rate=10000000/488889 duration=2.933334 nb_frames=60; dvr-manifest bind on that clip 2026-10-21: timeline_fps 30 from r_frame_rate, planned_s 2.0 (60 over 30), qc warn frame_rate_drift: average rate 20.455 fps against a nominal 30 fps, 31.82 percent apart

## assemble-ai-media-bind-exit-zero-with-holes: dvr-manifest bind exit status

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: dvr-manifest bind writes the manifest and exits 0 when shots are missing or refused: the sample gave '8 shot(s): 6 ok, 1 missing, 1 refused'. The only signal is the 'needs attention' list in the output. A caller that tests the exit status alone goes on with a batch that has holes.
Do: Read the summary line and the needs attention list after every bind and quote them, then run check FILE --files and the dry dvr-conform plan, which shows each hole as a GAP or as must_unavailable.
Evidence: rehearsal on the ai-batch sample, 2026-10-21, no Resolve: bind exit 0 with 'needs attention (2)': s07 refused (content_policy), s08 missing (ledger: pending); dvr-manifest bind --help: exit 0 the manifest was written (shots may still be missing or refused), 1 nothing written, 2 could not run

## assemble-ai-media-chain-tools-not-gated-by-hook: dvr-conform apply under the guard hook

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The guard hook gives no decision for dvr-conform apply, dvr-conform plan, dvr-prepare apply, dvr-manifest bind, dvr-render run or dvr-backup: no fresh backup is required and no project is compared. apply saves the open project and takes no backup itself.
Do: Run dvr-backup as its own call after the user's yes and directly before dvr-conform apply, and compare the open project with the one the user named (dvr-doctor status, then --project).
Evidence: dvrkit.guard_engine.GuardEngine asked offline on 2026-10-21 for six Bash commands of the chain with an empty backup folder: decision None, 0 findings and 0 unknown for each; no Resolve involved; dvrkit.conform_apply: the module docstring says 'No backup is taken here: run dvr-backup first', and the build ends with ResolveSession.save

## assemble-ai-media-clip-length-vs-plan: generator clip duration and frame count

Severity: silent. Status: UNTESTED.
Happens: A probe of 736 local generator takes (2026-11-19, one machine) found r_frame_rate 24/1 everywhere and frame counts of 24N+1 for 228 of them; the rest are 24N+k with k up to 14 (3.042, 4.458, 5.167 and 2.333 s the common lengths). Some generators snap durations to whole seconds or run a fraction of a second past the request.
Do: Place shots by probed frame count and fps, never by nominal or planned seconds, and fail a clip whose frames differ from the plan by more than 1.
Evidence: web research 2026-10-18: AI-generated media into Resolve (ffprobe sweep of 226 local files, folder not recorded)

## assemble-ai-media-closing-gap-shortens-cut: gap at the end of the cut in dvr-conform apply

Severity: silent. Status: UNTESTED.
Happens: A gap places no clip: it is an empty stretch of V1 with a Red marker. When the last shot is a gap nothing holds the timeline open, so Resolve is expected to end the timeline at its last item, shorter than the plan's total (168 frames in the sample, s08 closing). The apply audit reads the end frame back and warns timeline_length.
Do: Quote the timeline_length warning of the conform report, which names the closing gap. Ask the user whether a black tail is wanted and add it by hand (resolve-timeline).
Evidence: follows from the code of dvrkit.conform_build (no clip is placed for a gap), not from a Resolve run; since 2026-11-03 conform_audit compares GetEndFrame with totals.frames in offline tests only; the sample's plan, 2026-10-21: s08, the last shot, is a gap and totals.frames is 168

## assemble-ai-media-fit-scaling-unrendered: timelineInputResMismatchBehavior on a conform timeline

Severity: silent. Status: UNTESTED.
Happens: dvr-conform apply sets timelineInputResMismatchBehavior from the plan's fit after the size and the rate (scaleToCrop for fill, scaleToFit for fit, centerCrop for crop) and reads it back. The names come from the stub; how each one fits an off-size take was never seen on a rendered frame. A plan made before the fit, or from footage alone without a fit, leaves the project default.
Do: Ask the user fill, fit or crop before the manifest is edited. After the build look at a frame of an off-size take (resolve-verify), and change a wrong fit through resolve-timeline with a read-back.
Evidence: read from dvrkit.conform_model and dvrkit.conform_build on 2026-11-02: the setting is planned, set and read back; since 2026-11-03 the audit reads it again after the save (fit_differs); offline tests only; Resolve 21 manual built 2026-09-04, Image Sizing and Resolution Independence: the default 'Scale entire image to fit' letterboxes or pillarboxes; read, not run

## assemble-ai-media-flattened-export-not-input: flattened pipeline export

Severity: silent. Status: UNTESTED.
Happens: A pipeline's one-file export is flattened: clips are trimmed, scaled, letterboxed, forced to one fps and pixel format and joined with -c copy, and narration is mixed over the native audio with ducking. Originals, handles and separate stems are lost, so it cannot be re-cut or re-mixed in Resolve.
Do: Assemble from the per-shot originals plus a manifest built from the pipeline's shot list and statuses, never from the flattened export, and use only the elected final render of each shot.
Evidence: source review of a private generation pipeline's export code, 2026-10-18

## assemble-ai-media-fps-filter-changes-frame-count: frame count after ffmpeg fps= on a variable-rate clip

Severity: silent. Status: UNTESTED.
Happens: fps=R places frames by their stamps and keeps the length, not the count: it writes floor(D x R + 1/2) frames for the length D that ffprobe prints (48 frames with a 0.05 s pause became 49). A held last frame that D leaves out adds more: 60 frames of 30 then 15 fps became 90, D says 88. The made file is constant rate; whether Resolve reads that count is untested.
Do: Plan floor(D x R + 1/2) frames and read nb_frames of the made file back; dvr-prepare does both and fits the sound to that count. Import one such file into the sandbox project and read FPS, frames and duration of the clip before relying on the conform of a drift fix.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: 128x72 testsrc2 24 fps, 48 frames, setpts pause of 0.05 s from frame 24, -fps_mode vfr, libx264: r_frame_rate=24/1 avg_frame_rate=1152/49 duration=2.041667 nb_frames=48; -vf fps=24/1 -c:v prores_ks -profile:v 2: r_frame_rate=24/1 avg_frame_rate=24/1 duration=2.041667 nb_frames=49, counted 49; concat of testsrc2 30 fps 1 s and 15 fps 2 s (60 frames, stream duration 2.933334) through fps=30/1: nb_read_frames=90, duration=3.000000; 2026-10-24, dvr-prepare tests: 49 frames at 24 fps with a last packet 124 to 768 ticks of 1/12288 longer made 49, 50 and 51 frames as the formula says; the exact half (256 ticks) rounds up; 2026-10-24, dvr-prepare apply on the dvr-testmedia drift kind at 3, 3.5, 4 and 5 s: 73, 85, 97 and 121 frames, each with 2000 samples of 48 kHz sound per frame; not tested: Resolve importing either file; its clip FPS, frame count and the conform of a clip cut by source frames

## assemble-ai-media-header-frame-count-is-a-claim: nb_frames and duration of a truncated MP4

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: In an MP4 with the moov box first and the tail cut off, ffprobe still prints the header's nb_frames=72 and duration=3.000000 and exits 0, though 21 packets can be read. Only -count_packets (nb_read_packets) shows the truth, at the cost of reading the whole file.
Do: Probe with -count_packets, take the frame count from nb_read_packets, keep the header value as a claim and warn when the two differ.
Evidence: ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: -count_packets on a 3 s 24 fps faststart mp4 of 9908 bytes: nb_frames=72, nb_read_packets=72; same file cut to its first 4954 bytes: nb_frames=72, duration=3.000000, nb_read_packets=21, exit status 0, stderr 'partial file'

## assemble-ai-media-hevc-copy-into-mov-keeps-hev1: codec tag of an HEVC picture stream-copied into MOV

Severity: silent. Status: UNTESTED.
Happens: Copying an hev1 HEVC picture into .mov keeps the tag hev1; -tag:v hvc1 writes hvc1 for the same bitstream. Forum and tracker posts from 2017-2019 say Apple players open only hvc1; no Apple documentation was found and Resolve on Linux was not tested, so dvr-prepare tags hvc1 as a precaution.
Do: Keep -tag:v hvc1 on every HEVC copy into MOV. Import one hev1 and one hvc1 MOV into the sandbox project and compare Type, FPS and a rendered frame before dropping it.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: libx265 12 frames 64x36 -tag:v hev1 in mp4: codec_tag_string=hev1; -c copy to .mov: hev1, exit 0; -c copy -tag:v hvc1: hvc1, exit 0; web search 2026-10-21: trac.ffmpeg.org/ticket/6860 and forum.selur.net/thread-654.html (remux with -tag:v hvc1 as the fix for Apple playback); current macOS behaviour unconfirmed; pinned by tests/test_prepare_ffmpeg_real.py: hev1 source, hvc1 made file; not tested on an Apple player or in Resolve

## assemble-ai-media-length-misses-held-frame: ffprobe duration of an mp4 whose last frame is held

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: In an mp4 joined from 1 s at 30 fps and 2 s at 15 fps (-fps_mode vfr) the packets carry no duration (N/A) and ffprobe reports 2.933334 s, the last stamp, while the edit list holds 3.0 s and fps=30/1 makes 90 frames. Length x rate gives 88: the file is right, the probe's length leaves the held last frame out.
Do: Take more frames than length x rate in a made constant-rate file as a warning, never a failure (dvr-prepare warns prepared_frames, and prepared_sound_fit since the sound is fitted to the frames of the length); fewer frames still mean loss. Same cause at 10 ms: assemble-ai-media-avg-fps-last-packet.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: concat of testsrc2 64x36 30 fps 1 s and 15 fps 2 s, -fps_mode vfr, libx264: 60 frames, r_frame_rate=30/1 avg_frame_rate=10000000/488889 duration=2.933334; last three packets in decode order: pts_time 2.866667, 2.800000, 2.933333, duration_time N/A; ffprobe -v trace: edit list 0 media time 66667 duration 3000000 at time_base 1/1000000 (3.0 s); -vf fps=30/1 -c:v prores_ks: nb_read_frames=90 duration=3.000000. dvr-prepare before the change: failed, the made file has 90 frames, 88 follow from 2.933 s at 30/1 fps; now prepared with warn prepared_frames; 2026-10-24, dvr-prepare apply on a rebuild of the same clip: prepared, warns prepared_frames and prepared_sound_fit (the sound is 2.933 s long, the made picture 3.000 s): 140800 samples of silence beside 90 frames

## assemble-ai-media-lipsync-speech-baked-in: lip-sync clips and narration overlay

Severity: silent. Status: UNTESTED.
Happens: On a lip-sync shot the speech is baked into the clip's native audio together with ambience, and the two cannot be split. A pipeline timeline may start the lip-sync take disabled and a voice-over take enabled; another voice must never be laid over a lip-sync clip. The manifest marks that speech as a voice stem with lip_sync true on the clip's shot; the plan places nothing for it.
Do: Keep native audio on its own track, never place a narration stem over a lip-sync clip (the stem of the clip's own speech carries lip_sync true and rides with its picture), and duck native audio under speech with an explicit loudness pass.
Evidence: source review of a private generation pipeline's export code, 2026-10-18; dvr-conform plan on scratch manifests of tiny ffmpeg files, 2026-10-28, no Resolve: a voice stem with lip_sync true on its speech_lipsync shot is not placed and fails nothing; any other voice stem on the shot fails voice_over_lipsync; same runs: lip_sync without a shot_id, on a shot with audio_content ambience, or on a music stem fails lip_sync_contradiction

## assemble-ai-media-missing-shots-normal: refused or missing generator shots

Severity: silent. Status: UNTESTED.
Happens: Generation batches arrive with holes: a likeness or safety filter can refuse a shot (human figures and faces, also stylised ones), a shot can hang in 'running' with no error, and a refused speech take leaves a video with no voice. In the author's Seedance 2.5 runs only 2 of 66 clips arrived over two 300 s projects.
Do: Treat a missing shot as normal: fail loudly on a shot with no result, apply the per-shot fallback (black, hold, title, skip) and never trigger regeneration from the assembly step.
Evidence: author's generation runs, 2026-08; source review of a private generation pipeline's export code, 2026-10-18

## assemble-ai-media-mixed-fps-source-ranges: AppendToTimeline ranges with mixed-fps sources

Severity: silent. Status: UNTESTED.
Happens: A third-party project reports that with mixed-fps sources AppendToTimeline floors the source ranges (startFrame, endFrame), which rounds cut points down.
Do: Do not assume frame-exact cuts on clips whose frame rate differs from the timeline: check the first and last frame of each appended range on a rendered frame.
Evidence: https://github.com/samuelgursky/davinci-resolve-mcp

## assemble-ai-media-mixed-frame-rate-none: mixed frame rate handling

Severity: silent. Status: UNTESTED.
Happens: Per the 21.1 manual as relayed by research, the Mixed frame rate format must be set before media is imported: any value but None conforms every clip to the timeline rate, while None plays clips at the timeline rate and changes their speed. The stubs expose it as timelineFrameRateMismatchBehavior (example value 'resolve'). Not run here.
Do: Set timelineFrameRate and timelineFrameRateMismatchBehavior before the first import (24 when all clips are 24, 30 only if delivery demands) and read both back.
Evidence: web research 2026-10-18: AI-generated media into Resolve (21.1 manual); stubs 21.1.1.10, read 2026-10-19: timelineFrameRateMismatchBehavior is a declared timeline setting

## assemble-ai-media-mkv-duration-only-in-tags: ffprobe stream duration of a Matroska file

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: In a Matroska or WebM file ffprobe prints duration=N/A and nb_frames=N/A for every stream; the stream length sits in the tag DURATION (00:00:02.000000000). A file made by mkvmerge may carry DURATION-eng instead (not reproduced). Only the container duration is a number.
Do: When duration is N/A read the length from the stream tag DURATION or DURATION-<language>, count packets for the frames, and say which source a number came from.
Evidence: ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: a 2 s mkv (libx264, aac): both streams duration=N/A nb_frames=N/A; TAG:DURATION video 00:00:02.000000000, audio 00:00:02.021000000; format duration=2.021000; same streams copied to mp4 with -c copy: video duration=1.999000 nb_frames=48, audio duration=2.026167 nb_frames=95; DURATION-eng not reproduced: mkvmerge is not installed; dvrkit.probe takes a language suffix on the strength of the code only

## assemble-ai-media-mov-drops-container-tags: container tags of a file written to MOV by ffmpeg

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Into a .mov, ffmpeg drops the free-form AIGC tag of Kling on -c copy, with -map_metadata 0 and on a ProRes encode; adding -movflags +use_metadata_tags keeps it in all three (mp4: deliver-ffmpeg-strips-provenance-tags). The flag also writes the source's major_brand and compatible_brands as tags, so ffprobe reports isom for a file whose ftyp is 'qt  '.
Do: End every ffmpeg step into MOV with -map_metadata 0 -movflags +use_metadata_tags and read the tag back with ffprobe -show_entries format_tags. Read the brand from the ftyp bytes, not from major_brand in format_tags.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: 128x72 mp4 (libx264, aac) made with -movflags +use_metadata_tags -metadata AIGC={...} shows TAG:AIGC and TAG:title in format_tags; -i tagged.mp4 -c copy a.mov; the same with -map_metadata 0; and -vf fps=24/1 -c:v prores_ks -profile:v 2 -pix_fmt yuv422p10le -c:a copy: no AIGC in format_tags, title and encoder kept; the -c copy and the ProRes command again with -map_metadata 0 -movflags +use_metadata_tags: TAG:AIGC present with the identical JSON value; that .mov: format_tags show major_brand=isom compatible_brands=isomiso2avc1mp41, while xxd of its first bytes shows ftyp then 'qt  ' (0x71742020); pinned by tests/test_prepare_ffmpeg_real.py (AIGC survives a prepared copy); not reproduced: a C2PA uuid box, a Resolve render of a tagged input

## assemble-ai-media-prepare-skips-manifest-hash: dvr-prepare apply on a take changed after the bind

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: dvr-prepare never compares a file's sha256 with the manifest. A take with one byte appended after the bind was prepared without a word (exit 0). check --files exits 1 with hash_mismatch, and a plan made from that report turns the shot into GAP source_changed (READY when the shot is not must).
Do: Run dvr-manifest check FILE --files before every dvr-prepare apply and stop on exit 1. A change after prepare is harmless: the prepared copy is what the plan places and what apply re-hashes.
Evidence: rehearsal on the ai-batch sample, 2026-10-21, no Resolve: printf x >> s02.mp4, then check --files exit 1 hash_mismatch, dvr-prepare apply exit 0, conform plan exit 0 with 'GAP source_changed'; the same file changed after prepare: the plan stays READY and places the prepared copy

## assemble-ai-media-prores-drops-range-tag: colour range of a file encoded to ProRes by ffmpeg

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A full-range clip (yuvj420p, color_range=pc, Y 0 to 255) encoded with prores_ks yuv422p10le keeps colour_primaries, colour_transfer and colour_space, but color_range reads unknown and the levels are rescaled: Y 0..255 became 64..940, the limited 10-bit range. The look is kept, the tag is gone.
Do: Expect color_range=unknown on a ProRes file and compare levels (signalstats YMIN and YMAX) when range matters; dvr-prepare warns colour_range_rescaled. What Resolve shows for such a clip is untested.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: nullsrc 256x72 luma ramp (geq=lum='X'), libx264 -color_range pc and bt709 colour tags: ffprobe pix_fmt=yuvj420p color_range=pc, primaries, transfer, matrix bt709; -vf fps=24/1 -c:v prores_ks -profile:v 2 -pix_fmt yuv422p10le: pix_fmt=yuv422p10le color_range=unknown, the three colour tags still bt709; ffmpeg -vf signalstats,metadata=print: source lavfi.signalstats.YMIN=0 YMAX=255; ProRes file YMIN=64 YMAX=940; not tested: the clip attributes or the image Resolve shows for the ProRes file, or in a full-range project

## assemble-ai-media-scale-bends-pixel-aspect: ffmpeg scale and pad to a fixed size

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: scale keeps the display aspect ratio of its input by changing the sample aspect ratio when the new size has another shape: 144x256 SAR 1:1 scaled to 140x256 is SAR 36:35 (DAR 9:16); scale plus pad to 160x256 is SAR 2241:2240. Only setsar=1 gives square pixels back (DAR then 35:64).
Do: End every scale, scale-and-pad or crop-after-scale chain with setsar=1 and read sample_aspect_ratio on each prepared file. What Resolve does with a non-square SAR on import is untested.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: source 144x256, ffprobe sample_aspect_ratio=1:1 display_aspect_ratio=9:16; -vf scale=140:256: width=140 height=256 sample_aspect_ratio=36:35 display_aspect_ratio=9:16; -vf scale=140:256,setsar=1: sample_aspect_ratio=1:1 display_aspect_ratio=35:64; -vf scale=140:256:force_original_aspect_ratio=decrease,pad=160:256:(ow-iw)/2:0: width=160 sample_aspect_ratio=2241:2240 display_aspect_ratio=2241:3584; found by the independent ffprobe check of dvr-testmedia: its handheld chain (scale by a zoom, then crop) read a SAR other than 1:1 until setsar=1 closed it (testmedia_recipe._handheld)

## assemble-ai-media-still-shot-becomes-gap: still shot in dvr-conform plan

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The conform places videos only. Without a prepare report a still shot with a PNG becomes GAP image_not_supported. dvr-prepare loops the picture into a ProRes clip of planned_s (still_clip) and the conform places it. A shot that is not must makes no blocker, so a plan without the loop reads READY with an empty stretch.
Do: Plan the conform with the prepare report, quote every GAP line before apply, and check a frame of each looped still in the master (resolve-verify): how Resolve reads the untagged loop is untested.
Evidence: rehearsal on the ai-batch sample, 2026-10-21, no Resolve: s04 pointed at a PNG: 'GAP not_in_report' with a prepare report, 'GAP image_not_supported' without one, plan READY in the first case; ffprobe reports 25 fps for a PNG: see assemble-ai-media-still-image-reports-25-fps; 2026-11-02, no Resolve: dvr-prepare loops a still with real ffmpeg (tests/test_prepare_made.py) and the conform places the clip (tests/test_conform_plan_pictures.py); before, prepare skipped stills: GAP not_in_report

## assemble-ai-media-truncated-wav-probes-short: ffprobe duration of a WAV cut off in the middle

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A WAV cut in half probes cleanly with rc 0 and the length of the data that is left (0.999604 s of 2 s); no tool reports an error. It is a valid, shorter sound, and a hash taken after the cut matches the manifest.
Do: Give every stem a duration_s in the manifest: dvr-conform plan warns (stem_trimmed) when the file holds fewer frames than asked; without it a short file is used as it is.
Evidence: ffprobe 6.1.1 on the install machine 2026-10-21, no Resolve involved: a 2 s 48 kHz sine WAV of 192078 bytes cut to 96039 bytes: rc 0, duration=0.999604, nothing on stderr; follows from the code of dvrkit.conform_audio: duration_s 2 against that file (0.999604 s) asks for 48 frames where the file holds 24, so stem_trimmed is warned and 24 frames are placed

## assemble-ai-media-24fps-master-no-delivery: dvr-deliver of a master at 24 fps

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: dvr-deliver, with and without --platform, accepts only a 1080x1920 master at 30 fps. A 144x256 master at 24 fps was refused, exit 2, nothing written; with --platform tiktok the message adds that the platform itself takes 23 to 60 fps. A 24 fps assembly has no platform delivery path in the plugin; dvr-deliver --profile review delivers it at its own size and rate for review only.
Do: Agree the 24 or 30 fps choice with the user before the bind. For a 24 fps cut make the review copy with --profile review, and deliver the platform file outside the plugin until the recipe supports the rate.
Evidence: dvr-deliver [--platform tiktok] on a prepared 144x256 24 fps ProRes sample, 2026-10-21, no Resolve involved: exit 2, 'master is 144x256 at 24.00 fps, expected 1080x1920 at 30'; data/platform-specs.json verified_on 2026-10-19: instagram_reels 23 to 60 fps, facebook_reels 24 to 60, tiktok 23 to 60; read from dvrkit.deliver_cli on 2026-11-02: --profile review delivers a master at its own size, rate and colour tags; not run on a 24 fps master here

## assemble-ai-media-avg-fps-last-packet: avg_frame_rate below r_frame_rate

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: avg_frame_rate is frames over duration, so one longer last packet lowers it while every timestamp stays on the 1/24 s grid and r_frame_rate stays 24/1: 97 frames over 4.052 s read 23.94. That is not accumulated drift; the sync cost is the extra ten milliseconds of that packet.
Do: Before transcoding a clip for avg < r, compare the container length with frames / r_frame_rate: a gap of a few milliseconds is one long packet and needs no conversion; a gap of frames is drift.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: dvr-testmedia clip drift (ai-batch s03.mp4), dvr-probe: 24 fps, 97 frames, 4.052 s; warn frame_rate_drift average 23.94 fps against 24; 97 / 24 = 4.0417 s: the container is 10 ms longer, the same clip kind without the long last packet (s01.mp4) reads 4.042 s and raises no drift warning; dvr-prepare 2026-10-24 re-times s03 anyway, to 97 whole frames, and cuts the sound to them: 194000 samples, 4.041667 s each; before, the sound kept the extra 10 ms; does not say what the 44 drifting files of the survey are: only that this signature can come from one packet

## assemble-ai-media-clip-property-variance: generator clip size, colour tags, audio

Severity: quirk. Status: UNTESTED.
Happens: A research agent's ffprobe sweep of 226 local video files found non-standard sizes (846x484, 832x480, 2544x1456), no colour tags on H.264 output but tv/bt709 on a 1080p HEVC generator, 49 files without audio, and AAC at 32, 44.1 or 48 kHz with audio lengths from -10 to +44 ms off the video on 720 local takes (2026-11-19), where -87 and +199 ms were not reproduced. Not reproduced here.
Do: Probe size, colour tags, audio presence and rate on every clip; never trust provider metadata, which may lack fps, codec and bit depth. Normalise audio to 48 kHz pcm_s24le, with synthetic silence for silent clips, before import.
Evidence: web research 2026-10-18: AI-generated media into Resolve (ffprobe sweep of 226 local files, folder not recorded); source review of a private generation pipeline's export code, 2026-10-18

## assemble-ai-media-conform-does-not-retime: dvr-conform plan with clips off the timeline rate

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: dvr-prepare keeps every clip's rate (it only makes a drifting rate constant) and conform v1 does not retime. With timeline_fps 30 and 24 fps clips every placed shot fails frame_rate_not_timeline, before and after prepare. With 29.97 the plan also fails fractional_fps. apply refuses a blocked plan.
Do: Settle the timeline rate with the user before the bind: the clips' own rate builds today. A 30 fps timeline needs a conversion outside the chain or a measured Resolve conform (assemble-ai-media-mixed-frame-rate-none).
Evidence: rehearsal on the ai-batch sample, 2026-10-21, no Resolve: timeline_fps 30 with six 24 fps clips: BLOCKED, six frame_rate_not_timeline after prepare; timeline_fps 29.97: fractional_fps plus frame_rate_not_timeline; the message names the ledger id assemble-ai-media-mixed-frame-rate-none and says the conform does not retime in v1

## assemble-ai-media-cover-art-is-a-video-stream: attached_pic cover art in an audio file

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A cover picture in an mp3 or m4a is listed as a second stream with codec_type=video, r_frame_rate=90000/1, avg_frame_rate=0/0, the audio's duration and attached_pic=1. A check that counts video streams takes the music file for a clip with a picture.
Do: Skip streams with disposition attached_pic=1 when deciding whether a file has a picture, and never read a frame rate from them.
Evidence: ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: a 2 s mp3 with a 64x64 png attached as attached_pic: stream 1 codec_name=png codec_type=video r_frame_rate=90000/1 avg_frame_rate=0/0 duration=2.037556 attached_pic=1

## assemble-ai-media-path-resolve-symlink-loop: pathlib.Path.resolve on a symlink loop (Python 3.11)

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: On Python 3.11.9 Path('a').resolve() raises RuntimeError: Symlink loop for two links that point at each other, although strict is False; os.path.abspath returns the lexical path and os.stat raises OSError errno 40. ffmpeg exits 216 and ffprobe 1 with 'Too many levels of symbolic links'.
Do: Catch RuntimeError around Path.resolve() on paths a user hands in, fall back to os.path.abspath and let the probe or the open fail with the OS error, which names the file (dvr-prepare select does).
Evidence: python3 -I on the install machine 2026-10-21, no Resolve involved: ln -s b a; ln -s a b; Path('a').resolve() -> RuntimeError: Symlink loop from '<dir>/a'; os.path.abspath('a') returns '<dir>/a'; os.stat('a') -> OSError: [Errno 40] Too many levels of symbolic links: 'a'; ffmpeg -i a -f null - exit 216 and ffprobe a exit 1, both 'Too many levels of symbolic links'

## assemble-ai-media-pcm-in-mp4-is-ipcm: pcm_s24le written into an mp4 and read back by ffprobe

Severity: quirk. Status: UNTESTED.
Happens: ffmpeg writes pcm_s24le into .mp4 as ipcm and ffprobe reads it back as pcm_s32le with 32 bits per sample, while the same sound in .mov is pcm_s24le (in24) and in .wav pcm_s24le. A check that compares codec names after writing PCM into an mp4 fails; Resolve's reading of ipcm in mp4 is untested.
Do: Write PCM sound into MOV or WAV, never mp4 (dvr-prepare writes .mov and .wav only), and classify any pcm_ codec as uncompressed on input.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: sine 1 s, -c:a pcm_s24le out.mp4: codec_name=pcm_s32le codec_tag_string=ipcm bits_per_sample=32 bits_per_raw_sample=32; the same command to out.mov: pcm_s24le in24 24 bits; to out.wav: pcm_s24le 24 bits; not tested: Resolve importing the ipcm mp4

## assemble-ai-media-prepare-plan-pin-optional: dvr-prepare apply without --plan

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: dvr-prepare apply runs without --plan: the pin that makes the run start only when planning again gives the same files, hashes and decisions is optional. A run without it prepares whatever the inputs are at that moment, not the plan a person reviewed.
Do: Save dvr-prepare plan --json to a file, quote the page, then run dvr-prepare apply --plan FILE so that the reviewed plan is the one that runs.
Evidence: rehearsal on the ai-batch sample, 2026-10-21, no Resolve: dvr-prepare apply --manifest M --out NEW without --plan: exit 0 and a report; with --plan from another run: exit 1, 'differs from this run'

## assemble-ai-media-prores-bits-per-pixel: size of a prores_ks profile 2 file by frame size

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: ffmpeg prores_ks profile 2 (yuv422p10le) on noise takes 4.7 bits per pixel at 128x72, 4.2 at 640x360, 2.8 at 1280x720 and 2.5 at 1920x1080: small frames cost more per pixel, so one factor over- or under-shoots. Only noise was measured. render-size-estimate-from-one-measurement is Resolve's ProRes 422 HQ, another profile.
Do: Estimate from the largest figure (4.7 bits per pixel) plus 10 percent, as dvr-prepare does, or encode 24 frames of the real size first when space is tight. Measure natural footage before trusting a lower figure.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: source color=c=gray:s=WxH:r=24:d=1,noise=alls=100:allf=t+u, 24 frames, -c:v prores_ks -profile:v 2 -pix_fmt yuv422p10le; file bytes at 128x72, 640x360, 1280x720, 1920x1080: 130370, 2896949, 7702578, 15561307; bits per pixel 4.72, 4.19, 2.79, 2.50; with nullsrc,geq=random(1)*255:128:128 as the source: 4.74, 4.21, 2.80, 2.51 bits per pixel; dvr-prepare estimates 4.7 x 1.1 at every size, 1.9 times the 1080p figure; encode speed and natural footage were not measured on 2026-10-21; dvr-prepare plan on the ai-batch test dataset (smooth synthetic picture), 2026-10-24: 56.3 MiB estimated for the ProRes 422 copy of s03, 11248378 bytes written (720x1280, 97 frames, 1.0 bits per pixel), 5.25 times less

## assemble-ai-media-report-pinned-to-manifest: dvr-prepare report after a manifest edit

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A prepare report carries the sha256 of the manifest it was made from. After the manifest is edited, dvr-conform plan --prepared fails report_stale ('run dvr-prepare again'). The only way back is a second dvr-prepare apply into a new folder, which copies every file again.
Do: Settle every decision (criticality, fallback, status) and edit the manifest once, before dvr-prepare apply. The dry plan without --prepared needs no report and shows each gap first.
Evidence: rehearsal on the ai-batch sample, 2026-10-21, no Resolve: prepare apply of the original manifest, then conform plan with the decided manifest: exit 1, 'fail report_stale (plan)'; a saved prepare plan of another run is refused too: 'the saved plan ... differs from this run', exit 1, the folder and the manifest hash named

## assemble-ai-media-sound-claim-on-silent-file: audio_content on a shot whose file has no sound

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A shot that claims audio_content ambience or speech_lipsync, with a file that has no audio stream, loses its picture: GAP audio_missing in a plan without a prepare report, GAP prepare_failed with one (dvr-prepare refuses the file and exits 1). For a must shot the plan is BLOCKED.
Do: Set audio_content to none for a clip that is meant to be silent, or replace the file. Prepare adds silence only to shots that expect none.
Evidence: rehearsal on the ai-batch sample, 2026-10-21, no Resolve: s04 has no sound stream; with audio_content ambience: 'GAP audio_missing' without a report, prepare apply exit 1 '1 refused', then 'GAP prepare_failed' with the report; with audio_content none the same file is prepared with silence_add

## assemble-ai-media-still-image-reports-25-fps: ffprobe on a PNG or JPEG still

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A still image is one video stream in a png_pipe or jpeg_pipe container with r_frame_rate=25/1 and avg_frame_rate=25/1 (a default, not a rate), duration=N/A, nb_frames=N/A and nb_read_packets=1. Rate and length rules would judge a title card as a 25 fps clip of unknown length.
Do: Call a file a still when its codec is a picture codec, it has no sound and at most one frame, and judge it by size, aspect and colour tags only.
Evidence: ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: -count_packets on a 64x64 png: codec_name=png r_frame_rate=25/1 avg_frame_rate=25/1 duration=N/A nb_frames=N/A nb_read_packets=1 format_name=png_pipe; same picture as jpg: codec_name=mjpeg r_frame_rate=25/1 avg_frame_rate=25/1 format_name=jpeg_pipe

## assemble-ai-media-truncated-mp4-moov-missing: ffprobe of an mp4 or mov cut off before its moov atom

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: ffmpeg writes the moov atom of an mp4 at the end of the file, so a copy or download that stopped halfway has no index: ffprobe exits 1 with 'moov atom not found' and prints no stream. The file keeps its size, extension and a stable SHA-256, so only the probe shows that it is broken.
Do: Probe every file the conform uses and treat a probe failure as an unusable file (a gap in dvr-conform plan, reason file_unreadable), never as an empty clip. A manifest hash taken after the cut cannot catch it.
Evidence: ffprobe 6.1.1 on the install machine 2026-10-21, no Resolve involved: a 97-frame 64x36 libx264 mp4 made by ffmpeg (no faststart), cut to 3161 of 6323 bytes: rc 1, 'moov atom not found', 'Invalid data found when processing input'; dvrkit.probe.MediaProber raises ProbeError for it and dvr-conform plan makes the shot a gap with reason file_unreadable (tests/test_conform_plan_run.py, TestRealFiles, real ffmpeg); the same cut with -movflags +faststart still probes with rc 0: see assemble-ai-media-header-frame-count-is-a-claim

## assemble-ai-media-vp9-av1-not-copyable-into-mov: ffmpeg -c copy of a VP9 or AV1 picture into MOV

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: ffmpeg cannot stream-copy VP9 or AV1 into a .mov: 'vp9 only supported in MP4.' or 'av1 only supported in MP4 and AVIF.', then 'Could not write header', exit 234, and an empty output stays behind. The cause is the fourth line from the end of stderr, so a message built from the last three lines does not show it.
Do: Decide from codec_name before the run and refuse VP9 and AV1 for MOV by name (dvr-prepare keeps a list of copyable codecs), or re-encode on purpose. Write to a .part file so that an empty leftover is never the result.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: 64x36 12 frames libvpx-vp9 in webm; -i vp9.webm -c copy vp9.mov printed '[mov @ ...] vp9 only supported in MP4.', exit 234, and vp9.mov is 0 bytes; then 'Could not write header (incorrect codec parameters ?): Invalid argument' and 'Error opening output file vp9.mov.'; 128x72 12 frames libaom-av1 in mp4 (codec_tag av01): -c copy av1.mov, and with -f mov: 'av1 only supported in MP4 and AVIF.', the same header error, exit 234; stderr order: the cause, 'Could not write header', 'Error opening output file', 'Error opening output files'; REASON_LINES=3 in dvrkit.commands keeps the last three, without the cause; h264 and hevc copied into MOV without error in the same session

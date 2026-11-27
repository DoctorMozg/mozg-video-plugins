# Traps: verify

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- verify-closed-gop-not-in-ffprobe: closed or open GOP of a delivered file
- verify-ebur128-silence-reads-minus-70: ebur128 integrated loudness of silence or of audio under 0.4 s
- verify-ffmpeg-no-overwrite-flag-exits-zero: ffmpeg -n
- verify-ffmpeg-vsync-removed-in-master: ffmpeg -vsync
- verify-ffprobe-failure-prints-empty-json: ffprobe -of json on a file it cannot read
- verify-ffprobe-wording-differs-from-the-specs: ffprobe profile, level, container and colour names against the platform specs
- verify-settings-do-not-prove-the-file: render output check
- verify-still-black-without-video: ExportCurrentFrameAsStill
- verify-still-needs-edit-page: ExportCurrentFrameAsStill
- verify-still-takes-the-playhead-frame: ExportCurrentFrameAsStill
- verify-x265-open-gop-words-in-sei: closed or open GOP of an HEVC file made by libx265
- verify-ebur128-map-fails-without-audio: ffmpeg -map 0:a:0 with ebur128 on a file that has no audio stream
- verify-ffmpeg-display-rotation-is-input-only: ffmpeg -display_rotation and side data rotation
- verify-ffprobe-field-order-is-the-flag: field_order of an H.264 stream
- verify-no-eyes: viewer and playback

<!-- toc:end -->

## verify-closed-gop-not-in-ffprobe: closed or open GOP of a delivered file

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: ffprobe has no key for a closed GOP: -show_streams lists only closed_captions=0. libx264 stores its options in an SEI message, so grep -a -o 'open_gop=[01]' reads the setting, but nothing is found once the SEI is removed. The keyframe gap can be read from the keyframe times.
Do: Report a closed GOP as UNVERIFIED unless the x264 SEI string is in the file, read the keyframe gap from the times with -skip_frame nokey, and get the guarantee by encoding without open-gop.
Evidence: ffmpeg and ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: 5 s libx264 mp4, 128x72, 30 fps, -g 60 -sc_threshold 0; ffprobe -show_streams | grep -i -E 'gop|closed' prints only closed_captions=0; grep -a -o 'open_gop=[01]' finds open_gop=0 by default, open_gop=1 with -x264-params open-gop=1 and nothing after -bsf:v filter_units=remove_types=6 (SEI removed); ffprobe -select_streams v:0 -skip_frame nokey -show_entries frame=pts_time -of csv=p=0 lists keyframes at 0, 2 and 4 s

## verify-ebur128-silence-reads-minus-70: ebur128 integrated loudness of silence or of audio under 0.4 s

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: ebur128 prints I: -70.0 LUFS for pure silence and for audio shorter than 0.4 s: the floor of its gate, not -inf. The peak is -inf dBFS for pure silence and a finite number for the short clip. -70.0 is no loudness, and no target window around -14 contains it.
Do: Treat integrated <= -70.0 as 'no reading': fail the loudness check with that wording, show the peak on its own and write -inf as text in JSON. Never compare -70.0 with a target as if it were measured.
Evidence: ffmpeg 6.1.1 run on the install machine 2026-10-21, no Resolve involved: ebur128=peak=true:framelog=quiet on 3 s of a sine at volume=0 prints I: -70.0 LUFS and Peak: -inf dBFS; the same filter on 0.2 s of a 440 Hz sine prints I: -70.0 LUFS and Peak: -16.1 dBFS; the verify task text expected -inf LUFS for silence; Deliverer.measure_loudness returns the -70.0 above

## verify-ffmpeg-no-overwrite-flag-exits-zero: ffmpeg -n

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: With -n and an output that already exists, ffmpeg 6.1.1 prints 'File ... already exists. Exiting.' and exits with code 0; the old file stays and a caller that reads the exit code reports success.
Do: Refuse an existing output path (a symlink too) before the run and check the file you expect afterwards; -n is a second line of defence only.
Evidence: ffmpeg 6.1.1 run 2026-10-19: a second run with -n on an existing a.mp4 printed the message, exit code 0, file size unchanged

## verify-ffmpeg-vsync-removed-in-master: ffmpeg -vsync

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: -vsync is still in the option table of FFmpeg n7.1 and n8.0 (behind FFMPEG_OPT_VSYNC, 'deprecated, use -fps_mode') and gone from master; -fps_mode needs 5.1 or later. The default sync of a rawvideo output copies frames into timestamp gaps.
Do: To read picked frames use select, then setpts=N/FRAME_RATE/TB: no sync option, and the same bytes on 6.1.1 as -vsync 0 for CFR, VFR and elementary streams.
Evidence: fftools/ffmpeg_opt.c options table read 2026-10-19: tags n7.1 and n8.0 list vsync, master does not; ffmpeg 6.1.1 run 2026-10-19: -vsync 0, -fps_mode passthrough and select+setpts gave one md5 on a CFR, a VFR and a raw H.264 stream; the default gave 46 frames for 3 picked

## verify-ffprobe-failure-prints-empty-json: ffprobe -of json on a file it cannot read

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: On a damaged or missing file ffprobe exits 1 and still prints an empty JSON object on stdout (5 bytes); the reason goes to stderr. A caller that parses stdout alone gets a document without streams, which reads as 'no picture and no sound', not as 'unreadable'.
Do: Test the exit status before reading stdout, take the reason from stderr, and report such a file as unreadable, never as empty.
Evidence: ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: -v error -count_packets -show_format -show_streams -of json on a text file named bad.mp4: exit 1, stdout 5 bytes ({ LF LF } LF), stderr 'moov atom not found'; same call on a path that does not exist: exit 1, the same 5 bytes on stdout, stderr 'No such file or directory'

## verify-ffprobe-wording-differs-from-the-specs: ffprobe profile, level, container and colour names against the platform specs

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: ffprobe prints the H.264 profile as High, the AAC profile as LC, the level as an integer (H.264 4.2 reads 42, HEVC 4.1 reads 123) and the same format_name for mp4 and mov. The platform specs write high, lc and 4.2. A file written without colour flags reports all four colour tags as unknown.
Do: Compare profiles in lower case, compare an H.264 level as round(cap * 10) and an HEVC level as round(cap * 30), tell mp4 from mov by the extension or the major_brand tag (isom, qt), and treat the colour value unknown as a missing tag.
Evidence: ffmpeg and ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: 128x72 lavfi clips; libx264 mp4 reads codec_name=h264 profile=High field_order=progressive, its aac track profile=LC; -level:v 4.2 reads back as level=42 (JSON number 42); with -color_range tv -colorspace bt709 -color_trc bt709 -color_primaries bt709 the four tags read tv, bt709, bt709, bt709; libx264 -level 4.1 reads level=41; libx265 -x265-params level-idc=4.1 reads level=123 (ffprobe -select_streams v:0 -show_entries stream=codec_name,profile,level -of csv=p=0); the same libx264 clip written without colour flags prints color_range, color_space, color_transfer and color_primaries as unknown; format_name is mov,mp4,m4a,3gp,3g2,mj2 for both the mp4 and the mov; format_tags major_brand differs: isom for mp4, qt for mov; the webm prints matroska,webm; libx265 mp4 with -tag:v hvc1 reads codec_name=hevc profile=Main codec_tag_string=hvc1; libvpx-vp9 reads profile=Profile 0; libopus reads profile=unknown

## verify-settings-do-not-prove-the-file: render output check

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: Resolve returns True and records the codec you asked for even when the encoder falls back to another one, and a failed decode shows up as a flat black frame.
Do: Run ffprobe on the output file, decode frames and look at their luma, and measure loudness on the rendered audio.
Evidence: sandbox measurement of 2026-10-18: verification rules; sandbox sweep of 2026-10-17: seeing the result

## verify-still-black-without-video: ExportCurrentFrameAsStill

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: ExportCurrentFrameAsStill returns the graded, composited frame in 35 to 70 ms, but answers True and writes a black frame when no video lies under the playhead. In one run: luma 0.0, GetCurrentVideoItem and GrabStill None, AddRenderJob '' (a timeline without a video item). GetCurrentClipThumbnailImage works on the Color page only.
Do: Check that GetCurrentVideoItem returns an item before a still, treat None from GrabStill as a failed grab, and judge every still by its pixels, not by the return value.
Evidence: sandbox sweep of 2026-10-17: seeing the result; sandbox sweep of 2026-10-17: GetCurrentVideoItem None, Timeline.GrabStill None, AddRenderJob '' for both one-frame jobs, exports luma=0.0 bytes=33269; sandbox sweep of 2026-10-17: same script with an item returned: GrabStill gave a still, exports luma=103.9 bytes=1118520, one-frame jobs queued; earlier sandbox findings, audio-only renders: a timeline without any video item cannot queue a video job (AddRenderJob returns '')

## verify-still-needs-edit-page: ExportCurrentFrameAsStill

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A still cannot be exported while Resolve shows the Deliver page, which is where every render leaves it (GetCurrentRenderMode also switches to Deliver).
Do: Call OpenPage('edit') and read GetCurrentPage() back before the export.
Evidence: sandbox sweep of 2026-10-17: seeing the result; sandbox check of 2026-11-04: a finished render job left Resolve on the Deliver page; OpenPage edit returned True and GetCurrentPage read edit

## verify-still-takes-the-playhead-frame: ExportCurrentFrameAsStill

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A still export takes whatever frame is under the playhead and reports no error for a wrong one.
Do: Move the playhead with SetCurrentTimecode and read GetCurrentTimecode back before every export.
Evidence: sandbox sweep of 2026-10-17: the playhead

## verify-x265-open-gop-words-in-sei: closed or open GOP of an HEVC file made by libx265

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: libx265 writes its options into an SEI text as plain words: ' open-gop' by default and ' no-open-gop' after open-gop=0. There is no open_gop= key, so a reader written for x264 finds nothing and has to call an HEVC file UNVERIFIED. An mpeg4 file and an SVT-AV1 file carry no GOP setting text.
Do: Keep a closed-GOP claim on a non-x264 file at UNVERIFIED, as dvr-verify does. If HEVC deliveries matter, read the words after 'x265.org - options:' and test it on libx265 clips; the text is gone once the SEI is stripped.
Evidence: ffmpeg 6.1.1 with libx265 3.5 run on the install machine 2026-10-21, no Resolve involved: 128x72, 48 frames, 24 fps; grep -a -o -E '(no-)?open-gop' prints ' open-gop' by default and ' no-open-gop' with -x265-params open-gop=0; grep -a -c open_gop on the same HEVC file prints 0; dvr-verify with --expect closed_gop=true says UNVERIFIED: the stream carries no x264 settings text to read it from; libx264, same clip, 2026-10-21: default and -flags +cgop write open_gop=0; -x264-params open-gop=1 writes open_gop=1, also together with -flags +cgop; libsvtav1 1.7.0, 128x72, 48 frames, 24 fps: grep -a -o -E 'open[-_]gop' finds nothing in the file; dvr-verify says closed_gop UNVERIFIED for it and for a libavcodec mpeg4 file

## verify-ebur128-map-fails-without-audio: ffmpeg -map 0:a:0 with ebur128 on a file that has no audio stream

Severity: quirk. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: On a file without an audio stream ffmpeg stops before it measures: Failed to set value '0:a:0' for option 'map': Invalid argument, exit status 234. Deliverer.measure_loudness turns that refusal into 'NAME has no audio stream, so there is no loudness to measure' (a DeliveryError), so a video-only file no longer ends as a raw ffmpeg error.
Do: Read the streams first: no audio stream fails the audio check, and the loudness check says 'no audio stream' without starting the meter. dvr-verify does this and never runs the meter on such a file.
Evidence: ffmpeg 6.1.1 run on the install machine 2026-10-21, no Resolve involved: ffmpeg -i video_only.mp4 -map 0:a:0 -af ebur128=peak=true:framelog=quiet -f null - prints the map error above and exits 234; src/dvrkit/deliver_run.py measure_loudness (deliver.py until 2026-10-24): maps 0:a:0, and on that map refusal raises DeliveryError naming the file as having no audio stream (2026-10-21)

## verify-ffmpeg-display-rotation-is-input-only: ffmpeg -display_rotation and side data rotation

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: -display_rotation 90 before -i writes a display matrix that ffprobe reads back as side data rotation=90; width and height stay as stored. After the input, as an output option, ffmpeg refuses it and exits 234.
Do: Read rotation next to width and height and swap them for 90 and 270; make rotated test media with -display_rotation before -i and -c copy.
Evidence: ffmpeg 6.1.1 run on the install machine 2026-10-19, no Resolve involved: -display_rotation 90 -i t.mp4 -c copy: ffprobe prints width=128 height=72 and SIDE_DATA rotation=90; -i t.mp4 -c copy -display_rotation 90 out.mp4: 'Option display_rotation ... cannot be applied to output url', exit 234, no file written

## verify-ffprobe-field-order-is-the-flag: field_order of an H.264 stream

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: ffprobe field_order shows the flag the encoder wrote, not the picture. -vf interlace=scan=tff makes a truly interlaced picture that x264 still labels progressive; only -flags +ildct+ilme or -x264-params tff=1 gives tt. progressive proves nothing.
Do: Take a field_order other than progressive as certain and progressive as 'not signalled'; to make interlaced test media use -x264-params tff=1.
Evidence: ffmpeg 6.1.1 run on the install machine 2026-10-19, no Resolve involved: 128x72 24 fps 1 s libx264 clips, field_order read back: plain progressive; -vf setfield=tff progressive; -vf interlace=scan=tff progressive; same clips with -flags +ildct+ilme: tt; with -x264-params tff=1: tt; with both the interlace filter and -x264-params tff=1: tt

## verify-no-eyes: viewer and playback

Severity: quirk. Status: UI-ONLY. Builds: 21.1.1.10 confirmed.
Happens: Python cannot see the screen: there is no playback, viewer or UI input, and sound is judged only from a render.
Do: Verify with exported stills, rendered clips, ffprobe, ffmpeg decodes and measured pixels and loudness. To look at a dialog, grab Resolve's window with ffmpeg x11grab.
Evidence: sandbox sweep of 2026-10-17: seeing the result

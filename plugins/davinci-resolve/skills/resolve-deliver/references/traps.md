# Traps: deliver

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- deliver-upload-presets-publish-render: upload render presets and EnableUpload
- deliver-abr-bitrate-is-not-a-floor: libx264 -b:v on flat content versus a platform's bitrate minimum
- deliver-alimiter-true-peak-overshoot: ffmpeg alimiter true peak
- deliver-av-offset-on-platform-players: audio start of files without edit lists in platform players
- deliver-bare-aac-remux-is-not-a-platform-file: ffmpeg -c:v copy -c:a aac remux of an H.264 render
- deliver-bt470m-retag-at-ingest: transfer bt470m of a Gamma 2.2 master retagged to bt709
- deliver-captions-burn-in-safe-zone: burned-in captions and vertical safe zones
- deliver-drawtext-expands-percent-sequences: ffmpeg drawtext text with a percent sign
- deliver-edit-lists-ingest: MP4 edit lists (elst) at platform ingest
- deliver-elst-removal-flags-measured: ffmpeg mp4 flags that leave or remove edit list (elst) boxes
- deliver-eu-ai-act-art50-marking: EU AI Act Article 50 machine-readable marking
- deliver-ffmpeg-strips-provenance-tags: AIGC tag and C2PA uuid box through ffmpeg
- deliver-ffmpeg-without-nostdin-eats-the-list: ffmpeg started by Deliverer without -nostdin
- deliver-instagram-fps-floor-30: Instagram Reels minimum frame rate
- deliver-libass-srt-style-uses-384x288-grid: ffmpeg subtitles filter force_style units for an SRT
- deliver-limiter-needs-latency: ffmpeg alimiter
- deliver-limiter-overshoot-after-aac: alimiter ceiling versus the true peak of the finished AAC file
- deliver-loudness-no-platform-target: short-form loudness target (LUFS)
- deliver-loudnorm-output-192khz: ffmpeg loudnorm output rate
- deliver-map-metadata-drops-master-tags: -map_metadata -1 in the dvr-deliver --platform container recipe
- deliver-meta-ai-info-label: Instagram and Facebook AI info label
- deliver-meta-reencodes-and-api-size-cap: Meta re-encoding and Instagram API size cap
- deliver-platform-ingest-not-run: uploads of the six dvr-deliver --platform files
- deliver-priming-trim-av-offset-measured: atrim=start_sample=1024 with -use_editlist 0 +negative_cts_offsets
- deliver-subtitles-filter-input-seek-no-caption: ffmpeg -ss before -i together with the subtitles filter
- deliver-tiktok-ai-content-label: TikTok label for AI-generated content
- deliver-timeout-orphans-ffmpeg-part-file: dvr-deliver wrapper time limit and the ffmpeg child
- deliver-use-editlist-0-av-skew: ffmpeg -use_editlist 0 audio offset
- deliver-x264-default-keyint-level: libx264 default GOP length and level
- deliver-youtube-ai-disclosure-label: YouTube AI-generated content disclosure
- deliver-faint-master-stops-at-gain-cap: dvr-deliver finishing gain cap of 24 dB
- deliver-hevc-av1-delivery-not-built: HEVC or AV1 uploads from dvr-deliver --platform
- deliver-nominal-audio-bitrate-claim-fails: dvr-verify --expect audio_bitrate_kbps with the nominal rate
- deliver-output-suffix-not-checked: dvr-deliver output name without a .mp4 suffix
- deliver-rendered-master-is-quiet: rendered master loudness
- deliver-vertical-master-warns-x-and-linkedin: dvr-deliver --platform x and linkedin at 1080x1920, 30 fps

<!-- toc:end -->

## deliver-upload-presets-publish-render: upload render presets and EnableUpload

Severity: destructive. Status: UNTESTED. Guard: G5.
Happens: QuickExportRenderSettings.EnableUpload (default False) and render presets with 'Upload directly to' (YouTube, Vimeo, TikTok, Dropbox; the product page adds X) can send the finished render to an online account. The stubs add Upload Pending, Uploading and Upload Completed to the quick export status.
Do: Never set EnableUpload and never load a render preset that has an upload target; render to a local TargetDir only. The guard denies both (G5).
Evidence: stubs 21.1.1.10, read 2026-10-19: EnableUpload: 'Enable direct upload for supported web presets (default: False)'; https://www.blackmagicdesign.com/products/davinciresolve/whatsnew

## deliver-abr-bitrate-is-not-a-floor: libx264 -b:v on flat content versus a platform's bitrate minimum

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: -b:v with -maxrate is a target and a ceiling, not a floor: a flat grey 1080x1920 master delivered with a 10000 kbps target came out at 21 kbps of video (25 kbps with a 0.5 s GOP). dvr-verify has no video-bitrate rule, so such a file passes while far under the minimum a platform states.
Do: Read the stream bit_rate with ffprobe when a platform's minimum matters; real picture content is what lifts the rate. dvr-deliver only checks that the requested rate lies between the preset's floor and cap and refuses a floor above the cap.
Evidence: dvr-deliver --platform on a 3.4 s flat grey 1080x1920 30 fps master, install machine 2026-10-21: video bit_rate 20983 for facebook_reels, tiktok, x and linkedin (target 10000 kbps), 25145 for instagram_reels (0.5 s GOP); youtube_shorts (target 8000 kbps, 0.5 s GOP): video 25122 bps; its audio came out at 274556 bps against 384k asked, native aac on noise

## deliver-alimiter-true-peak-overshoot: ffmpeg alimiter true peak

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A sample-peak alimiter does not control true peak: a 12 kHz tone with samples at -2.4 dBFS and an exact peak of +1.2 dBFS passed alimiter limit=0.8913 at 48 kHz unchanged, and the default auto level (level=true) even raised it to +2.2 dBFS. Limiting at 192 kHz with level=disabled measured -0.999 dBFS exact peak.
Do: Wrap alimiter in aresample=192000 ... aresample=48000 with limit=0.8913:level=disabled:latency=1, then verify the true peak of the final file with ebur128=peak=true.
Evidence: ffmpeg 6.1.1 run on the install machine 2026-10-19, no Resolve involved: 12 kHz tone, exact peak after aresample=192000: input +1.2, plain limiter +1.2, default auto level +2.2, oversampled level=disabled -0.9994 dBFS; ebur128 agreed; https://ffmpeg.org/ffmpeg-filters.html

## deliver-av-offset-on-platform-players: audio start of files without edit lists in platform players

Severity: silent. Status: UNTESTED.
Happens: The no-edit-list recipe with the AAC priming trim puts the click of a test clip on the right picture frame in ffmpeg's decoder. How the apps, their transcoders and players treat a file with no edit list and negative cts offsets is not observed; one may add or remove the 21.33 ms again.
Do: At the first real upload per platform use a flash-and-click clip and read the offset in the platform's processed video; if it shows a delay, compare with the variant without the trim before changing the recipe.
Evidence: only ffmpeg and ffprobe 6.1.1 read the result (deliver-priming-trim-av-offset-measured); no app, browser or hardware decoder was tried

## deliver-bare-aac-remux-is-not-a-platform-file: ffmpeg -c:v copy -c:a aac remux of an H.264 render

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The remux that render-aac-not-selectable advises keeps the video packets bit for bit (equal md5) and with them the render's GOP, edit lists and box order. On an x264 H.264 and FLAC test file dvr-verify --platform instagram_reels exited 1: FAIL container (no faststart, 2 edit lists) and FAIL gop (3 s). A Resolve NVENC render was not tried.
Do: Remux only when the user wants the render's picture untouched, and run dvr-verify against the platform. For a platform file give the master to dvr-deliver, which also takes an H.264 and FLAC MP4 of the right size and rate, at the cost of a second encode.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-24, no Resolve involved: x264 1080x1920 30 fps H.264 + FLAC mp4 remuxed with -c:v copy -c:a aac -b:a 192k: video md5 equal, AAC 180 kbps, duration 3.008 s; dvr-verify on the remux --platform instagram_reels: FAIL container (moov after mdat, 2 edit lists), FAIL gop (largest gap 3 s, wanted up to 0.5 s), exit 1; dvr-deliver on the H.264 + FLAC file --platform instagram_reels: exit 0, QC ok, 8 checks (6 pass, 2 skip)

## deliver-bt470m-retag-at-ingest: transfer bt470m of a Gamma 2.2 master retagged to bt709

Severity: silent. Status: UNTESTED.
Happens: A master rendered in Rec.709 Gamma 2.2 is tagged transfer bt470m (ffmpeg's name is gamma22); every shipped platform preset asks for bt709. dvr-deliver --platform rewrites the tags with no pixel change and prints old and new tags. How an upload looks after the platform's own transcode, mostly in the shadows, is not observed.
Do: Upload one retagged file and one left at bt470m per platform and compare the shadows. Until then keep the retag notice of the delivery report and claim no colour fidelity.
Evidence: ffprobe 6.1.1, read-only on a rendered Resolve ProRes master 2026-10-21: color_space bt709, color_transfer bt470m, color_primaries bt709; dvr-deliver --platform plans the retag as metadata only (transfer bt470m -> bt709) and no ingest was run; render-colour-tags-other-output-spaces covers the master side of these tags

## deliver-captions-burn-in-safe-zone: burned-in captions and vertical safe zones

Severity: silent. Status: UNTESTED.
Happens: No Instagram organic or TikTok SRT upload was found, which leaves burned-in captions, and no platform publishes an organic safe zone. At 1080x1920 the ad zones are Meta 269 px top, 672 bottom, 65 per side and YouTube ads 288 top, 672 bottom, 48 left, 192 right; TikTok has only templates (a third party reads 240/660/120).
Do: Burn captions in (ffmpeg with libass for styled text) inside the universal zone of platform-specs.json, 288 px from the top, 672 from the bottom, 120 on the left and 300 on the right at 1080x1920, and treat it as low confidence.
Evidence: https://www.facebook.com/business/ads-guide/update/video/instagram-reels; https://support.google.com/google-ads/answer/13547298; https://adchecklab.com/articles/tiktok-safe-zone-dimensions-2026; universal zone of data/platform-specs.json read 2026-10-24: right 300 px comes from tiktok_ads_third_party.right_below_y840 (S14, confidence l); this entry said 192 before

## deliver-drawtext-expands-percent-sequences: ffmpeg drawtext text with a percent sign

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: drawtext expands %{...} in its text by default: text %{n} draws the frame number, and 'a %{bogus} b' only logs '%{bogus} is not known' with exit status 0 and a different text. A project or file name with % in a burned-in title comes out altered and nothing fails. expansion=none draws the text as typed.
Do: Pass expansion=none for any text the tool did not write itself, escape the text at both levels (filter option, then filter graph) and test with a name holding %{n}, a quote, colon, comma and brackets.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: drawtext=fontfile=DejaVuSans.ttf:text=a %{bogus} b : stderr '%{bogus} is not known', exit status 0; text=%{n}, 320x90 black frame, fontsize 40: ink 20 px wide (the digit 0) by default, 107 px wide with expansion=none (the literal characters); dvr-testmedia sheet labels carry file names such as '100% %{n} \ x=y.mp4' drawn with expansion=none; a real-render test compares the pictures of %{n} with and without it (the checksums differ)

## deliver-edit-lists-ingest: MP4 edit lists (elst) at platform ingest

Severity: silent. Status: UNTESTED.
Happens: Instagram's Graph API asks for no edit lists and moov first, Meta ads exclude videos with edit lists or special boxes, and YouTube's partner spec warns that such video might not be processed correctly. A file finished with +faststart and -write_tmcd 0 still carries elst boxes in both tracks; app tolerance is unverified.
Do: Try -movflags +faststart+negative_cts_offsets -use_editlist 0 with the audio compensation of deliver-use-editlist-0-av-skew, and check the result with ffprobe -v trace for elst and tmcd boxes.
Evidence: https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media; https://www.facebook.com/business/ads-guide/update/video/instagram-reels; https://support.google.com/youtube/answer/1722171

## deliver-elst-removal-flags-measured: ffmpeg mp4 flags that leave or remove edit list (elst) boxes

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: ffmpeg writes two elst boxes into an mp4 of libx264 and AAC. +faststart, -bf 0 and -write_tmcd 0 leave both; only -use_editlist 0 removes them, with or without +negative_cts_offsets. +faststart puts moov before mdat, otherwise moov comes last. Audio offset and platform acceptance are not measured here.
Do: Add -use_editlist 0 when a platform asks for no edit lists, with +negative_cts_offsets if B-frames stay on, and count the boxes with ffprobe -v trace. Read the audio offset in deliver-use-editlist-0-av-skew.
Evidence: ffmpeg and ffprobe 6.1.1 run on the install machine 2026-10-19, no Resolve involved: 3 s libx264 + aac mp4, 128x72, 30 fps, -g 60 -sc_threshold 0; boxes counted with ffprobe -v trace F 2>&1 | grep -c "type:'elst'"; elst count 2 with no movflags, with +faststart, with +faststart -bf 0 and with +faststart -write_tmcd 0; elst count 0 with +faststart -use_editlist 0, with +faststart+negative_cts_offsets -use_editlist 0 and with +faststart -bf 0 -use_editlist 0; top-level boxes from the parent:'root' lines: no movflags ftyp free mdat moov; +faststart ftyp moov free mdat

## deliver-eu-ai-act-art50-marking: EU AI Act Article 50 machine-readable marking

Severity: silent. Status: UNTESTED.
Happens: Article 50 of the EU AI Act applies from 2 August 2026: providers must mark synthetic audio and video machine-readably and deployers must label deepfakes. The Commission page lists a marking grace period until December 2026 for generative systems placed on the market before that date. Whether a pipeline serving third parties counts as a provider is unverified.
Do: Mark delivered AI video machine-readably, record the mark in the delivery manifest, and treat the provider question as an open legal matter; this is not legal advice.
Evidence: https://digital-strategy.ec.europa.eu/en/factpages/quick-facts-transparency-rules-ai-systems (application date and grace period read 2026-10-19); https://digital-strategy.ec.europa.eu/en/policies/code-practice-ai-generated-content

## deliver-ffmpeg-strips-provenance-tags: AIGC tag and C2PA uuid box through ffmpeg

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Measured for the AIGC container tag: ffmpeg 6.1.1 drops a free-form mp4 tag on -c copy, on a re-encode and with -map_metadata 0; with -movflags +use_metadata_tags the same tag survives all of these. The C2PA uuid box and Resolve's own pass-through of an input tag are not tested.
Do: Finish every ffmpeg step that touches a labelled file with -movflags +use_metadata_tags and read the tag back with ffprobe -show_entries format_tags; apply C2PA after the last encode.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: dvr-testmedia clip aigc-tag made an mp4 whose format_tags hold TAG:AIGC={"Label":"1",...}; ffmpeg -i tagged.mp4 -c copy out.mp4: no AIGC in format_tags; re-encode libx264 + aac without the flag: gone; -c copy -map_metadata 0: gone; the same -c copy remux and the same re-encode with -movflags +use_metadata_tags: TAG:AIGC present with the identical JSON value; not reproduced: a C2PA uuid box (no C2PA tool installed) and a Resolve render of a tagged input

## deliver-ffmpeg-without-nostdin-eats-the-list: ffmpeg started by Deliverer without -nostdin

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: ffmpeg reads standard input unless given -nostdin. In a shell loop over a list the first character of every following line is eaten (two becomes wo); it also reads keys from a terminal (documented, not run here). Since 2026-10-21 the three Deliverer calls (measure_loudness, encode, grab_cover) pass -nostdin, and dvr-verify closes stdin for its own calls.
Do: Give every new ffmpeg call -nostdin, or run it with stdin from /dev/null; a loop over files in a shell needs it most.
Evidence: bash loop over four lines (one two three four) running ffmpeg -v error -i video_only.mp4 -f null - prints visited one, wo, hree, our; the same loop with -nostdin visits all four names (ffmpeg 6.1.1, 2026-10-21); src/dvrkit/deliver_run.py (deliver.py until 2026-10-24), since 2026-10-21: measure_loudness, encode and grab_cover start ffmpeg with -nostdin; dvrkit.commands.run_with_closed_stdin passes stdin=DEVNULL

## deliver-instagram-fps-floor-30: Instagram Reels minimum frame rate

Severity: silent. Status: UNTESTED.
Happens: Instagram help states a minimum frame rate of 30 FPS while its Graph API accepts 23-60. Facebook accepts 24-60, TikTok 23-60, X web help allows at most 40 fps and LinkedIn ads say 'less than 30'. Read literally, 24 and 29.97 fps miss the Instagram floor; exactly 30 CFR passes all but LinkedIn's wording.
Do: When Instagram is a target, deliver exactly 30 fps constant frame rate even for 24 fps generator material, converting with frameBlend or opticalFlow.
Evidence: https://help.instagram.com/1038071743007909; https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media; https://www.linkedin.com/help/linkedin/answer/a424737

## deliver-libass-srt-style-uses-384x288-grid: ffmpeg subtitles filter force_style units for an SRT

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: For an SRT file the subtitles filter reads MarginV, MarginL, MarginR and FontSize in a 384 x 288 script grid, not in picture pixels: at 1080x1920 a vertical unit is 6.667 px and a horizontal unit 2.8125 px. With MarginV=103, MarginL=44, MarginR=108 the text box ended at y 1235 and centred near x 450.
Do: Convert safe-zone margins to grid units (pixels divided by 1920/288 vertically and by 1080/384 horizontally, rounded up) before setting force_style, then measure the text box on a frame against the plain master.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-24, no Resolve involved: subtitles=f=captions.srt:force_style='Alignment=2,MarginV=103,MarginL=44,MarginR=108,FontSize=8,Outline=0.5' on a 1080x1920 master; difference box against the plain frame: frame 24 x 224-678, y 1185-1226; frame 60 x 138-759, y 1185-1235; box centre 448-451, the middle of the margins (x 124 to 776)

## deliver-limiter-needs-latency: ffmpeg alimiter

Severity: silent. Status: SOLVED. Builds: 21.1.1.10 confirmed.
Happens: With alimiter attack=5 at 48 kHz the sound ran 239 samples (5 ms) late against the picture and lost its last 239 samples until latency=1 was added; single-sample clicks and a cross-correlation on a real file showed it.
Do: Use volume=<gain>dB,alimiter=limit=0.7943:attack=5:release=50:level=disabled:latency=1.
Evidence: sandbox sweep of 2026-10-17: render and deliver

## deliver-limiter-overshoot-after-aac: alimiter ceiling versus the true peak of the finished AAC file

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The oversampled limiter holds a synthetic inter-sample tone at its ceiling, but on three rendered Resolve masters the AAC encode added 0.0 to 0.2 dB to the limiter output and the limiter itself ended up to 0.3 dB over its ceiling on a loud one. A ceiling equal to a -1.0 dBTP cap left the finished file at -0.2 dBTP on one master.
Do: Set the limiter ceiling 1 dB under the platform's true-peak cap (dvr-deliver --platform does: cap -1.0 gives ceiling -2.0) and read the true peak of the finished AAC file with ebur128=peak=true, not the filter output.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: 12 kHz tone, amplitude 0.9, phase PI/4, ebur128 peak=true: no filter -0.3 dBTP, plain alimiter at 48 kHz limit 0.7943 -0.3, aresample=192000 chain -2.0; three rendered Resolve masters read-only, 30 s excerpts, gain to -14 LUFS, oversampled limiter at ceiling -2.0, true peak before then after AAC 192k: -2.0 then -1.8; -2.0 then -2.0; -1.7 then -1.5 dBTP; same masters at ceiling -1.0: -1.0 then -0.8; -1.2 then -1.2; -0.7 then -0.2 dBTP, so two of three finished files sit above a -1.0 cap; plain 48 kHz limiter at ceiling -2.0 gave -1.6, -2.0, -1.6 after AAC; extends deliver-alimiter-true-peak-overshoot, which measured the tone only

## deliver-loudness-no-platform-target: short-form loudness target (LUFS)

Severity: silent. Status: UNTESTED.
Happens: No platform states a short-form LUFS target; YouTube documents only 'Stable volume', on by default for viewers. -14 LUFS is a third-party social convention, louder than EBU R 128 s1 (short-term max -18, true peak -1 dBTP) and AES TD1004 (-20 to -16 LUFS, peak at most -1 dBTP).
Do: Cite -14 LUFS and -1 dBTP as a convention, not a platform rule, record the chosen target in the delivery manifest and measure the final file against it.
Evidence: https://tech.ebu.ch/docs/r/r128s1.pdf; https://aes.org/wp-content/uploads/2024/01/AESTD1004_1_15_10.pdf

## deliver-loudnorm-output-192khz: ffmpeg loudnorm output rate

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: loudnorm outputs 192 kHz audio unless -ar is given (reproduced: a plain single pass wrote 192000 Hz). Its two-pass linear mode reverts to dynamic when the measured true peak plus gain would pass the target TP or the target LRA is below the source LRA, per the ffmpeg docs.
Do: Add -ar 48000 after loudnorm; for clips of 60 s or less prefer a measured static gain plus a limiter, which is more predictable.
Evidence: ffmpeg 6.1.1 run on the install machine 2026-10-19, no Resolve involved: loudnorm on a sine wave wrote 192000 Hz, and 48000 Hz with -ar 48000; https://ffmpeg.org/ffmpeg-filters.html

## deliver-map-metadata-drops-master-tags: -map_metadata -1 in the dvr-deliver --platform container recipe

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: The platform container recipe uses -map_metadata -1 to keep the metadata minimal, which also drops every tag of the master: an AIGC provenance label and a title were gone from the output. The plain delivery keeps the title and drops AIGC. A copy remux with +use_metadata_tags puts the label back.
Do: If a label must reach the platform file, copy-remux the finished file (-map 0 -c copy, +use_metadata_tags, -metadata AIGC=<value read from the master>) and read the tag back with ffprobe -show_entries format_tags. Resolve passing such a label is untested.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-21, no Resolve involved: 64x36 mp4 made with -metadata AIGC={Label:1} -metadata title=master_title -movflags +use_metadata_tags shows both tags in format_tags; -c copy -map_metadata -1 -map_chapters -1 -movflags +faststart+negative_cts_offsets -use_editlist 0 -write_tmcd 0 leaves brand tags and encoder only; adding +use_metadata_tags changes nothing; the same -c copy with +use_metadata_tags and no -map_metadata -1 keeps AIGC and title; deliver-ffmpeg-strips-provenance-tags has the same tag on the default recipe; 2026-10-24, master with title and AIGC: plain dvr-deliver kept title and dropped AIGC, --platform instagram_reels dropped both; the copy remux restored AIGC, dvr-verify exited 0, picture and sound packet md5 unchanged

## deliver-meta-ai-info-label: Instagram and Facebook AI info label

Severity: silent. Status: UNTESTED.
Happens: Meta's 2024-02-06 post says people must use its disclosure and label tool for organic posts with photorealistic video or realistic-sounding audio that was digitally created or altered, and that penalties may apply; it names the AI generated information of the C2PA and IPTC standards. The label reads AI info. The Instagram help article on the control was not found.
Do: Tell the user to use the disclosure control of the upload flow for realistic AI video, and that C2PA or IPTC data in the file can trigger the label by itself; where the control sits in the app is unverified.
Evidence: https://about.fb.com/news/2024/02/labeling-ai-generated-images-on-facebook-instagram-and-threads/ (read 2026-10-24, dated 2024-02-06); https://transparency.meta.com/governance/tracking-impact/labeling-ai-content/ (read 2026-10-24, updated 2025-02-19): the label reads AI Info; https://about.fb.com/news/2024/04/metas-approach-to-labeling-ai-generated-content-and-manipulated-media/ (read 2026-10-24, 2024-04-05): AI info replaced Made with AI; no Instagram help-centre article on labelling AI content was found on 2026-10-24; help.instagram.com/407718162047721 is about Threads

## deliver-meta-reencodes-and-api-size-cap: Meta re-encoding and Instagram API size cap

Severity: silent. Status: UNTESTED.
Happens: Meta re-encodes every upload into several renditions (hardware AVC at upload, software AVC, VP9 and AV1 later by projected watch time). The Instagram Graph API caps Reels at 300 MB, which is 235 s at 10.2 Mbps, and the Instagram app has an 'Upload at highest quality' option.
Do: Do not expect uploaded bytes to be served unchanged; check the file size against the 300 MB cap before an API upload and use 'Upload at highest quality' when uploading in the app.
Evidence: https://engineering.fb.com/2023/02/21/video-engineering/av1-codec-facebook-instagram-reels/; https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media; https://help.instagram.com/1038071743007909

## deliver-platform-ingest-not-run: uploads of the six dvr-deliver --platform files

Severity: silent. Status: UNTESTED.
Happens: The gate checks the six presets against the numbers of the platform pages, but no file was uploaded: acceptance, the platform's re-encode, its loudness handling and the picture and sound a viewer gets are not observed.
Do: Upload one short delivery per platform from a throwaway account and compare the platform's processed file or player with the master for picture, loudness and A/V sync; record each result as its own build note.
Evidence: install machine, no Resolve, no network: on 2026-10-21 x and linkedin failed video, on 2026-10-30 all six presets pass, x and linkedin with a video warning (deliver-vertical-master-warns-x-and-linkedin); nothing was uploaded

## deliver-priming-trim-av-offset-measured: atrim=start_sample=1024 with -use_editlist 0 +negative_cts_offsets

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Without edit lists the AAC priming (1024 samples) shows as 21.33 ms of late audio: in a flash-and-click clip the click moves from sample 24000 to 25024 and the audio runs 2.021333 s against 2.000000 s of video. atrim=start_sample=1024,asetpts=PTS-STARTPTS puts the click back and both streams at 2.000000 s. First packets start at pts 0.0 either way, so packet times hide the skew.
Do: Keep the trim in the no-edit-list recipe and judge sync by the click position in the decoded audio, not by stream start times; the AV-sync check of dvr-verify compares durations within one frame and passes 21 ms. Players are untested (deliver-av-offset-on-platform-players).
Evidence: ffmpeg and ffprobe 6.1.1 on the install machine 2026-10-21, no Resolve involved: 64x36 clip, 30 fps, 2 s, click at sample 24000 (500.0 ms) of 48 kHz audio; flags -movflags +faststart+negative_cts_offsets -use_editlist 0 -write_tmcd 0; with the trim: click at sample 24000 (offset 0.0 ms), video and audio duration 2.000000 s; without it: click at sample 25024 (521.33 ms, +21.33 ms), audio 2.021333 s, video 2.000000 s; first packet pts is 0.0 for video and audio in both variants and both have 0 elst boxes; ffmpeg's default recipe (edit lists on, -bf 2) starts the first audio packet at pts -0.021333 instead; src/dvrkit/verify_checks.py _sync_rule passes a duration gap of at most one frame (33.3 ms at 30 fps); the untrimmed gap is 21.3 ms; reproduces the 21.4 ms of deliver-use-editlist-0-av-skew (21.33 ms here) and its fix: that entry can take these lines and move to WORKAROUND

## deliver-subtitles-filter-input-seek-no-caption: ffmpeg -ss before -i together with the subtitles filter

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A frame taken with -ss before -i and a subtitles filter shows no caption even inside a cue: at 0.8 s of a cue that runs 0.3 s to 1.4 s the frame equals the plain one. With -ss after -i the caption is drawn. A position check on the first kind of frame passes with no text on it.
Do: Take the frame after the filter, with -vf select='eq(n,N)' and -fps_mode passthrough, or put -ss after -i, and compare it with the same frame of the plain master.
Evidence: ffmpeg 6.1.1 on the install machine 2026-10-24, no Resolve involved: -ss 0.8 -i master.mov -vf subtitles=... -frames:v 1 gave an empty difference box against the plain frame; -i master.mov -ss 0.8 gave the box x 224-678, y 1185-1226

## deliver-tiktok-ai-content-label: TikTok label for AI-generated content

Severity: silent. Status: UNTESTED.
Happens: TikTok's community guidelines (released 2026-08-25, effective 2026-09-24) require creators to label AI-generated or significantly edited content showing realistic scenes or people; unlabeled content may be removed, restricted or labeled by TikTok. It labels AI content from other platforms when the file carries C2PA Content Credentials. The creator setting was not read.
Do: Tell the user to set TikTok's AI-generated content label in the upload screen for realistic AI video, and to decide on purpose whether C2PA Content Credentials stay in the file; the setting name is unverified.
Evidence: https://www.tiktok.com/community-guidelines/en/integrity-authenticity (read 2026-10-24; released 2026-08-25, effective 2026-09-24); https://newsroom.tiktok.com/more-ways-to-spot-shape-and-understand-ai-content (read 2026-10-24, dated 2025-11-19); https://newsroom.tiktok.com/en-us/partnering-with-our-industry-to-advance-ai-transparency-and-literacy (read 2026-10-24, dated 2024-05-09); TikTok help-centre article on AI-generated content: body did not load on 2026-10-24, so the setting name under 'More options' rests on a web-search summary only

## deliver-timeout-orphans-ffmpeg-part-file: dvr-deliver wrapper time limit and the ffmpeg child

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: When the wrapper limit (DVR_DELIVER_TIMEOUT, default 6000 s) ends dvr-deliver the exit status is 124 with 'no result within N s', but the ffmpeg child is not stopped: it finished writing its .part file after the exit and the final name was never created. The cover PNG may already exist.
Do: After exit 124 look for an ffmpeg process whose command line ends in .part, tell the user about the .part file and the cover PNG, do not delete either unasked, and start the next run under a new output name with a longer DVR_DELIVER_TIMEOUT.
Evidence: dvr-deliver with DVR_DELIVER_TIMEOUT=1 on a 3 s master, install machine 2026-10-21, no Resolve involved: exit 124, stderr 'dvr-deliver: no result within 1 s'; the .part file grew from 524,340 to 2,464,940 bytes after the exit; repeated 2026-10-24 with --platform instagram_reels: exit 124, the .part file grew from 786,484 to 2,466,841 bytes within 2 s and the final name was never created; repeated 2026-10-24 after the change of that day, which grabs the cover before the encode: exit 124 at 1 s, the cover PNG (244,514 bytes) existed, the .part file grew from 262,196 to 2,476,321 bytes within 6 s

## deliver-use-editlist-0-av-skew: ffmpeg -use_editlist 0 audio offset

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: A research agent measured that -use_editlist 0 alone skews audio by 112 ms with B-frames (12 ms with -bf 0). With +negative_cts_offsets added, B-frames survive but audio lands 21.4 ms late (AAC priming, 1024 samples); atrim=start_sample=1024,asetpts=PTS-STARTPTS gives 0.0 ms. The 21 ms and the fix were reproduced here; the 112 ms and 12 ms were not.
Do: When edit lists are removed, append atrim=start_sample=1024,asetpts=PTS-STARTPTS to the audio chain (dvr-deliver --platform does, PRIMING_TRIM in deliver_args.py) and judge sync by a flash-and-click test. Real platform ingest is untested.
Evidence: web research 2026-10-18: delivery specs and ffmpeg finishing (agent flash-and-click test: 112 ms, 12 ms, 21.4 ms, 0.0 ms); reproduced 2026-10-21 with ffmpeg 6.1.1, no Resolve involved: 21.33 ms late without the trim, 0.0 ms with it (deliver-priming-trim-av-offset-measured)

## deliver-x264-default-keyint-level: libx264 default GOP length and level

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: libx264 defaults to keyint 250 (8.3 s at 30 fps), and -preset slow at 1080x1920 gives ref=5 and level 5.0 (reproduced). Instagram help and YouTube ask for a closed GOP of half the frame rate and Facebook for 2-5 s, per their pages (not re-checked); no platform states a level. -level:v 4.2 caps refs at 4 and x264 clamps -keyint_min to half of -g plus one.
Do: At 30 fps use -g 60 -sc_threshold 0 for a fixed closed 2 s GOP (shorter for strict Instagram or YouTube) and -level:v 4.2, then check keyframe gap and level with ffprobe.
Evidence: ffmpeg 6.1.1 run on the install machine 2026-10-19, no Resolve involved: preset slow 1080x1920 gave keyint=250, ref=5, level 50; with -level:v 4.2 -g 60 -sc_threshold 0 it gave ref=4, level 42, keyint=60 and keyint_min clamped to 31; https://help.instagram.com/1038071743007909; https://support.google.com/youtube/answer/1722171; https://www.facebook.com/business/help/1197310377458196

## deliver-youtube-ai-disclosure-label: YouTube AI-generated content disclosure

Severity: silent. Status: UNTESTED.
Happens: YouTube requires creators to disclose realistic AI-generated or altered content (Studio, Attributes, 'AI use'). Labels YouTube adds automatically for its own tools or for C2PA metadata cannot be adjusted, and repeat offenders risk removal or Partner Program suspension.
Do: Set the AI use disclosure on realistic AI video before publishing, and decide on purpose whether C2PA metadata stays in the file, since the resulting automatic label cannot be changed.
Evidence: https://support.google.com/youtube/answer/14328491

## deliver-faint-master-stops-at-gain-cap: dvr-deliver finishing gain cap of 24 dB

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The finishing gain stops at 24 dB (12 dB before). A master that needs more is delivered at the cap, the QC prints a PROBLEM and the exit status is 1; a silent master stays silent (-70.0 LUFS). A gain above 12 dB lifts the noise floor as much, and the finish line says so. A -28 LUFS master (+14 dB) landed within 1 LU of -14 LUFS, true peak held.
Do: For a master that stays off the target at the cap, or that needed a gain above 12 dB, raise the mix in the timeline and render the master again instead of delivering again; quote the PROBLEM or noise-floor line and keep the file.
Evidence: dvr-deliver on a 3 s ProRes master at -27.7 LUFS, install machine 2026-10-21, cap then 12 dB, no Resolve involved: 'finish stops at +12.00 dB after 1 pass(es), 1.7 LU from the -14.0 LUFS target', delivered -15.7 LUFS, exit 1; a silent master: delivered at -70.0 LUFS, true peak -inf, the same PROBLEM, exit 1; a -4.8 LUFS master: gain -9.20 dB, delivered -14.0 LUFS, exit 0; cap raised to 24 dB, real ffmpeg on a 2 s master of -28.0 LUFS, 2026-11-06: gain above 12 dB, QC clean, delivered within 1 LU of -14 LUFS, true peak at most -1 dBTP

## deliver-hevc-av1-delivery-not-built: HEVC or AV1 uploads from dvr-deliver --platform

Severity: quirk. Status: UNTESTED.
Happens: dvr-deliver --platform delivers H.264 High only, which all six presets accept (instagram_reels, facebook_reels and tiktok also list hevc, facebook_reels vp9 and av1). An HEVC or AV1 delivery is not built, and the closed-GOP reader of dvr-verify cannot verify a non-x264 file (confirmed 2026-11-19 on libx265 and libsvtav1 clips: the gate reports the closed GOP as unverifiable, a warning, for both).
Do: Stay on H.264 until a platform needs more. For HEVC extend the recipe and the gate's GOP reading together and test on libx265 clips (see verify-x265-open-gop-words-in-sei).
Evidence: data/platform-specs.json video_codecs rows read 2026-10-21: instagram_reels hevc and h264 on one page, h264 on another; facebook_reels h264, hevc, vp9, av1; tiktok h264, hevc, vp8, vp9; youtube_shorts h264; linkedin h264, vp8; x none

## deliver-nominal-audio-bitrate-claim-fails: dvr-verify --expect audio_bitrate_kbps with the nominal rate

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A claim of the nominal AAC rate was CONTRADICTED on files made with -b:a 192k: 183 kbps on a 3 s file and 197.9 kbps on a 60 s file, both outside the 2 percent tolerance, so dvr-verify exited 1 although its audio check passed; a youtube_shorts file asked for 384k measured 300.3 kbps.
Do: Claim a rate with the tolerance in mind, or read the stream bit_rate with ffprobe and say what the encoder produced; never report a nominal -b:a value as measured.
Evidence: dvr-verify out/rel_instagram_reels.mp4 --platform instagram_reels --expect audio_bitrate_kbps=192 on a 3 s delivery, install machine 2026-10-24: CONTRADICTED, measured 183 (tolerance 2 percent), exit 1; the audio check passed at 183 kbps; dvr-verify on 60 s deliveries of a tonal test master, install machine 2026-10-24: instagram_reels claim 192 CONTRADICTED, measured 197.9; youtube_shorts claim 384 CONTRADICTED, measured 300.3; exit 1 both

## deliver-output-suffix-not-checked: dvr-deliver output name without a .mp4 suffix

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: dvr-deliver does not check the suffix of the output: a name ending in .mov and a name with no suffix were both accepted with exit 0 and hold MP4 data (major brand isom, encoded with -f mp4), so the name misstates the container.
Do: Give every delivery a .mp4 name and read the container with ffprobe -show_entries format_tags=major_brand before handing the file over.
Evidence: dvr-deliver on a 3 s master to out_suffix.mov and to out_nosuffix, install machine 2026-10-24, no Resolve involved: exit 0 for both, ffprobe major_brand isom for both

## deliver-rendered-master-is-quiet: rendered master loudness

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The masters Resolve rendered were quiet by design (-19.3 and -18.6 LUFS in the test).
Do: Measure loudness per master and apply the gain in the finishing step, not a fixed number.
Evidence: sandbox sweep of 2026-10-17: render and deliver

## deliver-vertical-master-warns-x-and-linkedin: dvr-deliver --platform x and linkedin at 1080x1920, 30 fps

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: The strictest merged rows bound X at 1280x1024 (1024x1280 when vertical) and LinkedIn at 10 to under 30 fps, so the 1080x1920, 30 fps master is outside both. Both rows are flagged warn-only in the data because another row of the same page or a second page accepts the file: the video check reports a WARN, the exit status is 0 and the file stays.
Do: Quote the warn line with its source ids and offer a second file (720x1280 for X, 29.97 fps for LinkedIn) before relying on these two presets; dvr-verify --strict still fails both. Correct a row only when its page says something else.
Evidence: dvr-deliver --platform on a 1080x1920 30 fps grey master, ffmpeg 6.1.1, install machine 2026-10-30, no Resolve: instagram_reels, facebook_reels, tiktok and youtube_shorts pass all eight checks without a warning; x and linkedin exit 0 with outcome ok and one warn on video: code size_max (sources S21, S22) for x, code fps (sources S23, S24) for linkedin; on 2026-10-21, before the rows were flagged, the same run failed both with exit 1; The X API best-practices page (S22), the LinkedIn ads page (S23) and the company-video page (S24) were read again on 2026-10-30 and match their rows; the X help page (S21) answered 403 and was not read; data/platform-specs.json x.size_max[S22] (1280x1024, confidence l) and linkedin.fps_range[S23] (below 30, confidence h) carry warn_only: true and a note that names the page which contradicts them

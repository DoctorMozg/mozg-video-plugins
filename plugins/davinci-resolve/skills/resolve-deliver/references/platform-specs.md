# Platform delivery specs

Generated from `data/platform-specs.json` by `scripts/render_platform_specs.py`. Edit the data, not this file.

- Verified on 2026-10-19.
- Re-verify rows older than 90 days.
- Where sources disagree every row stays, and the strictest reading is the safe one.
- A source marked (evidence: report) could not be read again; its value is kept from the desk research and needs a re-check by hand.
- Conf.: h = platform or standard document, m = one reputable source, l = third party or convention.
- A gate field with no row is UNVERIFIED for that platform; it is never guessed.

<!-- toc:start -->

## Contents

- Platform files
- Master recipe
- Safe zones
- QA gate
- Sources

<!-- toc:end -->

## Platform files

One file per platform, with its rows and the safe-zone rows that cover it. This file holds the rest.

- `platform-instagram_reels.md`
- `platform-facebook_reels.md`
- `platform-tiktok.md`
- `platform-youtube_shorts.md`
- `platform-x.md`
- `platform-linkedin.md`

## Master recipe

| Field                             | Value             | Source                 | Conf. |
| --------------------------------- | ----------------- | ---------------------- | ----- |
| container_formats                 | `mp4`             | S15                    | m     |
| moov_first                        | `yes`             | S15                    | m     |
| edit_lists_allowed                | `no`              | S15                    | m     |
| extra_tracks_allowed              | `no`              | S4                     | m     |
| video_codecs                      | `h264`            | S15                    | m     |
| video_profile                     | `high`            | S15                    | m     |
| level_max                         | `4.2`             | S34                    | l     |
| pix_fmt                           | `yuv420p`         | S3                     | h     |
| chroma_subsampling                | `4:2:0`           | S15                    | m     |
| scan_type                         | `progressive`     | S15                    | m     |
| pixel_aspect_ratio                | `1:1`             | S22                    | h     |
| frame_rate_mode                   | `constant`        | S7                     | h     |
| closed_gop                        | `yes`             | S15                    | m     |
| keyframe_gap_s                    | `2 s`             | S6                     | h     |
| fps_range                         | `30 to 30 fps`    | S22                    | h     |
| size                              | `1080x1920 px`    | S7                     | h     |
| aspect_ratio_range                | `9:16 to 9:16`    | S3                     | h     |
| audio_codecs                      | `aac`             | S6                     | h     |
| audio_profile                     | `lc`              | S6                     | h     |
| audio_sample_rates                | `48000 Hz`        | S15                    | m     |
| audio_channels                    | `2`               | S6                     | h     |
| audio_bitrate_min                 | `128 kbps`        | S6                     | h     |
| audio_bitrate_recommended         | `192 kbps`        | S6                     | h     |
| color_range                       | `tv`              | S15                    | m     |
| color_primaries                   | `bt709`           | S15                    | m     |
| color_matrix                      | `bt709`           | S15                    | m     |
| color_transfer                    | `bt709`           | S15                    | m     |
| loudness_target_lufs              | `-14 LUFS`        | S33                    | l     |
| loudness_tolerance_lu             | `1 LU`            | S30                    | m     |
| true_peak_max_dbtp                | `-1 dBTP`         | S25                    | h     |
| true_peak_max_dbtp                | `-1 dBTP`         | S27                    | h     |
| loudness_ref_target_lufs          | `-23 LUFS`        | S25                    | h     |
| loudness_ref_target_lufs          | `-23 LUFS`        | S26                    | h     |
| loudness_ref_short_term_max_lufs  | `-18 LUFS`        | S25                    | h     |
| loudness_ref_streaming_range_lufs | `-20 to -16 LUFS` | S26                    | h     |
| loudness_ref_streaming_range_lufs | `-20 to -16 LUFS` | S27                    | h     |
| loudness_ref_speech_lufs          | `-18 LUFS`        | S28 (evidence: report) | m     |
| loudness_ref_music_lufs           | `-16 LUFS`        | S28 (evidence: report) | m     |

Notes:

- `container_formats[S15]`: Recipe choice: one container that every platform takes. Recommended-settings page, aimed at partners who use Content Manager.
- `moov_first[S15]`: Recipe choice: fast start. Recommended-settings page, aimed at partners who use Content Manager.
- `edit_lists_allowed[S15]`: Recipe choice: no edit lists, as the Instagram API and Meta ads also ask. Recommended-settings page, aimed at partners who use Content Manager.
- `extra_tracks_allowed[S4]`: Recipe choice: no timecode or data track, exactly two streams. The page names special boxes without listing them.
- `video_codecs[S15]`: Recipe choice: H.264 is the one codec every platform lists. Recommended-settings page, aimed at partners who use Content Manager.
- `video_profile[S15]`: Recipe choice: High profile. Recommended-settings page, aimed at partners who use Content Manager.
- `level_max[S34]`: Recipe choice: no platform page states a level; the table shows level 4.2 holds 1080x1920 at 60 fps (8160 macroblocks per frame, 489600 per second). That decoders stop at 4.2 is recalled, not sourced.
- `pix_fmt[S3]`: Recipe choice: 8-bit 4:2:0 is yuv420p in ffprobe.
- `chroma_subsampling[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `scan_type[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `frame_rate_mode[S7]`: Recipe choice: constant frame rate.
- `closed_gop[S15]`: Recipe choice: closed GOP. Recommended-settings page, aimed at partners who use Content Manager.
- `keyframe_gap_s[S6]`: Recipe choice: 2 s, the low end of Facebook's range. Instagram and YouTube ask for half the frame rate (0.5 s), see their rows.
- `fps_range[S22]`: Recipe choice: constant 30 fps; it passes every platform range except LinkedIn ads, whose wording is less than 30.
- `size[S7]`: Recipe choice: 1080x1920, the recommended Facebook size.
- `aspect_ratio_range[S3]`: Recipe choice: exactly 9:16.
- `audio_codecs[S6]`: Recipe choice: AAC.
- `audio_profile[S6]`: Recipe choice: AAC Low Complexity.
- `audio_sample_rates[S15]`: Recipe choice: 48 kHz. Recommended-settings page, aimed at partners who use Content Manager.
- `audio_channels[S6]`: Recipe choice: stereo.
- `audio_bitrate_min[S6]`: The highest audio floor any platform row states.
- `audio_bitrate_recommended[S6]`: Recipe choice: 192 kbps clears every floor of 128 kbps or more.
- `color_range[S15]`: Recipe choice: limited range. Recommended-settings page, aimed at partners who use Content Manager.
- `color_primaries[S15]`: Recipe choice: Rec.709 tags on all four fields. Recommended-settings page, aimed at partners who use Content Manager.
- `color_matrix[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `color_transfer[S15]`: Recipe choice: bt709, not the bt470m of a Gamma 2.2 export. Recommended-settings page, aimed at partners who use Content Manager.
- `loudness_target_lufs[S33]`: A social-media convention, not a platform statement: no platform page gives a short-form target, and -14 is louder than every standard below.
- `loudness_tolerance_lu[S30]`: Recipe choice: within 1 LU of the target. The quote is the EBU tolerance for programmes that cannot reach their target exactly.
- `true_peak_max_dbtp[S25]`: No platform states a ceiling; EBU R 128 s1 gives -1 dBTP for short-form programmes and AES TD1004 agrees.
- `true_peak_max_dbtp[S27]`: No platform states a ceiling; AES TD1004 gives -1 dB TP and EBU R 128 s1 agrees.
- `loudness_ref_target_lufs[S25]`: EBU R 128 s1, short-form content.
- `loudness_ref_target_lufs[S26]`: EBU R 128 s2, streamed programmes.
- `loudness_ref_short_term_max_lufs[S25]`: EBU R 128 s1, short-form content.
- `loudness_ref_streaming_range_lufs[S26]`: EBU R 128 s2, interim value for streaming.
- `loudness_ref_streaming_range_lufs[S27]`: AES TD1004, recommended range for streaming targets.
- `loudness_ref_speech_lufs[S28]`: AES TD1008, speech-led programmes; the desk research itself had only a search summary of it.
- `loudness_ref_music_lufs[S28]`: AES TD1008, music-led programmes; the desk research itself had only a search summary of it.

## Safe zones

Keep-out margins in pixels at 1080x1920. A zone covers the platforms listed under it.

- `meta_reels_ads`: instagram_reels, facebook_reels
- `tiktok_ads_third_party`: tiktok
- `youtube_shorts_ads`: youtube_shorts

No page states a zone for: x, linkedin.

Universal zone, the widest margin on each side over every zone above (the disclaimer margin is left out): top 288, bottom 672, left 120, right 300 px; confidence l.

## QA gate

Each check names the fields it compares. A field with no row for a platform is UNVERIFIED for that platform.

| Check     | Rule                                                                                                                                | Fields                                                                                                                                                   |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| container | mp4 with moov before mdat, no edit list, no timecode or data track, exactly two streams.                                            | container_formats, moov_first, edit_lists_allowed, extra_tracks_allowed                                                                                  |
| video     | H.264 High yuv420p, progressive, square pixels, constant frame rate, 1080x1920, level at most 4.2.                                  | video_codecs, video_profile, pix_fmt, scan_type, pixel_aspect_ratio, frame_rate_mode, level_max, fps_range, size, size_min, size_max, aspect_ratio_range |
| gop       | Closed GOP; the largest keyframe gap stays within the platform limit (2.0 s for the master, 0.5 s for strict Instagram or YouTube). | closed_gop, keyframe_gap_s                                                                                                                               |
| color     | Range, primaries, matrix and transfer are all tagged, SDR Rec.709.                                                                  | color_range, color_primaries, color_matrix, color_transfer                                                                                               |
| audio     | AAC-LC at 48 kHz stereo; audio and video durations within one frame.                                                                | audio_codecs, audio_profile, audio_sample_rates, audio_channels, audio_bitrate_min                                                                       |
| decode    | A full decode with ffmpeg -v error prints nothing.                                                                                  | (no fields)                                                                                                                                              |
| loudness  | Integrated loudness within the tolerance of the target; true peak at or below the ceiling.                                          | loudness_target_lufs, loudness_tolerance_lu, true_peak_max_dbtp                                                                                          |
| size      | File bytes and duration inside the platform caps.                                                                                   | file_size_max, file_size_min, duration_s                                                                                                                 |

## Sources

Fetched is the oldest date among the rows that cite the source.

| Id   | Evidence | Fetched    | Rows | URL                                                                                                            |
| ---- | -------- | ---------- | ---- | -------------------------------------------------------------------------------------------------------------- |
| S1   | report   | 2026-10-18 | 12   | <https://help.instagram.com/1038071743007909>                                                                  |
| S3   | page     | 2026-10-19 | 23   | <https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media> |
| S4   | page     | 2026-10-19 | 19   | <https://www.facebook.com/business/ads-guide/update/video/instagram-reels>                                     |
| S5   | page     | 2026-10-19 | 1    | <https://www.facebook.com/business/help/980593475366490>                                                       |
| S6   | page     | 2026-10-19 | 22   | <https://www.facebook.com/business/help/1197310377458196>                                                      |
| S7   | page     | 2026-10-19 | 20   | <https://developers.facebook.com/documentation/video-api/guides/reels-publishing>                              |
| S8   | page     | 2026-10-19 | 2    | <https://www.facebook.com/business/help/1675722002698686>                                                      |
| S9   | page     | 2026-10-19 | 2    | <https://engineering.fb.com/2023/07/17/video-engineering/hdr-video-reels-meta/>                                |
| S10  | page     | 2026-10-19 | 2    | <https://engineering.fb.com/2023/02/21/video-engineering/av1-codec-facebook-instagram-reels/>                  |
| S11  | page     | 2026-10-19 | 2    | <https://engineering.fb.com/2025/11/17/ios/enhancing-hdr-on-instagram-for-ios-with-dolby-vision/>              |
| S12  | page     | 2026-10-19 | 10   | <https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide>                               |
| S13  | page     | 2026-10-19 | 6    | <https://ads.tiktok.com/resources/help/article/tiktok-auction-in-feed-ads>                                     |
| S14  | page     | 2026-10-19 | 5    | <https://adchecklab.com/articles/tiktok-safe-zone-dimensions-2026>                                             |
| S15  | page     | 2026-10-19 | 33   | <https://support.google.com/youtube/answer/1722171>                                                            |
| S16a | page     | 2026-10-19 | 2    | <https://support.google.com/youtube/answer/15424877>                                                           |
| S16b | page     | 2026-10-19 | 1    | <https://support.google.com/youtube/answer/10059070>                                                           |
| S17  | page     | 2026-10-19 | 1    | <https://support.google.com/youtube/answer/7126552>                                                            |
| S18  | page     | 2026-10-19 | 5    | <https://support.google.com/youtube/answer/72431>                                                              |
| S19a | page     | 2026-10-19 | 1    | <https://support.google.com/youtube/answer/14106294>                                                           |
| S19c | page     | 2026-10-19 | 2    | <https://support.google.com/youtube/answer/2734698>                                                            |
| S20  | report   | 2026-10-18 | 4    | <https://support.google.com/google-ads/answer/13547298>                                                        |
| S21  | report   | 2026-10-18 | 6    | <https://help.x.com/en/using-x/x-videos>                                                                       |
| S22  | page     | 2026-10-19 | 21   | <https://docs.x.com/x-api/media/quickstart/best-practices>                                                     |
| S23  | page     | 2026-10-19 | 14   | <https://www.linkedin.com/help/linkedin/answer/a424737>                                                        |
| S24  | page     | 2026-10-19 | 8    | <https://www.linkedin.com/help/linkedin/answer/a1311816>                                                       |
| S25  | page     | 2026-10-19 | 3    | <https://tech.ebu.ch/docs/r/r128s1.pdf>                                                                        |
| S26  | page     | 2026-10-19 | 2    | <https://tech.ebu.ch/docs/r/r128s2v2_0.pdf>                                                                    |
| S27  | page     | 2026-10-19 | 2    | <https://aes.org/wp-content/uploads/2024/01/AESTD1004_1_15_10.pdf>                                             |
| S28  | report   | 2026-10-18 | 2    | <https://aes.org/community/technical-council/technical-document-aestd1008/>                                    |
| S30  | page     | 2026-10-19 | 1    | <https://tech.ebu.ch/docs/r/r128.pdf>                                                                          |
| S33  | page     | 2026-10-19 | 1    | <https://www.izotope.com/community/blog/mastering-for-streaming-platforms>                                     |
| S34  | page     | 2026-10-19 | 1    | <https://en.wikipedia.org/wiki/Advanced_Video_Coding>                                                          |

# Platform delivery specs: facebook_reels

Generated from `data/platform-specs.json` by `scripts/render_platform_specs.py`. Edit the data, not this file.

- Verified on 2026-10-19.
- Re-verify rows older than 90 days.
- Where sources disagree every row stays, and the strictest reading is the safe one.
- A source marked (evidence: report) could not be read again; its value is kept from the desk research and needs a re-check by hand.
- Conf.: h = platform or standard document, m = one reputable source, l = third party or convention.
- A gate field with no row is UNVERIFIED for that platform; it is never guessed.

The master recipe, the QA gate and the Sources table, which gives the URL of every source id, are in `platform-specs.md`.

## Rows

| Field                      | Value                                         | Source | Conf. |
| -------------------------- | --------------------------------------------- | ------ | ----- |
| container_recommended      | `mp4`                                         | S6     | h     |
| container_recommended      | `mp4`                                         | S7     | h     |
| video_codecs               | `h264, hevc, vp9, av1`                        | S6     | h     |
| video_codecs               | `h264, hevc, vp9, av1`                        | S7     | h     |
| video_codecs_recommended   | `h264, hevc`                                  | S6     | h     |
| chroma_subsampling         | `4:2:0`                                       | S6     | h     |
| chroma_subsampling         | `4:2:0`                                       | S7     | h     |
| scan_type                  | `progressive`                                 | S6     | h     |
| scan_type                  | `progressive`                                 | S7     | h     |
| pixel_aspect_ratio         | `1:1`                                         | S6     | h     |
| frame_rate_mode            | `constant`                                    | S7     | h     |
| closed_gop                 | `yes`                                         | S6     | h     |
| closed_gop                 | `yes`                                         | S7     | h     |
| keyframe_gap_recommended_s | `2 to 5 s`                                    | S6     | h     |
| keyframe_gap_recommended_s | `2 to 5 s`                                    | S7     | h     |
| fps_range                  | `24 to 60 fps`                                | S7     | h     |
| fps_recommended_range      | `24 to 60 fps`                                | S6     | h     |
| size_min                   | `540x960 px`                                  | S7     | h     |
| size_recommended           | `1080x1920 px`                                | S7     | h     |
| aspect_ratio_range         | `9:16 to 16:9`                                | S7     | h     |
| aspect_ratio_recommended   | `9:16`                                        | S7     | h     |
| duration_s                 | `3 to 90 s`                                   | S7     | h     |
| duration_policy            | `any length`                                  | S6     | h     |
| audio_codecs               | `aac`                                         | S6     | h     |
| audio_codecs               | `aac`                                         | S7     | h     |
| audio_profile              | `lc`                                          | S6     | h     |
| audio_profile              | `lc`                                          | S7     | h     |
| audio_sample_rates         | `44100, 48000 Hz`                             | S6     | h     |
| audio_sample_rates         | `48000 Hz`                                    | S7     | h     |
| audio_channels             | `2`                                           | S6     | h     |
| audio_channels             | `2`                                           | S7     | h     |
| audio_bitrate_min          | `128 kbps`                                    | S6     | h     |
| audio_bitrate_min          | `128 kbps`                                    | S7     | h     |
| hdr_accepted               | `yes`                                         | S6     | h     |
| hdr_accepted               | `yes`                                         | S9     | h     |
| srt_accepted               | `yes`                                         | S8     | h     |
| srt_name_pattern           | `filename.[language code]_[country code].srt` | S8     | h     |
| reencodes_uploads          | `yes`                                         | S10    | h     |
| reencodes_uploads          | `yes`                                         | S11    | h     |

UNVERIFIED, no row for these gate fields: container_formats, moov_first, edit_lists_allowed, extra_tracks_allowed, video_profile, pix_fmt, level_max, size, size_max, keyframe_gap_s, color_range, color_primaries, color_matrix, color_transfer, loudness_target_lufs, loudness_tolerance_lu, true_peak_max_dbtp, file_size_max, file_size_min.

Notes:

- `pixel_aspect_ratio[S6]`: The page words it as square pixels.
- `frame_rate_mode[S7]`: The page words it as fixed frame rate.
- `closed_gop[S6]`: Listed as recommended, together with the 2 to 5 s keyframe gap.
- `closed_gop[S7]`: Listed in the video settings of the API table, with the 2 to 5 s keyframe gap.
- `keyframe_gap_recommended_s[S7]`: Listed without the word recommended in the API table; same numbers as the help page.
- `aspect_ratio_range[S7]`: From the error-code table of the API page.
- `duration_s[S7]`: A reel published as a story on a Page can not exceed 60 seconds. The help page says any length.
- `duration_policy[S6]`: The Graph API page states 3 to 90 seconds; both rows stay.
- `audio_profile[S6]`: The page says AAC Low Complexity.
- `audio_channels[S6]`: The page says stereo.
- `audio_bitrate_min[S6]`: The page writes 128kbs+.
- `hdr_accepted[S6]`: Listed as recommended video support.
- `hdr_accepted[S9]`: An SDR version is generated for devices without HDR.
- `srt_accepted[S8]`: The page is about video ads.
- `srt_name_pattern[S8]`: Example on the page: ice_cream_ad.en_US.srt.
- `reencodes_uploads[S10]`: The post covers Facebook and Instagram Reels.
- `reencodes_uploads[S11]`: The post covers HDR uploads on Instagram.

## Safe zones

Keep-out margins in pixels at 1080x1920. A zone covers the platforms listed under it.

- `meta_reels_ads`: instagram_reels, facebook_reels

| Zone           | Margin                 | Value    | Source | Conf. |
| -------------- | ---------------------- | -------- | ------ | ----- |
| meta_reels_ads | top                    | `269 px` | S4     | h     |
| meta_reels_ads | bottom                 | `672 px` | S4     | h     |
| meta_reels_ads | left                   | `65 px`  | S4     | h     |
| meta_reels_ads | right                  | `65 px`  | S4     | h     |
| meta_reels_ads | bottom_with_disclaimer | `768 px` | S5     | h     |

Notes:

- `meta_reels_ads.top[S4]`: 14% of 1920 = 268.8, rounded up. Ads page; no platform publishes a zone for organic posts.
- `meta_reels_ads.bottom[S4]`: 35% of 1920 = 672. Ads page; no platform publishes a zone for organic posts.
- `meta_reels_ads.left[S4]`: 6% of 1080 = 64.8, rounded up. Ads page; no platform publishes a zone for organic posts.
- `meta_reels_ads.right[S4]`: 6% of 1080 = 64.8, rounded up. Ads page; no platform publishes a zone for organic posts.
- `meta_reels_ads.bottom_with_disclaimer[S5]`: 40% of 1920 = 768; applies to ads with a disclaimer.

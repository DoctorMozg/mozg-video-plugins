# Platform delivery specs: tiktok

Generated from `data/platform-specs.json` by `scripts/render_platform_specs.py`. Edit the data, not this file.

- Verified on 2026-10-19.
- Re-verify rows older than 90 days.
- Where sources disagree every row stays, and the strictest reading is the safe one.
- A source marked (evidence: report) could not be read again; its value is kept from the desk research and needs a re-check by hand.
- Conf.: h = platform or standard document, m = one reputable source, l = third party or convention.
- A gate field with no row is UNVERIFIED for that platform; it is never guessed.

The master recipe, the QA gate and the Sources table, which gives the URL of every source id, are in `platform-specs.md`.

## Rows

| Field                    | Value                      | Source | Conf. |
| ------------------------ | -------------------------- | ------ | ----- |
| container_formats        | `mp4, webm, mov`           | S12    | h     |
| container_formats        | `mp4, mov, mpeg, 3gp, avi` | S13    | h     |
| container_recommended    | `mp4`                      | S12    | h     |
| video_codecs             | `h264, hevc, vp8, vp9`     | S12    | h     |
| video_codecs_recommended | `h264`                     | S12    | h     |
| fps_range                | `23 to 60 fps`             | S12    | h     |
| size_min                 | `360x360 px`               | S12    | h     |
| size_min                 | `540x960 px`               | S13    | h     |
| size_max                 | `4096x4096 px`             | S12    | h     |
| aspect_ratio_recommended | `9:16`                     | S13    | h     |
| duration_s               | `<=180 s`                  | S12    | h     |
| duration_s               | `<=600 s`                  | S13    | h     |
| duration_extended_max_s  | `600 s`                    | S12    | h     |
| file_size_max            | `4 GB`                     | S12    | h     |
| file_size_max            | `500 MB`                   | S13    | h     |
| video_bitrate_min        | `516 kbps`                 | S13    | h     |

UNVERIFIED, no row for these gate fields: moov_first, edit_lists_allowed, extra_tracks_allowed, video_profile, pix_fmt, scan_type, pixel_aspect_ratio, frame_rate_mode, level_max, size, aspect_ratio_range, closed_gop, keyframe_gap_s, color_range, color_primaries, color_matrix, color_transfer, audio_codecs, audio_profile, audio_sample_rates, audio_channels, audio_bitrate_min, loudness_target_lufs, loudness_tolerance_lu, true_peak_max_dbtp, file_size_min.

Notes:

- `container_formats[S13]`: In-feed ads page; the merged reading keeps only formats both pages list.
- `video_codecs[S12]`: H.265 is written as hevc, the name ffprobe prints.
- `size_min[S12]`: Per side; the page does not tie it to an orientation.
- `size_min[S13]`: In-feed ads page, vertical video.
- `size_max[S12]`: Per side; the page does not tie it to an orientation.
- `aspect_ratio_recommended[S13]`: In-feed ads page.
- `duration_s[S12]`: Population: all creators. Some accounts reach 300 or 600 s, see duration_extended_max_s.
- `duration_s[S13]`: In-feed ads page, non-Spark ads.
- `duration_extended_max_s[S12]`: Population: accounts with the longest limit; the in-app limit of an account can be lower.
- `file_size_max[S12]`: Content Posting API limit; no cap for the app upload was found.
- `file_size_max[S13]`: In-feed ads page, non-Spark ads.
- `video_bitrate_min[S13]`: The page says bitrate without saying video or total.

## Safe zones

Keep-out margins in pixels at 1080x1920. A zone covers the platforms listed under it.

- `tiktok_ads_third_party`: tiktok

| Zone                   | Margin           | Value    | Source | Conf. |
| ---------------------- | ---------------- | -------- | ------ | ----- |
| tiktok_ads_third_party | top              | `240 px` | S14    | l     |
| tiktok_ads_third_party | bottom           | `660 px` | S14    | l     |
| tiktok_ads_third_party | left             | `120 px` | S14    | l     |
| tiktok_ads_third_party | right            | `120 px` | S14    | l     |
| tiktok_ads_third_party | right_below_y840 | `300 px` | S14    | l     |

Notes:

- `tiktok_ads_third_party.top[S14]`: Third-party reading of the in-feed ads template. Ads page; no platform publishes a zone for organic posts.
- `tiktok_ads_third_party.bottom[S14]`: Third-party reading of the in-feed ads template. Ads page; no platform publishes a zone for organic posts.
- `tiktok_ads_third_party.left[S14]`: Third-party reading of the in-feed ads template. Ads page; no platform publishes a zone for organic posts.
- `tiktok_ads_third_party.right[S14]`: Third-party reading of the in-feed ads template. Ads page; no platform publishes a zone for organic posts.
- `tiktok_ads_third_party.right_below_y840[S14]`: Applies from y 840 down, where the action buttons sit. TikTok publishes the template as downloads only.

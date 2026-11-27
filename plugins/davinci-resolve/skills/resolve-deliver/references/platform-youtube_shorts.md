# Platform delivery specs: youtube_shorts

Generated from `data/platform-specs.json` by `scripts/render_platform_specs.py`. Edit the data, not this file.

- Verified on 2026-10-19.
- Re-verify rows older than 90 days.
- Where sources disagree every row stays, and the strictest reading is the safe one.
- A source marked (evidence: report) could not be read again; its value is kept from the desk research and needs a re-check by hand.
- Conf.: h = platform or standard document, m = one reputable source, l = third party or convention.
- A gate field with no row is UNVERIFIED for that platform; it is never guessed.

The master recipe, the QA gate and the Sources table, which gives the URL of every source id, are in `platform-specs.md`.

<!-- toc:start -->

## Contents

- Rows
- Safe zones

<!-- toc:end -->

## Rows

| Field                              | Value                        | Source | Conf. |
| ---------------------------------- | ---------------------------- | ------ | ----- |
| container_formats                  | `mp4`                        | S15    | m     |
| moov_first                         | `yes`                        | S15    | m     |
| edit_lists_allowed                 | `no`                         | S15    | m     |
| video_codecs                       | `h264`                       | S15    | m     |
| video_profile                      | `high`                       | S15    | m     |
| chroma_subsampling                 | `4:2:0`                      | S15    | m     |
| scan_type                          | `progressive`                | S15    | m     |
| closed_gop                         | `yes`                        | S15    | m     |
| keyframe_gap_s                     | `0.5 s`                      | S15    | m     |
| fps_recommended_values             | `24, 25, 30, 48, 50, 60 fps` | S15    | m     |
| aspect_ratio_range                 | `up to 1:1`                  | S16a   | h     |
| resolution_class_max               | `1080p`                      | S16b   | h     |
| duration_s                         | `<=180 s`                    | S16a   | h     |
| video_bitrate_recommended          | `8 Mbps`                     | S15    | m     |
| video_bitrate_recommended_high_fps | `12 Mbps`                    | S15    | m     |
| audio_codecs                       | `aac, opus`                  | S15    | m     |
| audio_sample_rates                 | `48000 Hz`                   | S15    | m     |
| audio_channels                     | `2, 6`                       | S15    | m     |
| audio_bitrate_recommended          | `384 kbps`                   | S15    | m     |
| color_range                        | `tv`                         | S15    | m     |
| color_primaries                    | `bt709`                      | S15    | m     |
| color_matrix                       | `bt709`                      | S15    | m     |
| color_transfer                     | `bt709`                      | S15    | m     |
| hdr_accepted                       | `yes`                        | S17    | m     |
| stable_volume_default_on           | `yes`                        | S19a   | h     |
| srt_accepted                       | `yes`                        | S19c   | h     |
| srt_encoding                       | `utf-8`                      | S19c   | h     |
| cover_formats                      | `jpg, png`                   | S18    | h     |
| cover_size_max                     | `50 MB`                      | S18    | h     |
| cover_size_recommended             | `2160x3840 px`               | S18    | h     |
| cover_height_min                   | `640 px`                     | S18    | h     |
| cover_aspect_recommended           | `9:16`                       | S18    | h     |

UNVERIFIED, no row for these gate fields: extra_tracks_allowed, pix_fmt, pixel_aspect_ratio, frame_rate_mode, level_max, fps_range, size, size_min, size_max, audio_profile, audio_bitrate_min, loudness_target_lufs, loudness_tolerance_lu, true_peak_max_dbtp, file_size_max, file_size_min.

Notes:

- `container_formats[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `moov_first[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `edit_lists_allowed[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `video_codecs[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `video_profile[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `chroma_subsampling[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `scan_type[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `closed_gop[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `keyframe_gap_s[S15]`: Half the frame rate means a keyframe every 0.5 s at any frame rate. Recommended-settings page, aimed at partners who use Content Manager.
- `fps_recommended_values[S15]`: Upload at the recorded frame rate. Recommended-settings page, aimed at partners who use Content Manager.
- `aspect_ratio_range[S16a]`: Square or vertical: width over height at most 1:1.
- `duration_s[S16a]`: Shorts length limit, three minutes.
- `video_bitrate_recommended[S15]`: SDR, 24 to 30 fps. Recommended-settings page, aimed at partners who use Content Manager.
- `video_bitrate_recommended_high_fps[S15]`: SDR, 48 to 60 fps. Recommended-settings page, aimed at partners who use Content Manager.
- `audio_codecs[S15]`: Eclipsa Audio is also listed; ffprobe has no codec name for it here. Recommended-settings page, aimed at partners who use Content Manager.
- `audio_sample_rates[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `audio_channels[S15]`: Stereo, or stereo plus 5.1. Recommended-settings page, aimed at partners who use Content Manager.
- `audio_bitrate_recommended[S15]`: Recommended-settings page, aimed at partners who use Content Manager.
- `color_range[S15]`: Inferred: limited range (ffprobe tv) is what YouTube keeps. Recommended-settings page, aimed at partners who use Content Manager.
- `color_primaries[S15]`: H.273 value 1. Recommended-settings page, aimed at partners who use Content Manager.
- `color_matrix[S15]`: H.273 value 1. Recommended-settings page, aimed at partners who use Content Manager.
- `color_transfer[S15]`: H.273 value 1. Recommended-settings page, aimed at partners who use Content Manager.
- `hdr_accepted[S17]`: HDR page for videos in general; Shorts are not addressed.
- `stable_volume_default_on[S19a]`: A viewer setting; the page names no loudness target.
- `srt_accepted[S19c]`: Subtitle upload page; Shorts are not addressed.
- `cover_formats[S18]`: The page says such as, so other formats may work.
- `cover_size_max[S18]`: Desktop limit; Shorts thumbnails can only be set on a computer.
- `cover_size_recommended[S18]`: Custom Shorts thumbnails: YouTube Studio on a computer, verified accounts.
- `cover_height_min[S18]`: Custom Shorts thumbnails: YouTube Studio on a computer, verified accounts.

## Safe zones

Keep-out margins in pixels at 1080x1920. A zone covers the platforms listed under it.

- `youtube_shorts_ads`: youtube_shorts

| Zone               | Margin | Value    | Source                 | Conf. |
| ------------------ | ------ | -------- | ---------------------- | ----- |
| youtube_shorts_ads | top    | `288 px` | S20 (evidence: report) | h     |
| youtube_shorts_ads | bottom | `672 px` | S20 (evidence: report) | h     |
| youtube_shorts_ads | left   | `48 px`  | S20 (evidence: report) | h     |
| youtube_shorts_ads | right  | `192 px` | S20 (evidence: report) | h     |

Notes:

- `youtube_shorts_ads.top[S20]`: Ads page; no platform publishes a zone for organic posts.
- `youtube_shorts_ads.bottom[S20]`: Ads page; no platform publishes a zone for organic posts.
- `youtube_shorts_ads.left[S20]`: Ads page; no platform publishes a zone for organic posts.
- `youtube_shorts_ads.right[S20]`: Ads page; no platform publishes a zone for organic posts.

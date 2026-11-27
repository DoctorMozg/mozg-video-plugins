# Platform delivery specs: instagram_reels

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

| Field                    | Value             | Source                | Conf. |
| ------------------------ | ----------------- | --------------------- | ----- |
| container_formats        | `mov, mp4`        | S3                    | h     |
| container_formats        | `mp4, mov`        | S4                    | h     |
| moov_first               | `yes`             | S3                    | h     |
| edit_lists_allowed       | `no`              | S3                    | h     |
| edit_lists_allowed       | `no`              | S4                    | h     |
| video_codecs             | `hevc, h264`      | S3                    | h     |
| video_codecs             | `h264`            | S4                    | h     |
| chroma_subsampling       | `4:2:0`           | S1 (evidence: report) | h     |
| chroma_subsampling       | `4:2:0`           | S3                    | h     |
| scan_type                | `progressive`     | S3                    | h     |
| scan_type                | `progressive`     | S4                    | h     |
| pixel_aspect_ratio       | `1:1`             | S4                    | h     |
| frame_rate_mode          | `constant`        | S4                    | h     |
| closed_gop               | `yes`             | S1 (evidence: report) | h     |
| closed_gop               | `yes`             | S3                    | h     |
| keyframe_gap_s           | `0.5 s`           | S1 (evidence: report) | h     |
| fps_range                | `>=30 fps`        | S1 (evidence: report) | h     |
| fps_range                | `23 to 60 fps`    | S3                    | h     |
| size_recommended         | `1080x1920 px`    | S1 (evidence: report) | h     |
| size_recommended         | `1440x2560 px`    | S4                    | h     |
| width_min                | `720 px`          | S1 (evidence: report) | h     |
| width_min                | `500 px`          | S4                    | h     |
| width_max                | `1920 px`         | S3                    | h     |
| aspect_ratio_range       | `9:16 to 1.91:1`  | S1 (evidence: report) | h     |
| aspect_ratio_range       | `0.01:1 to 10:1`  | S3                    | h     |
| aspect_ratio_recommended | `9:16`            | S3                    | h     |
| aspect_ratio_recommended | `9:16`            | S4                    | h     |
| duration_s               | `3 to 900 s`      | S3                    | h     |
| duration_s               | `0 to 900 s`      | S4                    | h     |
| file_size_max            | `300 MB`          | S3                    | h     |
| file_size_max            | `4 GB`            | S4                    | h     |
| video_bitrate_max        | `25 Mbps`         | S3                    | h     |
| audio_codecs             | `aac`             | S1 (evidence: report) | h     |
| audio_codecs             | `aac`             | S3                    | h     |
| audio_codecs             | `aac`             | S4                    | h     |
| audio_sample_rates       | `48000, 96000 Hz` | S1 (evidence: report) | h     |
| audio_sample_rate_max    | `48000 Hz`        | S3                    | h     |
| audio_channels           | `2`               | S1 (evidence: report) | h     |
| audio_channels           | `1, 2`            | S3                    | h     |
| audio_channels           | `2`               | S4                    | h     |
| audio_bitrate_min        | `128 kbps`        | S1 (evidence: report) | h     |
| audio_bitrate_min        | `128 kbps`        | S3                    | m     |
| audio_bitrate_min        | `128 kbps`        | S4                    | h     |
| hdr_accepted             | `yes`             | S9                    | h     |
| cover_formats            | `jpeg`            | S3                    | h     |
| cover_size_max           | `8 MB`            | S3                    | h     |
| cover_size_recommended   | `420x654 px`      | S1 (evidence: report) | h     |
| cover_aspect_recommended | `9:16`            | S3                    | h     |
| reencodes_uploads        | `yes`             | S10                   | h     |
| reencodes_uploads        | `yes`             | S11                   | h     |

UNVERIFIED, no row for these gate fields: extra_tracks_allowed, video_profile, pix_fmt, level_max, size, size_min, size_max, color_range, color_primaries, color_matrix, color_transfer, audio_profile, loudness_target_lufs, loudness_tolerance_lu, true_peak_max_dbtp, file_size_min.

Notes:

- `container_formats[S4]`: Ads guide.
- `edit_lists_allowed[S4]`: Listed under what Reels ads should not contain.
- `video_codecs[S3]`: HEVC is the name ffprobe prints for H.265.
- `video_codecs[S4]`: Ads guide; narrower than the Graph API list, so the merged reading is H.264 only.
- `frame_rate_mode[S4]`: The page words it as fixed frame rate.
- `keyframe_gap_s[S1]`: Half the frame rate means a keyframe every 0.5 s at any frame rate.
- `fps_range[S1]`: Disagrees with the Graph API range of 23 to 60 fps; both rows stay and the merged minimum is 30.
- `size_recommended[S4]`: Ads guide; the Instagram help page recommends 1080x1920.
- `width_min[S1]`: The desk research writes min 720 without saying width; read as the width in pixels.
- `width_min[S4]`: Ads under 30 seconds need only 250 px; the stricter 500 px is stored.
- `duration_s[S3]`: 15 minutes written as 900 s.
- `audio_sample_rates[S1]`: The Graph API page states 48 kHz as a maximum, which excludes 96 kHz.
- `audio_sample_rate_max[S3]`: Stated as a maximum; no minimum is given.
- `audio_channels[S4]`: The page says stereo AAC.
- `audio_bitrate_min[S3]`: The page gives 128kbps without saying floor or exact; read as a floor, like the 128kbps+ of the other Meta pages.
- `hdr_accepted[S9]`: An SDR version is generated for devices without HDR.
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

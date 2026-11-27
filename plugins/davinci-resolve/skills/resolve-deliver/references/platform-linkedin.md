# Platform delivery specs: linkedin

Generated from `data/platform-specs.json` by `scripts/render_platform_specs.py`. Edit the data, not this file.

- Verified on 2026-10-19.
- Re-verify rows older than 90 days.
- Where sources disagree every row stays, and the strictest reading is the safe one.
- A source marked (evidence: report) could not be read again; its value is kept from the desk research and needs a re-check by hand.
- Conf.: h = platform or standard document, m = one reputable source, l = third party or convention.
- A gate field with no row is UNVERIFIED for that platform; it is never guessed.

The master recipe, the QA gate and the Sources table, which gives the URL of every source id, are in `platform-specs.md`.

## Rows

| Field                    | Value               | Source | Conf. |
| ------------------------ | ------------------- | ------ | ----- |
| container_formats        | `mp4`               | S23    | h     |
| video_codecs             | `h264, vp8`         | S23    | h     |
| fps_range                | `<30 fps`           | S23    | h     |
| fps_range                | `10 to 60 fps`      | S24    | l     |
| size_min                 | `360x640 px`        | S23    | h     |
| size_min                 | `256x144 px`        | S24    | l     |
| size_max                 | `1080x1920 px`      | S23    | h     |
| size_max                 | `4096x2304 px`      | S24    | l     |
| size_recommended         | `720x1280 px`       | S23    | h     |
| aspect_ratio_range       | `1:2.4 to 2.4:1`    | S24    | l     |
| aspect_ratio_recommended | `9:16`              | S23    | h     |
| duration_s               | `3 to 1800 s`       | S23    | h     |
| duration_s               | `3 to 600 s`        | S24    | l     |
| file_size_max            | `500 MB`            | S23    | h     |
| file_size_max            | `5 GB`              | S24    | l     |
| file_size_min            | `75 KB`             | S23    | h     |
| file_size_min            | `75 KB`             | S24    | l     |
| bitrate_range            | `192 to 30000 kbps` | S24    | l     |
| audio_codecs             | `aac`               | S23    | h     |
| srt_accepted             | `yes`               | S23    | h     |
| cover_formats            | `jpg, png`          | S23    | h     |
| cover_size_max           | `2 MB`              | S23    | h     |

UNVERIFIED, no row for these gate fields: moov_first, edit_lists_allowed, extra_tracks_allowed, video_profile, pix_fmt, scan_type, pixel_aspect_ratio, frame_rate_mode, level_max, size, closed_gop, keyframe_gap_s, color_range, color_primaries, color_matrix, color_transfer, audio_profile, audio_sample_rates, audio_channels, audio_bitrate_min, loudness_target_lufs, loudness_tolerance_lu, true_peak_max_dbtp.

Notes:

- `container_formats[S23]`: Ads page.
- `video_codecs[S23]`: Ads page.
- `fps_range[S23]`: Ads page; the wording excludes exactly 30 fps, which S24 accepts, so a checker should warn only.
- `fps_range[S24]`: Company-page video; the page is marked as updated 4 years ago.
- `size_min[S23]`: Ads page, vertical.
- `size_min[S24]`: Landscape bounding box; the page is marked as updated 4 years ago.
- `size_max[S23]`: Ads page, vertical.
- `size_max[S24]`: Landscape bounding box; the page is marked as updated 4 years ago.
- `size_recommended[S23]`: Ads page, vertical.
- `aspect_ratio_range[S24]`: Company-page video; the page is marked as updated 4 years ago.
- `aspect_ratio_recommended[S23]`: Ads page.
- `duration_s[S23]`: Ads page.
- `duration_s[S24]`: Company-page video; the page is marked as updated 4 years ago.
- `file_size_max[S23]`: Ads page.
- `file_size_max[S24]`: Company-page video; the page is marked as updated 4 years ago.
- `file_size_min[S23]`: Ads page.
- `file_size_min[S24]`: Company-page video; the page is marked as updated 4 years ago.
- `bitrate_range[S24]`: The page writes 30 MBPS; stored as 30000 kbps. It does not say whether video or total.
- `audio_codecs[S23]`: Ads page; the page also lists MPEG4, which is a container and not an audio codec, and gives audio size as less than 64KHz, which is not stored.
- `srt_accepted[S23]`: Ads page.
- `cover_formats[S23]`: Ads page, optional thumbnail.
- `cover_size_max[S23]`: Ads page, optional thumbnail.

## Safe zones

No page states a zone for linkedin.

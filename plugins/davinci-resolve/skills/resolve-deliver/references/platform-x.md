# Platform delivery specs: x

Generated from `data/platform-specs.json` by `scripts/render_platform_specs.py`. Edit the data, not this file.

- Verified on 2026-10-19.
- Re-verify rows older than 90 days.
- Where sources disagree every row stays, and the strictest reading is the safe one.
- A source marked (evidence: report) could not be read again; its value is kept from the desk research and needs a re-check by hand.
- Conf.: h = platform or standard document, m = one reputable source, l = third party or convention.
- A gate field with no row is UNVERIFIED for that platform; it is never guessed.

The master recipe, the QA gate and the Sources table, which gives the URL of every source id, are in `platform-specs.md`.

## Rows

| Field                    | Value              | Source                 | Conf. |
| ------------------------ | ------------------ | ---------------------- | ----- |
| video_codecs_recommended | `h264`             | S22                    | h     |
| video_profile            | `high`             | S22                    | m     |
| chroma_subsampling       | `4:2:0`            | S22                    | h     |
| scan_type                | `progressive`      | S22                    | h     |
| pixel_aspect_ratio       | `1:1`              | S22                    | h     |
| closed_gop               | `yes`              | S22                    | h     |
| fps_range                | `<=40 fps`         | S21 (evidence: report) | m     |
| fps_range                | `<=60 fps`         | S22                    | h     |
| fps_recommended_values   | `30, 60 fps`       | S22                    | h     |
| size_min                 | `32x32 px`         | S22                    | l     |
| size_max                 | `1920x1200 px`     | S21 (evidence: report) | m     |
| size_max                 | `1280x1024 px`     | S22                    | l     |
| size_recommended         | `720x1280 px`      | S22                    | h     |
| aspect_ratio_range       | `1:2.39 to 2.39:1` | S21 (evidence: report) | m     |
| aspect_ratio_range       | `1:3 to 3:1`       | S22                    | h     |
| duration_s               | `<=140 s`          | S21 (evidence: report) | m     |
| duration_s               | `0.5 to 1200 s`    | S22                    | h     |
| file_size_max            | `512 MB`           | S21 (evidence: report) | m     |
| file_size_max            | `8 GB`             | S22                    | h     |
| video_bitrate_max        | `25 Mbps`          | S21 (evidence: report) | m     |
| video_bitrate_min        | `5000 kbps`        | S22                    | h     |
| audio_codecs             | `aac`              | S22                    | h     |
| audio_profile            | `lc`               | S22                    | h     |
| audio_channels           | `1, 2`             | S22                    | h     |
| audio_bitrate_min        | `128 kbps`         | S22                    | h     |

UNVERIFIED, no row for these gate fields: container_formats, moov_first, edit_lists_allowed, extra_tracks_allowed, video_codecs, pix_fmt, frame_rate_mode, level_max, size, keyframe_gap_s, color_range, color_primaries, color_matrix, color_transfer, audio_sample_rates, loudness_target_lufs, loudness_tolerance_lu, true_peak_max_dbtp, file_size_min.

Notes:

- `video_profile[S22]`: Listed as the recommended codec profile.
- `fps_range[S21]`: Disagrees with the API page, which allows 60 fps.
- `size_min[S22]`: The same page recommends 720x1280 portrait and lets subscribers upload 1080p, so this bounding box contradicts it.
- `size_max[S21]`: Landscape bounding box.
- `size_max[S22]`: Landscape bounding box; contradicts the 720x1280 and 1080p statements of the same page, so a checker should warn only.
- `size_recommended[S22]`: Portrait value. Subscribed users can upload 1080p; unsubscribed users get 720p playback.
- `duration_s[S21]`: Population: free accounts; subscribed accounts reach 4 hours. Disagrees with the API page, which allows 20 minutes for Posts.
- `duration_s[S22]`: Population: default accounts. Direct messages allow 0.5 to 140 s and 512 MB.
- `file_size_max[S21]`: Population: free accounts; subscribed accounts reach 16 GB. Disagrees with the API page, which allows 8 GB for Posts.
- `file_size_max[S22]`: Population: default accounts. Premium and verified accounts get a higher cap.

## Safe zones

No page states a zone for x.

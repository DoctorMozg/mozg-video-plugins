# Subtitles in a render, and render presets

<!-- toc:start -->

## Contents

- Subtitles through the render queue
- Render presets
- Quick export and upload presets
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) on Linux. The subtitle rows are two runs of it, the preset rows are three runs, and the crash is from the same sweep. No script of this skill ran on Resolve, and none is shipped for these steps: each step below is marked measured or UNTESTED. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. The files `resolve-captions` writes and styles are not this reference's subject; it covers only what the render queue does with a subtitle track.

## Subtitles through the render queue

Setup of both runs: a clip of 150 frames (5 s at 30 fps), an SRT of three cues imported with `ImportMedia` (the pool item has type `Subtitle`, 4 s 12 frames long), `AddTrack("subtitle")`, and `AppendToTimeline` of the SRT first on the empty timeline with the video pinned to the start afterwards, because subtitle clips ignore `recordFrame`. Render keys: `ExportSubtitle` True and `SubtitleFormat` `'SeparateFile'`, `'BurnIn'` or `'EmbeddedCaptions'`, with mp4 `H264_NVIDIA`.

| `SubtitleFormat`   | Job                        | What came out                                                                                                                                                                                                                     |
| ------------------ | -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SeparateFile`     | `Complete`, 1.18 to 1.20 s | `<name>.mp4` and `<name>_Subtitle 1.ttml` (1,249 bytes) beside it. The cues read back 0.5 to 2.0, 2.5 to 4.0 and 4.2 to 4.9 s, the Cyrillic text identical and the line break kept. The mp4 held `h264`, `flac` and a data stream |
| `BurnIn`           | `Complete`, 1.12 to 1.27 s | Text drawn into the picture in the default look: the lower third differed by 10.42 between a frame with a cue and one without                                                                                                     |
| `EmbeddedCaptions` | `Failed` in 0.65 to 0.76 s | A 725-byte `.mp4` with a data stream only                                                                                                                                                                                         |

- The side file is TTML, not SRT (captions-subtitle-render-formats). Converting it to SRT happens outside Resolve; the subtitle files belong to `resolve-captions`.
- `EmbeddedCaptions` with H.264 in mp4 is a failed job that still leaves a file: never use it there. Other containers and codecs are UNTESTED.
- The style of a burn-in cannot be set through the API. The data burn-in presets (`GetBurnInPresetList`) were empty in three runs, the API can load, import, export and delete them but not save one, and whether any preset touches the subtitle look is UNTESTED. For a styled burned-in caption, `resolve-deliver` burns it in with ffmpeg after the master.
- In one run the SRT had been appended after the video, so the cues began at 5.5 s, past the 5 s picture, and the burn-in difference at the sampled frame was 0.0. The likely reason is that no cue was on the picture; this was not confirmed. A burn-in is judged only by decoding one frame inside a cue and one outside it (`resolve-verify`).
- `ExportSubtitle` and `SubtitleFormat` are render settings, so they persist in the project (render-settings-persist-in-project). The sweep's reset restored only `ExportVideo`, `ExportAudio` and `SelectAllFrames`. `prores_master` pins neither `ExportSubtitle` nor `DataBurnIn`, so a project whose last render burned subtitles in could burn them into the next master, and the master check would not notice, because it reads codec, size, rate, tags and sound only. UNTESTED. After any subtitle render set `ExportSubtitle` to False in the same session, and look at one frame of every master when subtitles or a data burn-in were ever rendered in the project.

## Render presets

- `GetRenderPresetList()` lists names only. `LoadRenderPreset(name)` takes 50 to 130 ms. One run loaded `'ProRes 422 HQ'` (format `mov`, codec `ProRes422HQ`), `'H.265 Master'` (format `mov`, blank codec) and `'YouTube - 1080p'` (format `mp4`, blank codec; the guard denies that name now). Another run loaded `'Audio Only'` three times: True each time, and format and codec stayed `mp4/H264_NVIDIA`, immediately and after a pause. A preset whose codec lies outside the API's table reads back blank (render-preset-blank-codec): the codec is read from the output file.
- Settings after a load are not trusted. A third-party report says the keys inherit what the preset left behind (an mp4 job held only audio after `'Audio Only'`) and that an empty `CustomName` makes the whole `SetRenderSettings` answer False (render-settings-inherit-loaded-preset, UNTESTED). The rule: every key set explicitly, `CustomName` and `TargetDir` never empty, the file probed.
- `SaveAsNewRenderPreset(name)`, `UpdateRenderPreset(name)` and `ImportRenderPreset(path)` worked in the sweep. `DeleteRenderPreset` is a `Delete*` call and the guard denies it (G1): a preset made by a script stays in the user's list, so its name carries a run mark and the report names it for the user to remove.
- Right after `SaveAsNewRenderPreset`, `SetCurrentRenderFormatAndCodec` was refused twice in the long first session until another preset was loaded, and accepted at once, twice, in a freshly started Resolve. The cause is not isolated (render-saved-preset-blocks-format). Check the answer; on False load another preset with `LoadRenderPreset` and try again; never loop.
- `ExportRenderPreset(name, path)` makes `path` a folder holding `<name>.xml`. Pass a path that does not exist yet, and read the XML inside (render-export-preset-makes-folder).
- The master needs no preset: `dvr-render` pins every key of its recipe, and the file is judged, not the preset. A saved preset is for the user's own use of the Deliver page.

## Quick export and upload presets

- Never call `RenderWithQuickExport`. It killed Resolve with SIGABRT (`SmRecordManager.cpp:746`, `GetRecord`) on 2026-10-17 at 15:46, in a run of bad `SetRenderSettings` calls, a finished render job and three `LoadRenderPreset` calls, and the replay on 2026-10-18 at 00:35 killed it again within a second. A quick export alone ran clean, so the trigger is not isolated (render-quick-export-crash). The guard denies it (G2). The one file measured was `<CustomName>.mov` with H.264 and PCM sound, from the preset 'H.264 Master'; the other quick presets were never run.
- `GetQuickExportRenderPresets()` listed `H.264 Master`, `HyperDeck`, `H.265 Master`, `ProRes 422 HQ` and `Presentations`. `SetQuickExportEnabledForRenderPreset` returned True on an own preset and False on the built-in `YouTube - 720p` and `Presentations`, and never changed the list (render-quick-export-flag-inert): do not use it.
- Some presets carry 'Upload directly to' (YouTube, Vimeo, TikTok, Dropbox, X), and `QuickExportRenderSettings.EnableUpload` can send a render to an online account. Never set `EnableUpload` and never load such a preset: the guard denies the key and every preset name containing youtube, vimeo, tiktok, dropbox or twitter (G5; the pattern does not match a preset named only 'X', which would pass the guard; deliver-upload-presets-publish-render, UNTESTED). The sandbox loaded `'YouTube - 1080p'` on 2026-10-17, before the guard existed, and whether an upload was possible was not looked at.
- `StopRendering` ends a job as `Cancelled` and leaves a partial file (render-stop-leaves-partial-file). `CloseProject` while a job renders is reported by a third party to wedge the queue (render-close-project-mid-render-wedges-queue, UNTESTED); the guard denies it (G2). `DeleteRenderJob` removed 6 stuck `Ready` jobs on 2026-10-17 and `DeleteAllRenderJobs` emptied the queue, both in the sandbox before the guard existed; they are `Delete*` calls now denied (G1), so the user clears the queue on the Deliver page.

## Not covered

- The look of a burn-in, a styled burn-in, and anything the Inspector sets: no API call found.
- `EmbeddedCaptions` in mov, mkv or with ProRes and H.265; several subtitle tracks (the side file of the first was `Subtitle 1`; the name for a second track is UNTESTED).
- `DataBurnIn` (timecode and metadata overlays): the key is in the stubs and was never set.
- Whether `ExportSubtitle` persists between renders: assumed from the other keys, never read back.
- TTML to SRT conversion and subtitle timing: `resolve-captions`.

# The SRT-first rule and how to read cues back

<!-- toc:start -->

## Contents

- The rule
- What was measured
- The calls
- Reading cues back
- A cut that already exists
- Not measured

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10, Python on the script server). The SRT used in the sweep (`subs_ru`) holds three cues at 30 fps: 0.5-2.0 s, 2.5-4.0 s and 4.2-4.9 s, the second with a line break, in Russian with guillemets and an em dash, the third in English. An earlier Lua-bridge measurement on the free edition (2026-10-15) used the same order.

## The rule

Subtitle cues keep their own times only when the SRT item is appended while the timeline is still empty. Appended after the picture, they queue after the last clip, and `recordFrame` does not move them (`timeline-srt-needs-empty-timeline`). So the order is: new empty timeline, subtitle track, SRT item, then the picture pinned to the first frame.

## What was measured

Cue starts in frames from the timeline start, lengths 45, 45 and 21 in every row:

| Order of appends                                        | Cue starts               | Runs       |
| ------------------------------------------------------- | ------------------------ | ---------- |
| Subtitle track added, SRT item appended first           | 15, 75, 126              | one run    |
| Picture of 150 frames first, then the SRT item          | 165, 225, 276            | three runs |
| Picture first, then the SRT item with `recordFrame` set | 165, 225, 276, unchanged | two runs   |

A render with `SubtitleFormat` SeparateFile shows what the wrong order costs: the `_Subtitle 1.ttml` side file read back at 5.5-7.0 s, 7.5-9.0 s and 9.2-9.9 s after the picture came first, and at 0.5-2.0 s, 2.5-4.0 s and 4.2-4.9 s with the SRT first. Rendering itself belongs to `resolve-render`.

## The calls

1. `ImportMedia([str(path)])` with an absolute path returns one pool item. A relative path, a missing file or a non-media file returns `[]` with no message (`media-pool-import-empty-list`). The item reads `GetClipProperty("Type")` as `Subtitle`, is named after the file stem (`subs_ru`) and has the length of the SRT (`00:00:04:12`).
1. `AddTrack("subtitle")` on the new timeline: `GetTrackCount("subtitle")` reads 0 before and 1 after.
1. `AppendToTimeline([item])` with the bare pool item. This is the form that ran from Python on Studio. The stub declares dictionaries, and the dictionary form `{"mediaPoolItem": item}` ran in the earlier Lua-bridge measurement on the free edition.
1. The picture: `AppendToTimeline([{"mediaPoolItem": clip, "mediaType": 1, "trackIndex": 1, "recordFrame": start}])` with `start` read from `timeline.GetStartFrame()`. That call ran in the earlier Lua-bridge measurement on the free edition. From Python on Studio it was not run after live cues (UNTESTED), so `import_srt_first.py` reads the cues back after it and refuses when they moved.

## Reading cues back

`GetItemListInTrack("subtitle", 1)` lists one item per cue (`dvrkit.track_items.items_in_track`; the items report the type `generator`).

- Text: `GetName()` is the cue text. A line break inside a cue reads back as U+2028, the LINE SEPARATOR character, which `str.split()` counts as a blank, so compare texts after `" ".join(text.split())` or replace U+2028 with a newline first.
- Time: `GetStart()` and `GetEnd()` are absolute. A timeline starts at a frame that depends on its start timecode (86400 at 24 fps from 01:00:00:00), so the cue's own start is `GetStart() - timeline.GetStartFrame()`. `GetDuration()` is the length in frames.
- Count: the number of items must equal the number of cues in the SRT.

Russian text, guillemets and the dash survived the import unchanged.

## A cut that already exists

A timeline that already holds the picture cannot receive cues at their own times by appending an SRT after it. Build the captioned timeline first (SRT, then picture) and bring the cut in as its picture. When the cut is a timeline, nest it: `AppendToTimeline` of that timeline's pool item with `mediaType` 1, the way the reel nested its graphics timelines (`resolve-fusion`). Picture-only nesting ran there. Whether the nested timeline's sound arrives with `mediaType` 2 is UNTESTED (`captions-nested-cut-under-cues`). Placement, ranges and track order are `resolve-timeline`.

## Not measured

- Cue times between two frames (41.667 ms is one frame at 24 fps): whether Resolve rounds or floors them is UNTESTED, which is why the scripts write whole-frame times and compare with one frame of tolerance (`captions-srt-times-between-frames`).
- Frame rates that are not whole numbers (23.976, 29.97) and a second subtitle track with a second SRT.
- Cues that run past the end of the picture: `import_srt_first.py` warns; what a render does with them was not measured.
- Importing an SRT into a timeline by a click in Resolve: no record here.

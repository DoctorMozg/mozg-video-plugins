# Reframe and the subject

`ffkit reframe VIDEO --aspect 9:16 --out PATH.json` writes a crop path (`ffkit-reframe/1`) that keeps the subject in a window of the wanted aspect; it never overwrites. Options: `--start`, `--end`, `--subject auto|left|right|largest|action`, `--box T:X,Y,W,H` (repeatable), `--max-zoom` (default 1, no zoom), `--fps` (samples per second, 4), `--scan FILE` (the cuts of an `ffkit-scan/1` file).

Then `--reframe reframe.json` on `plan`, `render` and `verify`, keyed by shot id (or `*`), each value a path file or a fixed `{x, y, w, h}`.

## How the subject is found

Per sample: a face (YuNet from the weights cache of `davinci-resolve`, checked by size and SHA-256, fetched only by `ffkit doctor weights --fetch yunet-2023mar`), else a person (OpenCV HOG), else the motion centre of the shot. Detections are linked into tracks. `auto` follows the most persistent and largest one; a track must cover 30 percent of a shot's samples or the motion centre is used. Without the weights, faces are skipped with a warning.

## When auto is wrong

| Case                                   | Choice and what it does                                                                                                                         |
| -------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| A person lies down (no face, no HOG)   | `--subject action`: candidates are face tracks and moving blobs (a still camera is assumed); follows the one with most change                   |
| A bystander is larger than the subject | `--box T:X,Y,W,H`: seeds an OpenCV tracker (CSRT, else KCF) on that box, forward to the next box or the shot's end, the first box also backward |
| Two heads, one wanted                  | `--subject left` or `right`                                                                                                                     |

A box sits on the sample nearest its time; a shot with no box falls back to `--subject`. A lost tracker is logged and the last good box stands. Box times and pixels are in the source's own coordinates.

## The window

The head goes on the upper third; a boxed or moving thing is centred vertically. Room in front of a moving subject is up to 6 percent of the window, and the window never leaves the frame. Each shot is smoothed alone (dead zone of 5 percent, a critically damped filter run forward and backward, 0.12 s per pass) and starts on the subject, so a cut never glides. Zoom is constant within a shot: `--max-zoom` above 1 may tighten a shot, never more than a head of about a fifth of the window.

## Measured and not

- A synthetic disc sweeping 260 px in under a second stayed in the middle third of the window in 98 percent of frames; at 4 samples per second an onset that fast is the limit.
- One phone clip (1080x1920 HEVC, 30 s, 1:1 window): analysis 12.4 s. On the same kind of clip `action` kept a lifter lying on a bench in the window in 10.7 s, a box in 24.8 s.
- 4K: three synthetic 3840x2160 clips (3 s) were analysed in 1.7 s each, and a disc stayed inside the 9:16 window in 100 percent of frames with the camera panning at 600 and 1500 px/s, with and against the pan (2026-11-19). A pan over a real handheld scene where nothing moves but the camera is UNTESTED; the motion centre may then give up.
- A subject that moves more than a box between two samples (0.25 s) loses the box tracker: held at 1.1 boxes a sample, lost at 1.9 on a synthetic patch (2026-11-19). The run warns that the box was not found again; draw another box after the loss or raise `--fps`.

Always extract a few frames of the rendered or planned crop into a new folder and look at them; a path is a claim until a frame shows the subject.

# Viewing a finished film

`ffkit viewing MASTER --out DIR` turns a finished film into the `film-viewing` document that a blind viewer reads (`dramakit viewer view` in the dramaturgy plugin). Run it on the master that `render` wrote, after `verify` passed, and under a folder that does not hold a `viewing.json` yet.

## What it writes

- `DIR/viewing.json`: the film's file, sha256 and length; the words heard in the final mix, each with start, end and probability; the sheets, each with its time range and the time of every cell; the tool and its version.
- `DIR/sheets/sheet-NN.jpg`: 4x3 frames, one per second, at whole seconds from 0 (frame 0 is the first cell, so a viewer sees the poster frame). A film of 30 s has three sheets.

## Reading the result

- The words come from the mix, so a line that music or effects cover is missing or wrong in the transcript. That is meant: a viewer loses it too. A person tells a lost line from a model mistake by listening at the time of the gap.
- A film with no speech gives an empty word list and a warning; the viewer then has the picture alone.
- Tone of voice, music mood and sound effects do not reach the viewer, only words and frames. A judgement of them is UNTESTED.
- The command needs `faster-whisper` and `jsonschema`; without a cached model it asks for `--download-model` once, as `ffkit captions transcribe` does.

## What comes next

The dramaturgy plugin's `drama-review` runs the viewer round on this folder: the key, the blind viewers, the grading and the report (its `references/viewer.md`).

## Error handling

- `the viewing document breaks film-viewing`: the message names the field or the time; the cause is the transcript or the probe, so check the master with `ffprobe` first.
- `needs a picture, a soundtrack and a length`: the file is not a finished film; render it with sound.

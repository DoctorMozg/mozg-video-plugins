# Where a song sings, and the beats that come with it

Provenance: `dvr-analyze-music --vocals` is committed in the plugin (`src/dvrkit/vocal_activity.py`, `vocals.py`, `song_analysis.py`) and tested on fakes and synthetic signals. One run by hand on 2026-11-05 used a synthetic 24 s file (a steady tone standing in for a voice in three spans); its output is quoted below. The same day one sung song of 160.5 s went through it, its vocal separated by htdemucs. One song is nearly all the real material behind these rules: each is measured on it at most, and UNTESTED beyond it. On 2026-11-19 a second song (htdemucs stem, 145.6 s) gave span starts within 0.07 s of its hand-timed lyric lines on a 45 s excerpt, and 4 more songs without known spans gave 0 to 2 short spans on silent stems and spans of 28 and 20 s on a leaky separation of an instrumental at -42 dB. The beats, downbeats and hits are not measured by this plugin any more: `ffkit beats` of the ffmpeg-render plugin measures them, and `dvr-analyze-music --beats` only reads its file.

## What it gives

| Option                                  | Reads                                     | Gives                                                                                             |
| --------------------------------------- | ----------------------------------------- | ------------------------------------------------------------------------------------------------- |
| `--vocals --stem FILE`                  | The song's own vocal stem                 | Spans of voice in seconds                                                                         |
| `--vocals --separate [--vocal-out WAV]` | A vocal that htdemucs draws from the song | The same spans; the separated vocal as a new WAV when asked                                       |
| `--beats FILE`                          | The file that `ffkit beats SONG` wrote    | Its beats, downbeats and hits, shown and passed on; refused when the file is of another song      |
| `--out FILE`                            | What the options above hold               | A song analysis (contract 0.2.0), checked before it is written; voice spans and beats in one file |

Each takes one song. `--plan` and `--bpm` become optional with `--vocals` or `--beats`; with them, the plan's section measurements run as well, and the bars come from the downbeats of the beats file, else from the 4/4 energy rule. Nothing is overwritten: `--out`, `--json` and `--vocal-out` must be new and must differ. Exit status 0 every file measured, 1 some file not, 2 nothing reported.

## Voice spans

A stretch of voice is one whose level (RMS over 0.05 s) is within 26 dB of the stem's 95th percentile, within 12 dB of the 95th percentile of the 5 s either side, and above -50 dBFS. Pauses up to 0.5 s are joined, and spans under 0.8 s are then dropped. The rule of the 5 s around is there because the song-wide one alone made the sung song one span, 4.4 to 158 s: its pauses fell 12 to 34 dB under the singing beside them and never under the song's threshold. The 12 dB, the 5 s and the 0.5 s were chosen on that song. A stem that comes with the song is read as it is. Without one, `--separate` runs htdemucs (Demucs v4) on the CPU; `htdemucs_6s` is refused by name.

```bash
ffkit beats /abs/song.wav --out /abs/beats.json
dvr-analyze-music /abs/song.wav --vocals --stem /abs/vocals.wav --beats /abs/beats.json --out /abs/song_analysis.json
```

On the sung song (the spans line cut short here):

```text
song.wav: vocal activity heard in vocals.wav (the stem)
  spans     19: 4.450-6.250, 6.850-10.950, 11.900-15.650, ..., 147.650-157.850 s
  levels    loud voice -12.7 dB, threshold -38.7 dB and 12 dB under the loud voice of the 5 s either side (rule measured on one song)
```

Against the word timings `dvr-transcribe` heard in the same stem, 6 of the 9 gaps of 1 s or more between words hold a pause (one of 7 s holds three, with wordless singing between them). The other three hold voice: twice a vowel sung on through the gap at -16 to -19 dB, once a 0.6 s dip broken by one 50 ms window. Ten more pauses of 0.55 to 0.85 s fall elsewhere, eight of them where the transcript runs words together. Every pause of the 18 sits 15 dB or more under the singing around it (its median level against the 95th percentile of the 5 s either side). So the spans miss a line end the singer bridges, or one shorter than 0.5 s, and they run on there; a pause they do show is quiet in the stem.

The synthetic stem gave its three spans back to the millisecond. The same file through `--separate` took 54 s of wall time on this machine's CPU for 24 s of sound, and found no voice: htdemucs did not take a steady tone for a voice, which is right for a separator and says nothing about a sung line. Read the spans against the song before cutting to them.

## Beats, bars and hits

Not measured here. `ffkit beats SONG --out FILE` (the ffmpeg-render plugin, installed with the suite bundle) finds the beats and the first beat of each bar, with Beat This! when it is installed and its weights are in the cache (`dvr-doctor weights --fetch beat-this-final0` fills it) and a numpy tracker otherwise, and ranks the bars by onset strength for the hits. Its file is the same song-analysis shape. `ffkit music fit` adds the sections of a track and a bed plan. How each tracker was measured is in the ffmpeg-render plugin's `ff-montage` skill, `references/beats-and-fit.md`. When only davinci-resolve is installed there is nothing here to measure beats with: install ffmpeg-render, or bring a beats file in the song-analysis shape from elsewhere.

`--beats FILE` reads that file, checks it against the contract and against the sha256 of the song, and refuses one made from another song. It copies `beats_s`, `downbeats_s`, `hits_s`, `hits_share` and the tools that made them into the `--out` file, so that one file can carry the voice spans and the beats for `dramakit brief song`.

## Using the numbers

- An insert on an accent: the `hits_s` of the beats file, each a downbeat in seconds of the song file. A cut on the beat: the beat times are seconds of the song file. Placed at an offset on the timeline, they move with it; a stretch or trim of the song moves them off (`duck-bed.md` has the same rule for duck windows).
- A duck under the voice of a song: the voice spans. A cut that waits for a sung line to end: a pause between spans, and where the singer may bridge the line end, the word timings of `dvr-transcribe` on the separated stem (`resolve-captions`). Read both against the song before cutting.
- `dvr-transcribe --check MANIFEST --separate` uses the same separation for a sung lip-sync line under music when the manifest names no vocal stem (`resolve-captions`). Sung means the shot is marked `song_sync` in the manifest (its take was made against the song), not that its voice stem is still `planned`: a lip-sync line of any other shot is heard in its own take, whatever the status of its voice stem.

Packages: `numpy` and `jsonschema` always; `demucs` for `--separate`. Weights come from the per-user cache, fetched on first use and checked by size and SHA-256 (`dvr-doctor weights` lists them). The htdemucs weights state no licence; their maintainer calls it not clear.

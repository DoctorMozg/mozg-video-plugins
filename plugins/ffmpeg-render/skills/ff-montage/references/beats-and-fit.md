# Beats and fitting a cut to a song

```bash
ffkit beats SONG --out SONG.json
ffkit beatfit MANIFEST --beats SONG.json [--scan SCAN.json ...] --out NEW.json [--effects-out FX.json]
ffkit render NEW.json --out DIR [--effects FX.json]
```

`beats` writes the `song-analysis` shape (`beats_s`, `downbeats_s`, `hits_s`, `hits_share`, and `method.beats` naming the tool), which `dvr-analyze-music --beats FILE --out` of the davinci-resolve plugin carries over beside a map of the voice, so `beatfit` reads either. Given several `--beats` files it uses the first and says which; with none it refuses and prints the command. Nothing is overwritten and the input manifest is never touched.

## Trackers

`--tracker auto` (default) runs Beat This! when torch, beat-this and its checkpoint are present (`ffkit doctor weights` shows the cache; `ffkit doctor weights --fetch beat-this-final0` downloads the checkpoint once, 81 MB, only on the user's yes, and the cache is shared with `dvr-doctor weights` of `davinci-resolve`, so one fetch serves both); otherwise it says so on stderr and uses a numpy tracker (spectral flux, a tempo prior around 120 bpm, dynamic programming; `--meter` sets beats a bar, 4 by default). `--tracker beat-this|numpy` forces one. The file names which one made it.

Measured against Beat This! on four 26 s generated songs of one track family, beats within 70 ms: F-measure 0.96, 0.97, 0.97 and 0.86. The numpy tracker keeps a beat going through quiet passages, trims the last beat or two, assumes a steady tempo and a fixed meter, and needs a bass accent for the downbeat. On synthetic drum tracks (2026-11-19) a 3/4 bar needs `--meter 3` for its downbeats and a tempo change defeats the numpy tracker (F 0.69; Beat This! 0.99); other real styles are UNTESTED.

## What beatfit does

It works in whole frames of the manifest's rate and re-times only what the takes hold.

1. Snap: each cut moves to a beat within `--within` frames (8) by lending frames, so the film keeps its length and what each frame shows is unchanged. A downbeat or hit is preferred at a scene change. A cut that cannot move is reported with the reason: no beat in reach, a handle too short, a source cut in the way (needs a scan), a neighbour with nothing to lend.
1. Land action: with `--scan`, the strongest peak in a shot slides onto a beat inside the shot, within the take's handles and never across a source cut. A peak within 0.4 s of the start opens the window 2 frames before its onset. A peak farther than `--land-within` frames (12) from every beat is left; when handles forbid a slide, a constant speed within 0.8x and 1.25x is written to `--effects-out` as a `speed-ramp`, so that file must go to `render`.
1. Pace: with the song's audio (named in the analysis, or `--song`) each bar gets a loudness and the length the music asks of a shot runs from 1.5 times the median in quiet bars to 0.6 times in loud ones, with a seeded variation. No shot is invented: a shot far longer than the music asks is listed as a place that wants more cuts. `--no-pace` skips this.

The song's second 0 is placed from the manifest's one music stem that belongs to no shot, else 0; `--offset` overrides. The new manifest has the id with `-beatfit` and differs only in the windows of changed shots.

## Measured and not

One generated song and eight windows of a 41 s clip: 7 of 7 cuts snapped with Beat This!, 6 of 7 with numpy; 5 peaks slid or opened on, one left. Audio-loudness peaks stood in for a picture scan. UNTESTED: peaks from a real picture scan, and whether the fitted reel looks better than the unfitted one, which no one has watched. Heuristics throughout: the bonuses, radii, speed bounds and pace curve.

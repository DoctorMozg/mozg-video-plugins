# Example: a speech-led product reel

One optional structure among others, never a default: a reel from one phone clip where the speaker talks to the camera, a few items are shown one bar each, and a teaser closes. It was accepted once by one owner on one reel; as a general rule it is UNTESTED. Every level, length and count below is a parameter to change, measured or chosen once, not a requirement. Any footage, language or genre can use a different structure with the same format.

## The structure

| Part (example levels)    | Length                            | Picture                                                           | Bed                                             |
| ------------------------ | --------------------------------- | ----------------------------------------------------------------- | ----------------------------------------------- |
| Spoken intro             | about 13 s                        | about 5 jump cuts, punch-in on every other one, then a title card | -22 dB, under the voice                         |
| Montage                  | one bar for each product, about 8 | the product, a handwritten label on each, source sound off        | the music drops on the first montage cut, -4 dB |
| Teaser or call to action | a few seconds                     | the speaker talks again                                           | back at -22 dB                                  |
| Flashes                  | a few one-beat shots              | cut in between the montage shots                                  | the montage level                               |
| Goodbye                  | the last shot                     | lands on the final hit of the track                               | the montage level, then the fade                |

Pace: one cut for each bar was accepted on that reel (about 136 BPM there; take the tempo from the chosen track). Fit the bed to the shots with `ffkit beats` and `beatfit` (`beats-and-fit.md`), or pick `in_s` of the bed by hand so the drop falls on the first montage cut.

## Worked skeleton

File names are placeholders; times and frame counts are only the shape. The format, the fields and the render are in `reel-edit.md`. The phone chain is `voice_chain: "phone"` (what it does and how far it was measured is there as well: -14.1 LUFS and -1.3 dBFS peak on one phone source, UNTESTED elsewhere); it is for phone microphones only, leave it at `none` for other sources.

```json
{
  "schema": "ffkit-reel/1",
  "size": [1080, 1920],
  "fps": 30,
  "sources": { "phone": "clips/take.mov" },
  "shots": [
    { "id": "intro-1", "source": "phone", "in_s": 2.0, "frames": 90, "voice": true },
    { "id": "intro-2", "source": "phone", "in_s": 4.9, "frames": 75, "voice": true, "zoom": 1.15 },
    { "id": "intro-3", "source": "phone", "in_s": 7.6, "frames": 80, "voice": true },
    { "id": "intro-4", "source": "phone", "in_s": 10.4, "frames": 70, "voice": true, "zoom": 1.15 },
    { "id": "intro-5", "source": "phone", "in_s": 13.0, "frames": 75, "voice": true },
    { "id": "item-1", "source": "phone", "in_s": 20.0, "frames": 54, "voice": false, "effect": "flash-in" },
    { "id": "item-2", "source": "phone", "in_s": 23.0, "frames": 54, "voice": false },
    { "id": "flash-1", "source": "phone", "in_s": 40.0, "frames": 14, "voice": false, "effect": "flash-in" },
    { "id": "teaser", "source": "phone", "in_s": 60.0, "frames": 120, "voice": true },
    { "id": "goodbye", "source": "phone", "in_s": 70.0, "frames": 40, "voice": true }
  ],
  "beds": [
    { "file": "music/bed.mp3", "in_s": 0.5, "from_s": 0, "to_s": 13.4, "gain_db": -22 },
    { "file": "music/bed.mp3", "in_s": 14.0, "from_s": 13.4, "to_s": 40, "gain_db": -4 },
    { "file": "music/bed.mp3", "in_s": 54.0, "from_s": 40, "to_s": 44, "gain_db": -22 }
  ],
  "captions": { "file": "reel.ass", "fonts_dir": "fonts" },
  "voice_chain": "phone",
  "fade_out_s": 0.5
}
```

Use as many `item-N` shots as there are items (about eight on that reel); the skeleton shows two. Bed sections must cover the reel back to back (the shot lengths decide `to_s`), and the last section ends on the track's final hit.

## What the format does not carry

- The title card of the intro and the handwritten product labels are not in `ffkit-reel/1` ("Titles and labels are not in the format yet"). They are made as burned graphics or in the `.ass` file the user supplies, never typed into a caption file by guessing.
- The beds must be licensed (hard rules): a track with a licence the user can show, or a generated bed.

## Check

`ffkit plan reel.json`, then `ffkit render` and `ffkit verify` as in `reel-edit.md`. Look at the frames at the first montage cut and listen to the bed change at the drop: whether the structure works for another speaker, language or subject is UNTESTED.

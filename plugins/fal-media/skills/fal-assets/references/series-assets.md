# Series assets

A series keeps files it makes once and every episode reuses: a theme, a sting, a sound, a voice. `fal-assets` makes the file, `falkit` fetches and checks it, and `dramakit series library add` (the dramaturgy plugin) records it in the series bible. A file that is not recorded is not in the library and the next episode will make it again.

| Item                   | Request kind and endpoint                                                        | Recorded with                                                                    |
| ---------------------- | -------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Theme, sting or bed    | `music`, `fal-ai/elevenlabs/music` (or `elevenlabs/music/v2.5`)                  | `library add music FILE --id ID --role theme\|sting\|bed [--rights TEXT]`        |
| Sound effect, ambience | `sound`, `fal-ai/stable-audio-25/text-to-audio`                                  | `library add sounds FILE --id ID --kind sfx\|ambience [--place PLACE]`           |
| Voice                  | `speech`, `fal-ai/qwen-3-tts/voice-design/1.7b`, then `clone-voice/1.7b` (below) | `library add voices --id ID --character ID --profile qwen3_tts --embedding FILE` |

Every `library add` also takes `--words "..."` (the owner's yes to this write, quoted as it was said), `--made-by` (the plan and request id) and `--series DIR`. No words, no write.

## Make it once

1. Read the library of the bible (`dramakit series show`, or `library` in `series/bible.json`). An item that is listed is used by its id, never made again: `falkit plan check` stops a request whose `links.asset_id` names a library music or sound item, and a plan that makes one item in two requests.
1. Write a plan of the assets alone, with `series` set to the series id and the bible file, one request per item, `links.asset_id` the id the item will have in the library, and `out` a folder of the film (`fal-plan`). The plan check and the estimate come before any call (steps 3 and 4 of the skill).
1. Run it (`fal-run`), then `falkit fetch --plan PLAN --step ID`. Listen to the file or open it; `ffprobe` gives its length and codec. A music call bills per started minute and is not deterministic: plan two or three takes of a theme and let the owner choose by ear.
1. Ask the owner which take is kept, quote the answer, and run the `library add` of the table with it as `--words` and the plan and request id as `--made-by`. Then `dramakit series check`: it fails if a recorded file is missing or its bytes changed.

## A theme or sting

- Instrumental, with `music_length_ms` named (`speech-and-music.md`). The theme is the series' own sound, so its length is the one an episode needs: a bar that fits the opening, not a whole track.
- `dramakit` measures the length and the loudness of the file it records; the numbers are read from the file, never typed from the estimate.
- A theme returns in episodes. A new theme per episode is a new item with its own id and the owner's yes.

## A sound

- `seconds_total` named, whole seconds from 1 to 190. An ambience belongs to a place of the bible (`--place`); an effect belongs to none.
- Whether the model keeps out the voices and the music a prompt says no to is UNTESTED: listen before the file is recorded.

## A voice

- A designed voice: `voice-design/1.7b` makes a preview line from the description in `prompt`; the owner hears it and approves one. `clone-voice/1.7b` takes that line as `audio_url` and returns the speaker embedding, a `.safetensors` file. `falkit fetch` keeps it hashed (no sound check); the fal link is said to expire after about 7 days (UNTESTED), so fetch it before anything else.
- Record the embedding, and the approved line as `--reference-line FILE` when later lines are to be compared with it. At least one of the two files is required.
- The speech endpoint reads the embedding through `speaker_voice_embedding_file_url`, ignores `prompt` once it has one, and cuts a long line at `max_new_tokens` (`speech-and-music.md`). Upload the kept file under the consent rule before it goes into a request.
- A clone of a real person's recording is that person's voice. The owner's yes and the person's own recorded consent come first, and the bible carries the consent on the character (`person`). A library voice of a person without it is refused by `falkit upload` and `plan check`.
- A MiniMax `custom_voice_id` is not a series voice: fal may let the id expire, and a library voice is a file.

# Interview

<!-- toc:start -->

## Contents

- Take stock
- Rounds
- The two questions asked every time
- The inserts question
- Choices come from the data
- The generator
- Resolution
- The palette
- The style family
- The register
- The music video
- The film folder
- No idea yet
- An ad
- Special inputs
- Run state
- Hand-over

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

## Take stock

Read the request and every file it names once. Sort each field of `brief` into one of five piles before the first question.

| Pile                                | Fields                                                                                                                                                                                                                 | Move                                                    |
| ----------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| Settled by the request or the files | runtime, platform, audience, claims, the clip list, the song file, a lyric file, a script file                                                                                                                         | Write it down. Ask nothing.                             |
| Proposable from the data            | family, structure_template, text_mode, tone, register, style_line, palette, style_family, aspect_ratio, generator_profile, voice_profile                                                                               | Propose a default. The user corrects it in the draft.   |
| Asked with its price                | resolution (generated and mixed)                                                                                                                                                                                       | Ask with the price of each value ('Resolution').        |
| Asked by name                       | film_folder                                                                                                                                                                                                            | Propose the title in CamelCase; the user may rename it. |
| Only the user can say               | idea, audience, outcome (what the viewer should feel or do), claims and their sources, constraints, disclosure, wordless, youngest_viewer_age, and for an ad call_to_action, its link, legal, brand, versions, aspects | Ask. If the user cannot say, record a gap.              |

Say the sorting in one message before asking. Example:

```text
Settled: 45 s, vertical, a children's channel.
Proposed from the data: family narrative, template one-act@1.
Named: film folder PaperBoat, the title in CamelCase; say if it should read otherwise.
Open: the idea in one sentence, speech, the youngest viewer's age.
```

## Rounds

At most two question turns come before the first draft.

1. **Open questions, plain chat.** Only what is still missing among the idea, who watches and what the viewer should feel or do. One message, at most three short questions, each with the answer that would otherwise be assumed, and one line more for the limits: what must be in, what must stay out, brand rules, files to use ('none' is the answer assumed). Skip the turn when the request answers them. End the turn and wait.
1. **One `AskUserQuestion` call** with the choices only the user can make: up to four questions, two to four options each (the limits of the tool in 2026-10, UNTESTED here; the tool's own schema wins). The recommended option goes first and its label ends with "(Recommended)". The user can always type another answer.

Fill the call from this list in order and skip what is settled. The first two are never skipped.

1. Speech, which sets `wordless` and `text_mode`.
1. The youngest viewer's age.
1. Inserts, which sets `inserts` ('The inserts question'). It is asked of every family and skipped only when the request already says how many close details to cut in.
1. Runtime, only when unsettled. Offer lengths inside the range printed by `dramakit data show family runtime_s` for the family. Once the package exists, `dramakit gates <package>` says whether the brief is approved on its own or with the beats.
1. Platform, only when unsettled. The name is the platform in snake_case, as the user's editing tools know it (`instagram_reels`, `youtube_shorts`, `tiktok`). No check in this plugin reads the field. A user with no platform gets the value `unspecified` and an assumption.

A generated or mixed piece also asks `resolution` ('Resolution'), and `palette` when the request speaks of black and white or of a muted look ('The palette'). A music video asks its silent head and tail in place of runtime and platform: the song settles the runtime ('The music video'). The call keeps four questions and resolution keeps its slot: past four, platform is left out and goes into the draft as `unspecified` with its assumption, then palette goes in as proposed with its assumption, then the inserts go in as `key_moments` with theirs. The user can change any of them at G1.

Everything else is proposed in the draft. A third turn is allowed only to unblock a field that has no sane default, such as a claim that must be true. Any other open field becomes a gap.

A user who says "you decide" delegates a craft choice: decide, and record `<field>: <value> chosen by the assistant at the user's request` in `assumptions`. A fact only the user has (a claim, an audience, a product name) is never delegated: it becomes a gap.

## The two questions asked every time

Both are asked even when the request seems to answer them. The request's reading goes in as the recommended option, so a settled answer costs one click. In a prompt trial of 2026-08-16, 5 of 9 treatments written under new dramaturgy rules held no quoted line, an unwanted side effect of the rules "at most two speakers" and "the need is never spoken".

**Speech.** Read the three bands of the family first: `dramakit data show family speech_band`. Put the band of each text mode into the description of its option, as `<low>` to `<high>`.

```text
header: Speech
question: Should anyone speak in this video?
options:
  Nothing spoken   - no narration, dialogue or lip-sync at all
  Picture leads    - a few spoken lines, <low> to <high> words a minute
  Balanced         - <low> to <high> words a minute
  Voice leads      - <low> to <high> words a minute
```

Recommended: the option the request points at (a silent film, a video "with no dialogue"). Otherwise `balanced`, and "Nothing spoken" for the music-video family, where every band is the same. The plugin has no data row for a default per family, so this default is read off the `speech_band` rows and is UNTESTED.

| Answer         | wordless | text_mode      | voice_profile                                                                  |
| -------------- | -------- | -------------- | ------------------------------------------------------------------------------ |
| Nothing spoken | `true`   | `visual_first` | left out, with the assumption `voice_profile: left out, the piece is wordless` |
| Picture leads  | `false`  | `visual_first` | set                                                                            |
| Balanced       | `false`  | `balanced`     | set                                                                            |
| Voice leads    | `false`  | `speech_first` | set                                                                            |

A footage piece whose only sound is the clips' own sound leaves `voice_profile` out and says so in `assumptions`.

An answer that contradicts the request (nothing spoken, for a request with a narrator) is followed once by one sentence in the reply that names what it removes. Then the run goes on with the answer.

**Youngest viewer.** The caption speed of SND-006 follows the age (`dramakit rules show SND-006`).

```text
header: Viewer age
question: How old is the youngest person this video is made for?
options:
  Preschool, about 5        - recorded as 5
  Primary school, about 9   - recorded as 9
  Teenagers, about 14       - recorded as 14
  Adults only               - recorded as 18
```

An age the request names goes first, as its own option and marked "(Recommended)", in place of the nearest one. When the request points at no age, no option carries the mark. An age the user types wins over every option. A vague answer ("the whole family") gets one follow-up in chat. If the user still names no age, leave `youngest_viewer_age` out and record `youngest_viewer_age: [BRIEF GAP: the user named no age; captions get the adult speed]`. A young age is a reason to ask once what must not appear; each answer goes to `constraints` as one line that a later stage can test (`brief-fields.md`, 'Constraints').

## The inserts question

An insert is a short close shot cut over the picture of a longer one, so it adds no time (`<plugin>/skills/drama-shots/references/inserts.md`). How many the film holds sets how many pictures it needs and how many takes are paid for, in every family: a talking piece cuts to the hands or the prop at a break of the voice, a story piece to the key action of a beat, a music video to a hit of the song.

```text
header: Inserts
question: How many close inserts should cut into the main shots?
options:
  At key moments  - a few, each on a moment the piece marks: a break of the voice, a key action, a hit of the song
  None            - the main shots carry the piece alone
  Dense           - about one for every 5 s of the main line
```

Recommended: the option the request points at, else `At key moments`, the plugin's own default and UNTESTED. The answer is `brief.inserts`: `key_moments`, `none` or `dense`, written every time, so the question is answered and not left to the default. Nothing goes to `constraints`; the shots stage holds the package to the answer. Left out of a full call, the default goes into the draft with an entry such as `inserts: key_moments proposed; none or dense at G1`.

## Choices come from the data

| Field                            | Command                                      | What to offer                                                                                                                                                                                                                                                  |
| -------------------------------- | -------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| family                           | `dramakit data show family runtime_s`        | The five names printed there, with the purpose column of `brief-fields.md`.                                                                                                                                                                                    |
| runtime_s                        | the same command                             | A length inside the range printed for the family.                                                                                                                                                                                                              |
| structure_template               | `dramakit data list template`                | Templates whose line names the family, with the description as printed.                                                                                                                                                                                        |
| generator_profile, voice_profile | `dramakit data list profile`                 | The `generator` and `voice` lines. With one profile of a kind, state it and do not ask; the generator has two ('The generator' below).                                                                                                                         |
| text_mode bands                  | `dramakit data show family speech_band`      | The three bands of the family.                                                                                                                                                                                                                                 |
| aspect_ratio, resolution         | `falkit schema minimax/h3-max/text-to-video` | The allowed values of `aspect_ratio` and `resolution` (fal-media plugin, offline, from the pinned schema; `bytedance/seedance-2.5/text-to-video` for `seedance-2.5@1`). Without `falkit`, ask and record `<field>: <value> unconfirmed against the generator`. |

A name that no command printed is neither offered nor written. A footage-only brief has no generator limits: `resolution` is the timeline size.

## The generator

A new brief is offered `h3-max@1`, and `seedance-2.5@1` stays a choice. The stock message names both with the one difference that can change the idea, and nothing is asked unless the idea turns on it. The entry reads `generator_profile: h3-max@1 chosen by the assistant, the default generator`, or `chosen by the user` when the pick is theirs.

- **Speech on screen.** The row `h3-max/speech_audio` is false: H3 takes the voice file as target audio, which its reference endpoint does not take, so a lip-sync shot there opens on a first frame or sends no plate (SHT-014), and no clip of the plugin has shown speech that way (UNTESTED). A voice-over works on both. An idea that turns on a character speaking with moving lips is offered `seedance-2.5@1` beside it.
- **Tiers.** The resolution labels differ (`dramakit data show profile <profile>/resolutions`), so `resolution` is read for the generator chosen and never copied from another brief.
- **What was measured.** Limits measured on Seedance 2.5 alone are skipped on an `h3-max@1` brief, and each `skipped` line of `dramakit check` says so. The row `h3-max/likeness_filter` records no probe, so the first shot with a person goes alone as a probe.

A later change of generator is a revision of the brief: `resolution` and `aspect_ratio` are read again for the new generator, and the shots, planned to the old clip window, are named as stale in the hand-over.

## Resolution

`resolution` is the one choice of the brief that sets the price of every take, and the fal plan and the Resolve manifest are both written from it, so it is settled at G1 and never left for `fal-plan` to decide. A change after G1 is a revision of the brief: G1 again, a new export of the package and G5 again, because every request and the size of the timeline change with it.

Ask it in the `AskUserQuestion` call with the price per second of take at each value the generator allows. `falkit estimate --endpoint <endpoint> --input-file <file>` prices one request offline; a file that asks a 10 s take at one value, such as `{"prompt": "x", "duration": 10, "resolution": "1080P"}` for `minimax/h3-max/text-to-video`, gives the price of 10 s at that value (measured 2026-11-01: $0.08 a second at 768P and $0.16 at 1080P). Say the runtime times that price as a floor, since takes run longer than the piece and some are made twice. Without `falkit`, ask without prices and record `resolution: <value> chosen by the user, unpriced`. The entry reads `resolution: 1080P chosen by the user at G1, $0.16 a second of take against $0.08 at 768P`.

## The palette

`palette` says whether a picture without colour is the film's own choice. `monochrome` is a film that is black and white, or nearly, by design, people included, so a check of lost colour in a plate stands down. `colour` is every other film, however muted its look: skin, clothes and props keep their colour. The words of `style_line` never set it, because a near-monochrome look in colour is the case where a plate edit can turn skin grey without anyone asking for it.

Propose `colour` and write it, so the user sees it at G1. When the request speaks of black and white, monochrome, desaturated or muted pictures, ask instead, header `Palette`, options `Colour, muted look` and `Monochrome`, the reading of the request first and marked (Recommended). Left out of a full call, the proposal goes into the draft with an entry such as `palette: colour proposed, the near-monochrome look stays in the style line; monochrome only if no colour should survive`.

## The style family

`style_family` names what the pictures are made to look like: `live_action` (filmed, or made to look filmed), `animation_2d` (drawn or cel animation), `animation_3d` (rendered computer animation), `stop_motion` (puppets or models shot frame by frame), `painterly` (painted or illustrated, such as watercolour or oil) or `mixed` (more than one, such as live action with drawn parts). The export copies it to the `medium` each picture and take shows, so the judge of the medium can tell a fault from the film's own look: grain and pores in a drawn film, flat cel shading in a filmed one.

Propose it with the `style_line`, from the medium that line names, and write it, so the user sees it at G1: 'photographed like a calm documentary' is `live_action`, 'watercolour washes on rough paper' is `painterly`. The family never replaces the words of the style line, which every prompt still carries. A look that sits between two families, such as a paper-cut look, is proposed with an entry that names the other reading, such as `style_family: animation_2d proposed for the paper-cut look; stop_motion if it is to look shot from paper models`. A footage brief is not asked: its clips keep their medium.

## The register

`register` names the pace the piece plays at, from a closed list of five, and sets the band of seconds every shot holds on screen: `dramakit data show family registers` prints the base, the shortest and the longest hold of each, and TIM-018 holds the shots to it at the shot stage (`drama-shots`). It is optional. A brief without one is checked as before, and `dramakit brief missing` prints it as `not asked`, so no entry explains its absence.

Propose it only when the tone the user gave matches one. The pairs below are the plugin's own reading of tone words, UNTESTED:

| Register    | A tone that matches                               |
| ----------- | ------------------------------------------------- |
| `elegiac`   | mournful, a farewell, a loss looked back on       |
| `reverent`  | awe, quiet respect for a place, a person, a craft |
| `dreamlike` | a dream, a lullaby, a memory that drifts          |
| `wry`       | dry, deadpan, ironic                              |
| `urgent`    | tense, a chase, a countdown                       |

A tone that matches none ('tender', 'playful', 'proud') gets no register: a band forced onto it would hold every shot to seconds nobody chose. A register the user names in their own words ('keep it urgent') is theirs and is written as such.

The register is not asked in the call. It goes into the draft with its band, so the user sees at G1 what it does to the cut, in an entry such as `register: wry proposed for the dry, deadpan tone; every shot then holds 1 to 4 s on screen, a key shot at least 2 s`, read off the command above. On `seedance-2.5@1` every hold of `urgent` and most of `wry`, and on `h3-max@1` most of `urgent`, are shorter than the shortest take the generator makes (`dramakit data show profile <profile>/clip_window`), so those shots become windows of longer takes and the price follows the takes, not the runtime: the draft says so when it proposes either. A change of register after the shots are planned is a revision of the brief, and the hand-over names the lengths as stale.

## The music video

A music video asks two questions of its own in the call, after the two asked every time. Both shape the cut, and neither can be read off the song.

**Silent head and tail.** Picture before the first bar or after the last is a choice of the film, not of the file.

```text
header: Open and close
question: Do the pictures start and end with the song?
options:
  With the song         - the first frame on the first bar, the last on the last
  Silent head           - pictures before the first bar; type the seconds
  Silent tail           - pictures after the last bar; type the seconds
  Silent head and tail  - type the seconds of each
```

Recommended: the option the request points at, else `With the song`. A silent stretch is a section of `brief.song` with `"silent": true`, the first or the last, and the file holds its seconds, so `runtime_s` stays the length of the file (PKG-013). A file without that silence is padded into a copy beside it, never over it, and `brief.song` records the copy and its length: `ffmpeg -i song.wav -af "adelay=3000:all=1,apad=pad_dur=2" song_padded.wav` adds 3 s before the song (milliseconds) and 2 s after it (seconds); a 10 s file became 15 s on ffmpeg 6.1 on 2026-11-02. A silent option picked without seconds gets a length proposed in the draft, as an assumption the user corrects at G1.

**The voice of the song.** The call has no room for it. A vocal file the user sends with the song, the voice alone as the mix project exports it, is recorded as `brief.song.vocal_stem`: `{"file": "../Refs/vocals.wav", "sha256": "<what sha256sum prints for it>"}`, a path like `file`. The export carries it to the assembly manifest, where the speech check reads a lip-sync window under the music from it, and refuses a stem whose file is gone or whose bytes no longer match the hash (exit 2): a stem the user sends again is recorded again. A stem runs in the seconds of the song, so a song padded for a silent head or tail needs its stem padded the same way. Without a stem the draft says so in `assumptions`, such as `vocal_activity: not measured, no vocal stem was sent; a stem, or a separation by a model whose weights licence is not clear, at G1`. A separation is the user's pick only, and a vocal the model draws out stays out of `vocal_stem`, which holds the user's file alone. A piece where no face sings or lip-syncs needs no map of the voice.

**The words of the song.** A lyric file the user sends, LRC lines with their times or plain text, is kept in `Refs/` as sent and recorded as `brief.song.lyrics_file`: `{"file": "../Refs/lyrics.lrc", "sha256": "<what sha256sum prints for it>"}`, a path like `file`. Only the path and the hash enter the package. No line of the words goes into the brief, a constraint, the script or a view, and the constraint that no lyric is written, transcribed or quoted stands. Lyrics pasted into the chat are not saved to a file, and no file is asked for: a lyric is never typed from listening. dramakit reads the words from the recorded file alone and refuses one outside the film folder or one whose bytes no longer hash to the record, so a lyric file the user edits is recorded again, hash and all.

**Measuring the song.** `ffkit beats` belongs to the ffmpeg-render plugin and `dvr-analyze-music` to the davinci-resolve plugin; neither needs Resolve running. They measure the file that `brief.song.file` names, the padded copy when there is one, once, into files that do not exist yet:

```bash
ffkit beats /abs/Refs/song.wav --out <film>/drama/song-beats.json
dvr-analyze-music /abs/Refs/song.wav --vocals --stem /abs/Refs/vocals.wav --beats <film>/drama/song-beats.json --out <film>/drama/song-analysis.json
dramakit brief song <package> --analysis <film>/drama/song-analysis.json
```

- `--vocals --stem` maps where the voice sings, heard in the stem; `--separate --vocal-out <new WAV>` takes the place of `--stem` when the user picked a separation; with neither, leave `--vocals` out. The rule that finds the spans matched the timed lyrics of one song (99 percent of the aligned singing inside the spans, span starts within 0.05 s of lyric starts, 3 stem files, 2026-11-19); other songs, speech-heavy or quiet vocals, and separated stems are UNTESTED, and the command says so.
- `ffkit beats` finds the beats, the first beat of each bar and the strongest bars, with the Beat This! model when its weights are in the cache and a simpler tracker otherwise, and names which one ran. `--beats` carries them into the analysis; with only one of the two plugins installed, run the one that is there. With them in the brief, PKG-019 holds each section start to a measured downbeat and not to a bar counted from `bpm`, which a song that drifts falls off; a `bpm` the user gave stays recorded.
- The models come from the cache that `dvr-doctor weights` lists; `dvr-doctor weights --fetch NAME` fills it.
- `dramakit brief song` holds the analysis to the song: another file is refused by its sha256 (`... analyse that file`), and so is a measure past `length_s`. It prints the fields as JSON, and they go into `brief.song` as printed, never retyped or rounded. `vocal_activity` absent means nobody measured; `[]` is a song with no voice.
- What reads them later: SHT-071 holds a shot that sings or lip-syncs to one stretch where the voice sings (`drama-shots`), and the bar lines of PKG-019 sit on the downbeats.

The frame rate of the delivery is no brief field: the assembly settles it.

## The film folder

The film folder holds everything made for one film: the package and its views in `drama/`, the files of the user in `Refs/`, and later the media, the Resolve work, the delivery and the review page. It sits at the top of the project, `<project>/<FilmName>/`, and is named at G1. Propose the title in CamelCase (a film called Night Bakery gets `NightBakery`) in the stock message, and the user may rename it in the draft.

The package is written at `<film>/drama/package.json` and `brief.film_folder` is `..`, since the value counts from the package file. A rename after the draft moves the folder and writes the new `Package:` line into the run states; the package keeps `..`.

## No idea yet

A topic or nothing at all ("make me a video"): offer three angles that differ in kind, not in wording. Each is one sentence that names a place, a role and a change. Vary at least one of: who or what the piece follows (a person, an animal, an object, a place), the change at its centre (a gain, a loss, a discovery, an arrival), and the register (comic, tender, tense).

```text
header: Angle
question: Which angle should the video take?
options:
  A night-shift baker      - the first loaf of the day is the only one that rises
  A paper boat             - a rain puddle is the whole sea
  A lighthouse keeper's cat - the beam stops turning and the cat must find out why
```

Roles, not names: naming belongs to `drama-bible`, and a given name picked here is a default nobody chose (`dramakit rules show CHR-008`). The user may pick, mix or reject, and the angle that stays is written to `idea`. After two rounds without a pick, a user who says "you decide" gets the angle with the clearest visible change, written to `idea` and recorded in `assumptions` as `idea: chosen by the assistant at the user's request`. Without that word, the run stops and says no brief can be written without an idea.

## An ad

An idea that sells a product or a service is family `ad`. Its extra fields are asked in turn 1, as one list beside the three questions, and every value is the user's: the plugin writes none of them.

1. **The one action** (`call_to_action.text`), such as 'Book a table tonight', and the address, handle or number it points to (`call_to_action.link`), each as the user typed it. No action given: write no `call_to_action` and the assumption `call_to_action: none given; no end card`. No link given: write no `link`; an invented address or a placeholder on a card is a false claim (PKG-021 refuses an end card without the action, and SCR-042 holds the script to that one action).
1. **Legal lines** (`legal`), such as terms or a disclaimer, each in the user's exact words under an id of its own. Never write, shorten or 'tidy' one; a line the user cannot give stays out, and the user is told the piece shows none (PKG-023 shows every line in every cut).
1. **The brand kit** (`brand`): name, logo file, colours as `#RRGGBB` with the main one first, font file and, with the logo, the clear zone of the user's brand guide: the padding on each side as a fraction of the logo's drawn height (`clear_zone`, a number from 0). Files are relative to the package file and are recorded as given; a kit part the user lacks stays out, and a clear zone is never guessed (PKG-022 refuses one without a logo). When the logo needs room, also write the limit in `constraints`: 'no plate, underline or text under the logo' (SHT-034). No series is needed.
1. **Cut-downs** (`versions`): the lengths wanted besides the master, each under an id (`s15`). A length is below the master and not below `dramakit data show family version_min_s` (TIM-024). Tell the user a cut-down is a selection of the master's shots with its own end card, so it generates nothing and costs nothing.
1. **Other aspect ratios** (`aspects`), each `W:H` and different from `aspect_ratio`. They are reframes of the master's takes, with no fal spend; say that a wide master loses the sides of a 9:16 frame, which `drama-shots` guards for the product.
1. **The product photo**, when the user has one: name the file in `constraints` as 'product photo: <file>' so that `drama-bible` starts every plate of the product from it.

The ad's budget line in the stock message names which of these the request settled and which stay open.

## Special inputs

**A script from the user.** Copy it unchanged to `<film>/drama/source_script.<ext>` and run `sha256sum` on the copy. SCR-035 reads UTF-8 text only (it prints `is not UTF-8 text` for a PDF), so a word-processor file needs a text export from the user first. Record `source_script` as `{"file": "source_script.<ext>", "sha256": "<64 hex>"}`: `file` is relative to the folder of the package, and the hash is of the bytes as the user supplied them. SCR-035 holds the script of the package to the words of that file, so no constraint repeats them. `idea` summarises the script in one sentence, no more. The hand-over to `drama-story` says that the beats come from this script.

**Clips or a song.** `footage-mode.md`.

**A fact said in a clip.** A line from a transcript becomes a claim only after one question in turn 1: may the video state it? Record the answer as `claims: <line> was read from <file> and confirmed by the user`.

**A real person or a brand character in the idea.** Say plainly that the generator's likeness filter may refuse the shot. Show `dramakit data show profile <profile>/likeness_filter` as it stands, with its dates, and record the user's choice in `constraints`: replace the person with an invented role, or keep the idea and accept the risk. Never suggest a rewording, an alias or a description meant to get a likeness past the filter.

**Content the policy of the generator restricts.** An idea that holds graphic violence or gore, harm to a minor, sexual content, hate, self-harm, or a real brand, a copyrighted character or an artwork in frame is raised in turn 1, before any beat exists, so that the user picks the staging while the story can still change. Show `dramakit data show profile <profile>/content_filter` as it stands, with its dates; a flagged input is refused and the refusal is not retryable. Offer the staging choices, the plugin's own advice and untested against refusals: the act off screen, the aftermath in place of the act, the act implied through sound or a reaction, a generic object in place of the brand or the character, a wider size. The other option is to keep the idea and accept the risk. Record the choice in `constraints` as a line that a later stage can test, and an accepted risk in `assumptions`. Never suggest a rewording, an alias or a description meant to get a shot past the filter.

**A thing the brief itself asks for.** A real brand, a real person's likeness, a real vehicle or a literal lyric image that the user's words ask for is recorded once in `brief.allowances`, so that no review round asks the same question again. Ask in turn 1 when the idea names one: the user says it in their own words, and the entry keeps them verbatim with the day. Each entry lists the rules it covers (SHT-035 for a brand, SHT-022 for a likeness, SHT-092 for a vehicle, SHT-076 for a literal lyric image, SHT-033 and SHT-061 where a place or a camera limit the user set causes the hit) and the thing it covers, an id or a phrase as the pictures name it. An allowance only turns a covered hit on that thing into an info note; a hit on another thing still fires, and a moving vehicle keeps its producibility warning, since generation has failed such shots (UNTESTED as a rule beyond that record). It does not lift the likeness or content flag: show it as it stands, as above.

**An episode of a series.** The brief of an episode is never started here. `dramakit series open`, run by `drama-series` on the owner's words, makes the episode's film folder (`episodes/e<NN>-<title>/` under the series folder) and writes its package: `package_id` `<series_id>-e<NN>`, `brief.film_folder` `..`, `brief.series`, and, word for word from the bible, whichever of `family`, `aspect_ratio`, `resolution`, `platform`, `language`, `style_line`, `palette`, `style_family`, `structure_template` and, when the owner stored them for the series, `wordless`, `text_mode`, `youngest_viewer_age` and `inserts`. Such a package is a first brief, not a revision, and the folder keeps the name `series open` gave it.

- No command reads that package until `mode`, `runtime_s` and `text_mode` are written: `dramakit brief missing` exits 2 with `brief.mode is missing`. Write those three first, then `brief missing` lists the rest (on the fiction example of the series-bible contract, 14 of 28 questions came answered, 2026-11-05).
- The copied fields are settled: never asked, never changed. That includes a speech, age or inserts answer the series stored: the question is asked only for a field the package still lacks, and the stored answer is the recommended option. The canon check of the series flags a brief whose style, palette or format differs from the bible, and a `runtime_s` outside the bible's runtime band; a change goes to the bible through `drama-series`.
- `brief.series` is written by `series open` alone; the idea, the outcome and the profiles are asked as for any film.
- When `series open` printed a `next:` line, propose it as the call to action (`brief.call_to_action`): the text names that episode by number and, where the line gives one, by title. The user approves or changes it at G1; CAN-018 reads it when the series sets `next_card`.

**A language other than English.** Version 1 writes English only (`brief.language` is `en` by contract). Say so before writing anything and offer to continue in English.

**A request to make something harmful, deceptive or private** (a real person's voice or face without consent, a fake endorsement): decline that part and say why, then offer the rest of the brief.

## Run state

The state lives in `.mz/task/<task>/state.md`; on a same-day collision add `_v2` to `<task_slug>`.

<!-- run-state:start -->

The first line is `schema_version: 2`. `Status` is `running`, `blocked` (an answer is awaited and has not come) or `complete`.

```text
schema_version: 2
Status: running
Phase: 1
Started: <ISO timestamp>
phase_complete: false
what_remains: [step names, in order]
Project: <slug>
Package: <film>/drama/package.json
```

Refresh `what_remains` after each step. At the hand-over set `Status: complete`, `phase_complete: true` and `what_remains: []`. A state that exists when the run opens is read and resumed from its next incomplete step, never started over.

<!-- run-state:end -->

Here `what_remains` starts as `[questions, package, checks, gate]`. At the hand-over add:

```text
## Decisions
G1: merged into G2 (runtime_s 45)
Speech: nothing spoken (wordless true)
Youngest viewer: 5
```

or `G1: approved 2026-10-25` above 60 s. A Reject writes `G1: rejected 2026-10-25: the idea is too big for 45 s` while the loop runs, and the approval replaces that line. `Phase` says the step to resume from, and every step is safe to repeat.

## Hand-over

Once the run state says `Status: complete`, send this message, then invoke with the Skill tool the first skill its `Next` line names that runs in this project (`dramakit gates <package>` lists the others under `not run in this project`). Invoke nothing when the run ends `blocked` (a gate left unanswered) or `aborted_by_user`, while a gate still stands on Reject, or when the user said stop; the message alone then ends the run.

The message holds:

```text
Brief stage done for <slug>.
Package: <film>/drama/package.json (<runtime_s> s, <mode>). View: <film>/drama/brief.md.
G1: merged into <set>, or approved <date>.
Next: drama-story (logline, premise, turning points and beats from this brief).
```

The hand-over never says 'approved' unless the run state holds an Approve answer.

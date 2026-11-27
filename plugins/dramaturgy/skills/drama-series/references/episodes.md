# Episodes

<!-- toc:start -->

## Contents

- The run of one episode
- Opening
- The cast of an episode
- Release and close
- Adopting a film
- The library
- Window and handbook

<!-- toc:end -->

`dramakit X`, `<plugin>`, `<series>`, `<episode>`, `<day>`, `<words>`, `<draft>` and `<package>` mean what they mean in `SKILL.md`.

## The run of one episode

An episode is one film made by the skills of a film, with the series beside each step. The folder is `<series>/episodes/e<NN>-<title>/`, the film-folder layout (`drama/`, `media/`, `resolve/`, `delivery/`, `review/`), and its package is `drama/package.json`.

| Step | Skill                                        | What the series adds                                                                                                   |
| ---- | -------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| 1    | `drama-series`                               | `open` makes the folder and the package with `brief.series` and the fields the bible fixes                             |
| 2    | `drama-brief`                                | writes the rest of the brief; the copied fields are never asked or changed                                             |
| 3    | `drama-story`                                | serves the slot of the window the episode fills, reads the canon of its first day, writes canon changes as story facts |
| 4    | `drama-bible`                                | `series cast` copies the series cast, places, props and current plates; guests and new states are the episode's own    |
| 5    | `drama-script`, `drama-shots`, `drama-audio` | as for any film                                                                                                        |
| 6    | `drama-package`                              | drafts `series_delta`, takes a canon round, exports only past the canon gate                                           |
| 7    | `fal-media`, `davinci-resolve`               | plates, takes and the cut; the plan and the manifest carry the series, so spend and the look follow it                 |
| 8    | `drama-series`                               | `release` after delivery, `close` on the owner's words                                                                 |

The commands of the two ends, in order:

```bash
dramakit series open <episode> --day <day> --words "<words>" --series <series>
dramakit series cast <package>
dramakit series release <episode> --package <package> --words "<words>" --series <series>
dramakit series close <episode> --words "<words>" --series <series>
```

## Opening

`open` takes the episode's number in release order and the story days it covers (`--day 9`, or `--day 9 --to 11`; a moment within a day is written `9.2`). It records the episode as `open` in the bible with its story time, makes the folder and writes `package_id` `<series_id>-e<NN>`, `brief.film_folder` `..`, `brief.series` (the series id, the episode, the bible's path from the package, the story time and the sha256 of the bible) and, word for word from the bible, the family, aspect ratio, resolution, platform, language, style line, palette, style family and structure template it sets. It refuses an episode that is open, released or closed, and a folder that exists. When the bible lists the episode after it, `open` prints `next: e<NN> '<title>'`, and says so when `format.next_card` is set: `drama-brief` proposes a call to action that names it, the user approves it at G1, and the canon check holds the episode to it. The owner sets `next_card` with the rest of the format.

Every write of the bible (a plate recorded, another episode closed) makes the sha256 that an open episode recorded stale. A stale sha changes nothing by itself: canon is read from the bible as it stands, and the export holds the episode to the bible its canon round judged. `dramakit series check` names each open episode whose sha is stale (and fails on an open episode whose package cannot be read), and `dramakit series resync N` writes the current sha into the package of open episode N, changes nothing else in the package and lists what the bible changed since, read from its history. A released episode is not resynced, since its package is recorded by its bytes.

The package is a brief and nothing else. `mode`, `runtime_s` and `text_mode` are written by `drama-brief` first, and only then does a command read the package. `runtime_s` must fall inside the bible's runtime band.

## The cast of an episode

`series cast` copies the bible's cast, places and props word for word, without the parts that hold canon over time, and adds each library plate of the state a subject is in over the episode's story days as an asset with source `library`. A copy made before is replaced, and the episode's own records and assets stay. A character who has exited or died as of the episode's start is left out, and a line `left out <id>: exited as of day N` says so; one is kept when the episode is set before the exit (a flashback) or when its `series_delta` returns the character, and a dead one comes back only by a retcon. `drama-bible` then drops what the episode never shows and adds guests (`<plugin>/skills/drama-bible/references/cast-and-names.md`, 'An episode of a series').

`series cast` also copies the characters again, which sets their identity anchors back to the bible's, so it is not run on a package that is sealed or whose anchors the owner fixed by hand. To point such a package at another plate of the same subject, run `dramakit series plates swap <package> --old <plate> --new <plate>`: the plate is replaced where it stands (or dropped, when the package holds the new one already), the assets that start from it start from the new one, the characters are not touched and a sealed package is sealed anew. The command lists the shots that show the subject. Export the package again: the shots that do not show the subject keep the requests that were judged, and `falkit plan adopt` carries over the work that passed.

An audio cue or a footage clip that names a library item with `library_id` is filled by the same run: the cue gets source `library` and the file of the item, the clip the file, length, rate and sound of the item, and its `graded` mark where the item has one. The same run gives a character the files of the library voice made for the voice model of the brief (its `embedding` and `reference_line`, and the voice id and profile where the bible sets none); the export then sends the embedding file to a model that takes one, and a model that takes names only refuses it. An id the library does not hold, a sound of another kind than the cue, and a logo or title template overlay that names no logo or template of the library (or a slot after the first that the template lacks) are refused, and the package stays as it was.

A new state of a subject, such as a coat torn in this episode, is a generated asset edited from the library plate of the state before it, and the episode's `series_delta` lists it under `states_started`. The owner records the plate with `plates add` once it is made, even before the close: while the episode is open or released, the plate waits for the close of that episode, which starts the state, and `series cast` of that episode copies it. A close whose delta does not start the state refuses.

A state that has a plate in its own episode names it in `series_delta.states_started[].plate`, the id of the package asset that shows it (`drama-bible`, 'Library plates and a new state'). At the close the plate joins the library as `SUBJECT-STATE-full`, edited from the plate of the parent state, with the file it has on disk; a close refuses a plate with no file. What the next episode starts in depends on the series' `continuity`. Under `serial` the subject is in the state as the next episode begins unless `until` or a later state ends it, and `series cast` copies the state plates and not the old ones; the review page says `State carried`. Under `standalone` the state ends with its episode: the close writes it with an `until` just after the story time the episode ends, the next episode starts every subject in its initial state, the plate stays in the library as a file to reuse and is never the current look, and the review page says `State reverted`. A closed episode that records an exit on its own start day failed its own re-export (one real series, 2026-11-19) until the canon check of exits skipped the episode's own exit; a standalone episode that starts at the very moment the one before it ends is UNTESTED. The field is set when the owner says whether episodes carry anything to the next one: a bible whose rules say episodes stand alone while `format.continuity` is serial or unset gets a review warning, and the owner's answer goes in through `series edit`.

A state can end and can drop an anchor. An entry of `states_started` may carry `until`, a story time at which the state ends and the subject returns to the latest earlier state that still holds. Its `changes` may replace `hair`, `outfit`, `base_expression` and `build`, and `drops` lists anchors the subject does not show in the state, such as the outfit of someone who has left their coat behind. The package keeps the bible's anchors word for word; the export tells each character as of the state in force when the episode starts, replaced anchors changed and dropped ones left out, so the shot text need not contradict the line the exporter adds. A state the episode starts applies from the next episode, and within an episode a look of the shot dresses the character. Whether a dropped anchor holds in a generated take is UNTESTED. A prop's states work as a character's do, and a prop that lists none has the one, `base`, which a plate of it names.

## Release and close

`release` records the package by its path from the bible's folder and the sha256 of its bytes. The package must load and name this series and this episode. An open or released episode is released again; a planned or closed one is refused. `close` reads the package back, refuses it if its bytes changed since the release, and takes the `series_delta` into canon at the story time the episode ends: the facts established and superseded, the loops opened and closed, the secrets revealed and who learned them, the states started, and the exits and returns. A fact is entered under the id `e<NN>-<id>`, so the ids every package numbers from `f1` never meet, and a citation of a package fact in the same delta follows it. A fact whose `subject_id` is no character, place or prop of the bible makes the close refuse, naming each one; the owner adds the subject first with `series edit`, and the package stays as released. `dramakit check` warns of the same subjects as soon as the delta is written, so the owner can add them before the release.

At the close each fact the delta establishes enters canon as `e<NN>-<id>` (`e02-f1` for `f1` of e02), since every package numbers its facts from `f1`; the package keeps its own ids, and the exits, returns and `by` of the same delta are written with the prefixed ids. A fact already in canon keeps the id it was closed with, so an older bible may hold `f1` unprefixed beside `e02-f1`. A later package that supersedes a canon fact names it by that canon id in `facts_superseded[].fact` (`e02-f1`, or `f1` for a fact closed before the prefix).

What the delta cites is checked when the package loads, so a close cannot bring in a fact the package did not hold. What the delta leaves out stays out of canon, and the next episode's script is held to the canon as it stands, which is why the delta is drafted from every fact the script establishes (`<plugin>/skills/drama-package/references/exports.md`, 'An episode of a series').

A change after the release is a new release: the package is changed through its owner skills, the export and the canon round are made again, and `release` records the new bytes.

## Adopting a film

A finished film becomes an episode through a proposal that changes nothing. `adopt <package> --day <day>` (with `--episode` for a number other than the next, `--ledger` to take the files of the generated assets from a ledger export, `--cut` to take only the facts of the beats that play in a bound cut) writes `series/adoption.json`: the episode, the cast, places, props, plates and story facts of the package. A subject, plate or fact whose id canon holds already is left out and listed.

The owner confirms one group at a time, and each confirmation is a write with its words:

```bash
dramakit series adopt <package> --day <day> --series <series>
dramakit series adopt confirm --group facts --words "<words>" --series <series>
```

The groups are `episode`, `cast`, `places`, `props`, `plates` and `facts`. Facts of a finished film are read from free text, so they are shown to the owner as proposed, and the owner confirms or corrects them before the group is moved.

## The library

The library holds what is made once and shared by every episode: plates, the look, the intro, the outro, music, sounds, footage, graphics and voices. Each is recorded by file, with the sha256, and the file stays where it is.

- **A plate** is recorded with `dramakit series plates add <file> --subject <subject> --state <state> --view <view> --words "<words>"`; its id is the subject, the state and the view. A plate edited from another names it with `--parent`, which must be an earlier plate of the same subject, and `--made-by` names the plan and request that made it. A plate belongs to a state the subject has.

- **A plate the owner rejects** is not made again under its id (a plate is made once) and its file is not archived by hand, which fails `series check`. `plates retire <id> --words "<words>"` marks it retired: the record, the owner's words and the file hash stay, no episode takes the plate any more, and `series check` no longer asks for its file. `plates replace <id> <file> --words "<words>"` retires it and records the new picture in the same write as a plate of the same subject, state and view under the next id (`<id>-v2`, then `<id>-v3`), with no parent; `--made-by` names what made it. A package that holds the retired plate is pointed at its successor with `plates swap <package> --old <id> --new <id>-v2`, and the canon check of the package names every asset that still uses a retired plate. A plate edited from the retired one keeps its parent link; it is the owner's call whether it is redrawn too.

- **The look** is a LUT or a DRX file made once for the series, recorded with `look add <file> --kind lut`. Making it is the work of `davinci-resolve` (`dvr-make-look`), and the file is written into the series folder, never over an existing one.

- **The intro and the outro** are recorded with `intro add <file>` and `outro add <file>`. The length is read from the file, and the conform lays them around the main line of every episode.

- **Music, sounds, footage, graphics and voices** are recorded with `dramakit series library add <kind> <file> --id <id> --words "<words>"` (a voice takes its files by option, no `<file>`), where the kind is `music`, `sounds`, `footage`, `graphics` or `voices`. An episode names an item by its id, so an id is unique across music, sounds, footage and graphics. The length, loudness, picture size, frame rate and alpha are measured from the file, never typed; `--sha256` refuses a file that is not the one expected. Footage that already carries its grade is recorded with `--graded`; the clip that names it is marked `graded`, and the manifest tells the conform not to lay the series look over it.

  - Music takes `--role theme|sting|bed` and `--rights`; a theme is the tune that returns across episodes and is never made again.
  - A sound takes `--kind sfx|ambience` and, for an ambience, `--place`.
  - Footage takes `--shows` for each place or subject of the bible it shows.
  - A graphic takes `--kind logo|title_template`. A logo is measured. A title template is a Fusion `.setting` macro, so it takes `--size WxH` for the frame it was built for and one `--field` for each text slot, in the order an overlay fills them.
  - A voice takes no file argument but `--character`, `--profile`, `--origin designed|cloned|preset` and at least one of `--embedding` (the speaker embedding file) and `--reference-line` (a spoken line of the voice the owner approved). A character voiced by a named voice id, with no embedding, keeps its reference line alone. A `cloned` voice is a real person's voice, so the character must carry a `person` with a recorded consent; the command refuses a clone of any other character.

A new file replaces the look, the intro or the outro recorded before; the earlier bible stays in `series/history/`.

## Window and handbook

After every closed episode the window is planned again (`references/interview.md`, 'The window'). The handbook, `series/handbook.html`, is the page the owner reads: premise, rules, cast, places and props with their states and plates, the library, the episodes in release order and in story order, the loops, secrets, irony gaps, payoffs, the window, and the retcons, rulings and edits. `dramakit series handbook --series <series>` renders it again, and every write does so itself.

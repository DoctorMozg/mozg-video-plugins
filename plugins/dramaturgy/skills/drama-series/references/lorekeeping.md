# Lorekeeping

<!-- toc:start -->

## Contents

- What counts as canon
- Kinds
- Story time and "day N"
- The four ways canon changes
- Deaths, exits, returns and recasts
- Shared cast
- Plates and states
- Owner's words

<!-- toc:end -->

`dramakit X`, `<plugin>`, `<series>`, `<episode>`, `<day>`, `<words>` and `<draft>` mean what they mean in `SKILL.md`.

## What counts as canon

Canon is what the bible holds and nothing else: a fact an episode shows, a loop it leaves open, a secret and who knows it, the state of a subject, a character's status, an object's holder, a count. A detail in a script, in a plate or in the owner's memory that no write put into the bible is not canon, and the next episode's checks cannot see it. The way to put it in is one of the four ways below.

The static part (identity, world rules, format, style, cast, places, props) is the series as designed. The running canon grows with the episodes. A fact belongs to the story time it holds from, and a state or status is read as of a story time: `dramakit series show --as-of <day>` prints it.

## Kinds

- **Fiction.** Scripted episodes generated or cut. Cast, places and props are designed once; the running canon carries what happens to them.
- **Footage.** Episodes cut from the owner's clips, such as a challenge counted in days. The counter is a fact of kind `counter` with its `count`, and the day shown on screen is the day of the story: it only goes forward, and an episode starts no earlier than the episodes before it end. A missed day is said, never hidden. A real person in the cast is written with `person`: the owner's words of consent, when they were recorded and what they cover, and the source files with their hashes. Without consent no plate, upload or take of that person is made. Consent covers the files the bible lists by hash; a photo nobody recorded is not stopped by any check, so the owner is asked about every new person and file before it is used (`<plugin>/skills/drama-bible/references/likeness-and-cast-design.md`).
- **Music.** A run of music videos. Each episode brings its own song and sections, the brief of an episode copies the series' format and style, and what continues from one video to the next is the look, the cast, the places and the library. No lyrics are written or shown by this skill or the series, and a rule of the world that says so stands as a world rule.

## Story time and "day N"

Story time is a whole day plus an optional order within the day, printed "day N". The days of one series count from its first moment: 1 is the first day, and a flashback is a day before it, a negative number. The release order is the episode number, and it is not the story order. An episode covers a span of days (`--day` and `--to`). The days of an episode are the owner's to say, and a day nobody has said is asked for, never counted from the previous episode by default.

A flashback reads the canon of its own day: the earlier states, the earlier statuses, the plates of the earlier state. What it shows must not contradict canon after the flashback ends; a fact it supersedes is a retcon, not a quiet replacement.

## The four ways canon changes

| Way    | Command                                       | When                                                                          |
| ------ | --------------------------------------------- | ----------------------------------------------------------------------------- |
| Close  | `series close <episode> --words`              | An episode is delivered and its `series_delta` is right.                      |
| Retcon | `series retcon propose`, then `retcon record` | A fact must have been otherwise from a story day on.                          |
| Edit   | `series edit --from <draft> --words`          | The static part changes: identity, rules, format, style, cast, places, props. |
| Ruling | `series ruling record ... --words`            | A judged finding of `drama-review` is wrong, and canon stays as it is.        |

Each is a write with the owner's words, kept as the previous bible in `series/history/` and entered in the log.

- **Close** is the normal way and the only one that adds new canon. Nothing enters before it.
- **A retcon** is proposed with `dramakit series retcon propose --from <draft> --series <series>`. The draft is a JSON object with `id`, `reason`, `from_story_time`, `facts` (the facts it adds) and `supersedes` (each a superseded fact and the added fact that replaces it, as `{fact, by}`). The command writes `series/retcon.json` and lists the episodes it reaches: those from that story time on that name the subject of a superseded fact. Canon is untouched. The owner reads the proposal, and `dramakit series retcon record --words "<words>" --series <series>` takes it into the bible and runs the scripted canon checks of each reached episode's package before and after, printing what now passes, what still fails and what now fails. A retcon of a death lifts the status the fact set, so the character may appear in the episodes that showed them.
- **An edit** prints a diff of the static bible, and the diff is recorded with the words. It cannot touch facts, loops, secrets, states or statuses: those are running canon and change by the other ways.
- **A ruling** is recorded with `dramakit series ruling record --rule <rule> --episode <episode> --path <path> --quote-file <file> --words "<words>" --series <series>`, where the quote file holds the finding as the judge answered it (the whole JSON object) or its bare quote. The quote must be the quote of a finding the episode's package kept at that rule and path; any other is refused before anything is written, and the refusal names the quote given and the one wanted. When a later canon round keeps the same finding in other words, recording the ruling again with the new quote renews it in place; while its old quote is still kept there, a second ruling at that place is refused. Only a rule a reviewer judges takes a ruling; a finding of a scripted rule is fixed or retconned. The count of rulings per rule is the record of how often the judge is wrong, and the calibration data of the pass.

### How a retcon proposal is worded

A proposal states, in this order: what the owner said, quoted; the fact now in canon, in the words of the bible; the fact it replaces, by id; the story day it starts from; the episodes it touches; and what the owner loses by it (a scene that no longer holds). The owner's words are quoted, never paraphrased, and the proposal never goes into canon on a nod or a summary. The words that go into `--words` are the owner's reply to the proposal as given.

Canon changes when an episode is closed (`dramakit series close`), not when it is opened or released. The rules that judge an episode against the canon as of its start (a gone character cast, a loop closed that is not open or left open past its window) see an earlier episode only after its close, so with e01 still open they read e02 against a canon that lacks e01 (a loop that e01 opens is not there to close, a character e01 sends away is still cast). Close each episode in release order before judging the next, and `dramakit series check` warns on an open episode that stands behind an earlier one that is not closed.

## Deaths, exits, returns and recasts

- **Exit and death** are statuses over story time that a fact sets. The episode's `series_delta` lists them under `exits`, and from that day on the character is not cast, seen or heard in an episode set later.
- **A return** is a fact of the episode (`returns` in the delta), tied to the beat that shows it. An exited character may return; a dead one returns only through a retcon, a flashback set before the death, or a fact of the episode that says why (a death shown to be false is a retcon).
- **An exit is shown or implied.** The shot at the delta's `at` shows the character going, or what the going leaves: an empty mooring, the wake, the coat left on its hook, or a closer shot of them on board. A generator that cannot hold a distant crew figure on a moving boat draws a stranger or a double, so the empty place is the answer to a finding that asks for the figure to be seen.
- **A flashback before the exit** may show the character, and its checks read the canon of the flashback's day.
- **A recast** is a change to who the character looks like or sounds like. The identity anchors and the voice are the static part, so it is an edit on the owner's words, shown as a diff, with the plates of the new look recorded for it. The older episodes keep the plates they were made with. On a copy of one standalone series, 2026-11-19, an edited identity anchor made the canon check of identity an error on each of its 3 episodes, so a re-export of an older episode waits for a state or a new episode; serial series are UNTESTED.

## Shared cast

A cast entry may be shared with another series: the entry names the owning series' bible, the id of the character there and the sha256 of that file. The episode copies the identity of the owner at that hash. The entry is not edited here, because its identity belongs to the owning series. When the owning bible changes, the pin is moved by an edit on the owner's words after the difference is read, and a shared character that differs from its owner is a finding of the episode's checks.

## Plates and states

A plate is made once and recorded; every later episode reuses it. A state of a subject (a torn coat, a scar, a burnt door) is a new plate edited from the plate of the state it derives from, never drawn again from the description. The edit request names the parent plate in its inputs, goes through `fal-assets`, and is judged as any still with its parent as the reference. A plate for a state starts a state in the bible only through an episode's delta or a retcon.

## Owner's words

The owner's words are what the owner typed to allow this write, kept in the log with the date. They are never the words of a button, a recommendation, a summary or an earlier message. When the owner changes their mind in the same reply, the whole reply is the words. When they say nothing to a proposal, nothing is written. The words are quoted in the reply that reports the write, so the owner sees what is on record.

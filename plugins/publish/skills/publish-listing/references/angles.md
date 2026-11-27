# Facts, search words and angles

What goes into a candidate, where each word comes from and how the candidates differ. The limits of each platform are not here: they are the evidence of LST-001 to LST-005, and `pubkit rules show <rule>` prints them.

## Facts

A fact is a sentence the film holds, with the id of the package that holds it.

- The beats, the facts, the narration and the brief's idea, outcome, audience and tone: `pubkit listing facts <package>` prints them, each behind its id.
- The shots, when a sentence is about what is seen: the id of the shot.

A text may state a fact, a name or a number only if it is in this list. LST-012 reads the same package for numbers and names, and a source that cites an id the package lacks is a finding. The link of an ad's call to action is no fact to ground but a string to copy: LST-016 finds a description or caption that lacks it. A fact the film only implies is not a fact: write the question it raises, never the answer.

## Search words

The sources are `brief.keywords` and the words the user gives when the text is asked for. Each one is recorded in `keywords` with its origin, `user` or `brief`.

- Ask once, in one line, whether there are words the text should use. No answer means none.
- Never fetch suggestions from a search box. That feed is undocumented and its terms forbid the reading. Do not invent search volume or a ranking for a word either: no row holds one.
- Use a word where a plain sentence has room for it, in the first lines of a description and once in a title. A list of words in a description is against the platform's guidance.

## Angles

One candidate is written from one angle, and the set of a field differs by angle, so that the pairwise pick chooses between ideas and not between rewordings. The angles are a starting list, not a template:

| Angle    | The candidate leads with                        |
| -------- | ----------------------------------------------- |
| event    | what happens, in one plain sentence             |
| person   | who it is about and what they want              |
| question | the question the film raises and does not close |
| place    | where it happens and when                       |
| feeling  | the feeling the outcome of the brief names      |
| detail   | one concrete thing seen or heard                |

How many candidates make a set is an assumption: the research of 2026-11-07 suggested five to eight a field and marked it a heuristic. Fewer are enough for a short caption. Candidates are written in the language of the film, never translated from another candidate.

## Shape of each target

- A long video: up to three titles; a description whose first lines carry the logline and the main words; chapters as lines of time and title, from the scene starts of the bound cut; tags only for the series name, misspellings and transliterations; the language set on the video.
- A Short: one title, a short description, the long video named in words and in `related_video`; no chapters, no link that is meant to be clicked.
- A Reel: a caption with the hook first, hashtags at its end, a few.
- A TikTok: a shorter caption, hashtags at its end, one language, since viewers translate captions.

Every figure for these (counts, lengths, the first characters shown) is vendor documentation or a vendor heuristic and stays `UNTESTED`.

## Series

An episode's first line names the series and the number. The text of an episode is written from the facts of that episode, so that the check LST-014 finds nothing in common with the texts of earlier episodes beyond the name of the series. A recurring phrase belongs to the series name and to nothing else.

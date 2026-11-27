# Judging the candidates

The scripted lint finds what a script can read. The two steps here are done by reading: the claim check and the pairwise pick.

## The claim check

For each surviving candidate, split it into sentences. For each sentence write the ids that hold it, from the list of facts, and add the pair to `sources` (`claim`, `refs`). A sentence with no id is rewritten until it has one, or cut.

Reject the candidate, and write it under `rejected` with its target, field, text and reason, when it:

- promises a twist, a death, a rescue, a genre, an ending or a number that no id holds (the premise trap);
- names a person, place or object the package does not hold;
- states as fact what the film only suggests;
- claims real footage, a real person or a real event for a film made with generated images.

The reason is one sentence in the user's reading: `promises a surprise the script does not hold`. `rejected` is the log of what was thrown away and why; it is kept in the listing, and the user sees it.

## The judge

The claim check above is the writer reading its own work. LST-015 is judged by a reader who has not seen how the text was written: the `publish:listing-judge` subagent, which has Read and Grep alone and runs on the model of the session. `pubkit listing sheet` writes `listing.txt` (each title, description and caption under its path), `film.txt` (the film, one sentence to an id, then the numbered script) and `rules.md` into the round folder, and the judge follows `references/judge-brief.md`.

The answer is saved as the judge wrote it and goes to `pubkit listing gate`, which keeps a finding only when its path is a title, description or caption and a double-quoted part of its quote stands in the text there. A withdrawn finding is read as the judge's mistake and never repaired; a rule left unjudged goes to a new judge. A kept finding is repaired in the text, then `pubkit listing check` and the judge run again. After the second repair the reply reports what stands. The judge's agreement with a person on a misleading title is UNTESTED until a labelled round measures it, so the user sees the finding and decides.

## The pairwise pick

Judges that pick a winner of two texts are close to chance, and they favour the text that comes first, the longer one and their own wording. So the pick is built to leave them little room.

1. Each field has its survivors. Two meet at a time, as A and B, with the criteria written first: the first line carries the logline and the main words, the text promises only what `sources` holds, the text reads as a person wrote it, and it is not like an earlier episode.
1. The pair is judged twice, A first and then B first. A candidate that wins both is the winner of the pair; a split is a tie.
1. A tie goes to the candidate of the earlier angle in the list of `references/angles.md`. The winner meets the next candidate.
1. Each order is one pair file, `.mz/task/<task>/pick/<field>-<a>-<b>-ab.md` and `-ba.md`, holding the criteria, text A and text B and nothing of how they were written. The `publish:listing-pick` subagent is dispatched once for each file, as a call of its own. It answers `{"pair": "<code>", "pick": "first|second|either", "why": "..."}`, and the answer is data: `first` names text A of its file, and a doubt gives `either`, which counts as no win.

```text
pair: title-hook-curiosity-ab
criteria:
1. The first line carries the logline and the main words.
2. The text promises only what the film holds.
3. The text reads as a person wrote it.
4. The text is not like an earlier episode.
text A:
<candidate text>
text B:
<candidate text>
```

The `ba` file is the same with the two texts swapped and `-ba` in the code.

The reply never says that the pick is better than another: no measurement backs it. It says how the pick was made.

## Hand-over

The reply carries, in this order: the files written, the targets that got no text and why, each warning that stands with its reason, the labels set on, stated plainly (the user may change them at upload), and what was not done: nothing was uploaded, no cover was made, no price was quoted. The user decides on the text; a change they ask for goes through the steps again for the field it touches, and `pubkit listing check` is run again whatever the size of the change.

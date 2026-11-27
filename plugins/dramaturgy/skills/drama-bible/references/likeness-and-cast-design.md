# Likeness and cast design

<!-- toc:start -->

## Contents

- The record, with dates
- What the record means for the cast
- The line at the gate
- Designing with the record in view
- Real people and photos
- Content risk beside likeness
- What SHT-022 flags later
- After a refusal

<!-- toc:end -->

`dramakit X` and `<plugin>` mean what they mean in `SKILL.md`.

The cast is the first place where the likeness filter of the generator decides what can be made. The bible does not test the filter and does not guess it. It states the dated record, designs the cast the user wants, flags the risk as it stands, and leaves the decision to the user.

## The record, with dates

```bash
dramakit data show profile <profile>/likeness_filter
```

The row says the filter moves, so no statement outlives its date. The dated facts below come from the row of `seedance-2.5` and from the table 'The content filter' in the reference `prompting-and-filter.md` of `fal-seedance` (plugin `fal-media`). The row marks its digest of the dated record of an earlier pipeline as UNTESTED, and the dates are the only reason to trust the order of events. The row `h3-max/likeness_filter` holds no probe: no vendor page states a policy on faces, so the first shot with a person in a piece for H3 Max goes alone as a probe, and a refusal is reported as it stands.

| Date          | Recorded                                                                                                                                                                                                     |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| by 2026-08-26 | Two runs of 300 s on photoreal plates: faces refused, 2 of 66 clips delivered. Probes of the same day: stylised plates did not open the filter, which sat on the human figure; adult faces were refused too. |
| 2026-08-30    | Six people-free machinery plates refused in every set that held one particular plate. 4 of 8 jobs that read `Completed` answered with HTTP 422 on a re-read.                                                 |
| 2026-10-04    | 13 requests of 13 delivered with 43 plates, among them all 28 plates of human figures then in use: 0 refusals in 87 plate sends on the default endpoint, under about 3.4 % per plate (95 %, rule of three).  |

A refusal reads `content_policy_violation` on `body.image_urls`. It covers the whole request, so one refused plate refuses the clip, and it arrives at the clip step, after the plates before it were made and paid.

## What the record means for the cast

1. **No statement is a rule about today.** Human figures were refused in August and accepted in October with no change to the requests. Either result can return. The skill says 'the record of 2026-10-04' and never 'the filter allows' or 'the filter blocks'.
1. **Stylising does not change the exposure.** The probes of 2026-08-26 found the filter on the human figure itself, so a cartoon or painted look is a choice of look and not a precaution.
1. **People-free is not exempt.** The refusals of 2026-08-30 were machinery plates. A cast without human figures lowers the exposure; it does not remove it.
1. **The cost comes late.** The plates are paid before the first clip shows whether the figures pass. `fal-plan` puts the first shot with a figure early as a probe for that reason.

## The line at the gate

When the cast holds at least one seen human figure, the gate message carries one line:

```text
Likeness: 1 human figure (the baker). The filter refused figures in the record of 2026-08-26 and none of 87 plate sends on 2026-10-04; today is unknown. A refusal stands and the options are yours.
```

The figures come from the row, with their dates, and the line is shown as it stands. The line is a flag and not a question. A cast of non-human characters and voices, if the story holds one, carries the line `Likeness: no human figure in the cast; the record shows people-free plates refused too (2026-08-30).` A content-risk flag of a record (below) goes on the same line, as it stands.

## Designing with the record in view

These are choices of the story, offered once, before any request is made. They are never a repair of a request that was refused.

- **Fewer figures.** One seen figure carries a 30 s piece (`dramakit data show family speaker_limits` and its second evidence row: a hero, a foil or a voice, one place). Each extra figure is one more plate and one more exposure; at most three characters stand in one shot (`profile <profile>/characters_in_frame_max`).
- **A voice, a sound or an object in place of a face.** Nell in the worked example is a voice on a phone: she needs a `voice`, no anchors and no plate. A role that the story can give to a sound or to a prop costs no figure.
- **A non-human lead.** An animal, a machine or a creature can carry a story. It fills the five anchors with their nearest analogues (coat for `hair`, markings or casing for `outfit`), which is UNTESTED against the generator, and it needs a silhouette hook like any character.

The interview message carries the dated flag, and the user may answer that a cast without figures is wanted; the cast then follows the answer. When the story needs a person, the cast has a person, and the line at the gate says so.

## Real people and photos

- No character is named after a real person, described as one, or built to resemble one. That holds for `name`, `role`, `silhouette_hook`, the anchors, the briefs and the assets, and it holds when the person is famous and when the person is private.
- A photograph of a real person as a `source: user` or `library` asset is declared with whose face it is, taken from the user's words or the file name. An upload by `@file` is public (`fal-assets`); consent is given by default, so no question precedes the plan. A plate generated from such a photo, a clean base plate, carries the same flag (`references/assets-and-plates.md`, 'Files of the user and the library').
- A photograph of a place or an object can still show people or private details in the background. The user is asked if it does. The vendor message says the references 'may contain likenesses of real people or other private information'.
- A description is never reworded to get a likeness, or anything else the content policy of the generator restricts, past a filter, and no alias, spelling or paraphrase is invented for that purpose (hard rule; the row records the working rule of an earlier pipeline of the same author: 'follow the provider's acceptable use policy without inventing aliases or text that evades moderation').

## Content risk beside likeness

The content policy of the generator reaches beyond faces (`dramakit data show profile <profile>/content_filter`, vendor pages as dated in the row): graphic violence and gore, harm to a minor, sexual content, hate, self-harm, and a real brand, a copyrighted character or artwork in frame. The bible can meet two of these before any shot exists: a character built on a copyrighted character, and a prop or a place that carries a real brand. Such a record is flagged to the user as it stands, on the likeness line of the gate, and whether it stays is the user's call; it is never reworded or swapped quietly to get past a filter. `drama-shots` reads the shots for the rest (SHT-035).

## What SHT-022 flags later

`drama-shots` runs SHT-022 once shots exist. It warns once for each character and reference, once for each character whose own words ask for a likeness and once for each shot whose words do, and each warning names the generated shots it stands for: the first three, then a count. The shots stay out of the quote, so a waiver holds while shots are added or cut. On a copy of the contract example whose fisherman plate was kept from a user photo and whose cast record asked for a likeness, it printed (2026-11-02):

```text
characters[0]  warning  SHT-022  Shots 's02' and 's03' may trip the likeness filter of seedance-2.5@1: characters[0].role asks for a likeness ('famous actor'); characters[0].silhouette_hook asks for a likeness ('modelled on Pat Example').
assets[1]  warning  SHT-022  Shots 's02' and 's03' may trip the likeness filter of seedance-2.5@1: 'fisherman' stands on the reference 'fisherman-ref', a generated plate drawn from 'fisherman-photo', which the user supplied.
```

The reference warning fires for a placed character whose `subject_id` stands on a `user` or `library` asset, and for a shot that names a look whose `subject_id` stands on one; a shot that places the same character without the look is not named. A kept plate (`generated: true`) is read as the generated plate it is, unless its `depends_on` chain reaches a real photo, a `user` or `library` asset without `generated`: a plate drawn from a photo keeps the face of the photo, so `generated` never silences it (owner ruling, 2026-11-02). A plate still to be drawn from a photo is read the same way, and the warning stands on that plate, the picture the shots get. A `source photo` reaches no shot, so it is never the reference of the warning; a photo of a place carries no face and ends the chain (2026-11-07). The word warnings fire for likeness words in the `name`, `role`, `silhouette_hook` or the shot text: words such as likeness, look-alike, doppelganger, impersonation, celebrity, public figure, real person or famous actor, and the lead-ins 'looks like', 'resembling', 'modelled on', 'patterned after', 'played by' and 'portrayed by' followed by a capitalised name. The flag describes the risk and never suggests how to avoid the filter. A user photo of a person for a character is therefore a deliberate, flagged choice and not a default, and one waiver with the user's reason covers the character and that reference in every shot.

## After a refusal

A refusal arrives long after this skill has finished. When the user comes back to the cast because of one, the refusal is reported as it stands: the request, the endpoint, the message as data, the references the request held. The options are the user's, as `fal-seedance` lists them (`fal-h3` reports a refusal as it stands as well): drop the shot, replace it with a shot without a figure, use footage, or run the identical request again later as a new paid take.

Rewording a description, cropping or editing a plate, swapping a reference to find what passes, and redesigning a character so that the same shot slips through are all ways around the verdict, and none is done. A different cast that the user asks for is a new decision of the story: it is designed, checked and shown at the gate again like any other.

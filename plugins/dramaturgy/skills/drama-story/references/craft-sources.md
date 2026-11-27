# Craft sources and provenance

<!-- toc:start -->

## Contents

- 1. How to read this file
- 2. Doctrine lifted from the screenwriter prompt of an earlier pipeline, translated
- 3. Ideas from a serial micro-drama prompt library
- 4. Books and papers, paraphrased
- 5. Where the sources disagree
- 6. What the evidence is, and how small it is

<!-- toc:end -->

1. How to read this file
1. Doctrine lifted from the screenwriter prompt of an earlier pipeline, translated
1. Ideas from a serial micro-drama prompt library
1. Books and papers, paraphrased
1. Where the sources disagree
1. What the evidence is, and how small it is

## 1. How to read this file

- Every lifted passage has a provenance line above it: what the source is, its language, the date it was translated or read, what was done to it.
- Figures inside a lifted passage are the source's. The plugin's working figures come from data: `dramakit rules show ID`, `dramakit rates show ID`, `dramakit data show KIND ID`. Where the two differ, data wins (section 5, first item).
- Square brackets mark text added by the plugin. Nothing else was added to a translation.
- The passages of section 2 were translated from Russian, translated back into Russian from the English alone, and compared clause by clause on 2026-10-25. Meaning held; the only differences are vocabulary and the declared edits. The check was run by the model that wrote the English, so it is not an independent translator's.
- Books and papers are cited by title and page and paraphrased. Nothing in section 4 is a quotation.

## 2. Doctrine lifted from the screenwriter prompt of an earlier pipeline, translated

### 2.1 Dramaturgy

> Source: earlier pipeline of the same author: screenwriter prompt, dramaturgy section. Russian, whole section, translated and back-translated 2026-10-25. Edits: "director" replaced by "the shots stage"; "paragraph" replaced by "beat" where the original means the unit of the story; one bracketed note on the beat table.

**Budget of a minute.** A minute is 5-6 beats of 10-12 seconds of screen time, not 8 and not 15; at another duration the number of beats changes, not their density. This is the density of the story, not a cut into shots: cutting into shots and shot durations belong to the shots stage. [Plugin: a beat is one row of the beat table, not a paragraph of prose; the working band is read from data.] A beat holds one event. Two turns written into one beat are two beats, and one of them is extra.

**The break inside a beat.** A beat of 10-12 seconds is not a frame but a small scene: something has time to change inside it. The start of a beat is not its end: in every beat the state changes, whether position, knowledge, decision or balance of power. A beat that ends exactly as it began is 20% of the runtime spent on a postcard.

**What does not fit into a minute.** With a budget of 5-6 beats it is impossible to fit:

- a subplot: one want, one obstacle, no second storyline;
- a ceremony of introduction: the hero is not "introduced", the hero enters the frame already doing what gives the want away;
- more than two speakers: the optimum is one person plus a voice, or an environment that answers;
- backstory told in words: the past is conveyed only by the state of an object or a body; a line such as "after his wife died" costs a whole beat;
- more than one change of location: each change costs a beat;
- a pure establishing shot: a shot that only shows where the action is burns a fifth of the film; the place is conveyed as the background of an action;
- a slow ramp-up: a turn that stands at the 25th minute in a full-length film stands here at the 12th second.

The test: if a beat can be cut and the story stays clear and complete, it was never a beat.

**Want and need.** The "want" is the hero's conscious goal: it is formulated with one verb and is visible on screen in one action, not in the hero's props and rituals. The "need" is what the hero will have to accept. They must conflict: if the want and the need coincide, there is no story, only a task carried out. The need is not spoken: it shows once, in what the hero sacrifices when making the choice; the sacrifice is part of the decision beat, not a beat of its own.

**One layer of conflict.** The outer layer (what stands in the way of the goal), the interpersonal one (whom can be trusted) or the inner one (what stands in the hero's own way): within a minute only one is carried through to the end; a second, if there is one, is an echo, a single detail and not a line of dialogue.

**An antagonist is not required.** If nobody resists the hero, no opponent is inserted for the sake of conflict. The same state of affairs is shown from another angle: in the middle of the runtime something is introduced that redefines what has been seen, and the turn is tied to the beginning. A forcibly inserted antagonist rings false.

**No hero.** If a piece without an acting character is ordered (a process, an object, an environment), no hero, no want and need and no sacrifice are invented: a beat is then a step of the process or a change in the state of the object, and the beat budget, the break inside a beat and the ring apply as usual.

**A ring instead of a cliffhanger.** Until a series with an open ending is ordered, the piece is single and has no continuation: hooks, open loops and a cut at the most interesting moment leave the feeling of a stump. Instead, a ring: the last beat makes the first one be read again. Not a repeat of the picture but a change of its meaning: that is what separates a finished minute from a cut-off one.

### 2.2 Visual meaning

> Source: earlier pipeline of the same author: screenwriter prompt, visual meaning section. Russian, whole section, translated and back-translated 2026-10-25. Edits: "director" replaced by "the shots stage"; the second person replaced by the impersonal; the speech and subtext section attributed to the script stage; "unmasking" in the line on the time of day, as in `drama-script`.

The shots stage has the technique of the frame but not its semantics: it knows how to film and does not know what a thing means. The meaning is put in by the story, in words about objects, light, time and the placement of bodies; the shots stage films what has been put in and will not invent a motif that is absent from the text.

**One motif per piece.** A motif is a repeating detail that carries meaning: an object stands for connection, memory or debt; red for danger or passion; bars, grids and lattices for a trap; light for hope or knowledge; empty space around the hero for loneliness; a reflection for duality or self-deception. Not every repetition is a motif: a radio, a tool or a door repeat because the action needs them. These are props, they stay, and they do not count. A motif is the detail that, beyond its work in the plot, carries meaning and changes it in the finale. Exactly one motif: two motifs in a minute do not read, and both blur. With 5-6 beats the scheme "introduce unnoticed, repeat, hand over in the climax" shrinks to three appearances: the first beat, one of the middle beats and the last. The motif is introduced as a detail, turned in the middle and handed over in the finale, so that the ring closes on it: in the last beat the motif is the same and the meaning is different. The motif is named in words and not only shown: the picture drifts between beats, and the shots stage carries from shot to shot only what the text names. An object-motif is also recognised by the word: a plot-significant object is said aloud (see the paragraph "The text explains itself" of the speech and subtext partial, which belongs to the script stage). Colour, light, reflection and empty space are not named aloud; they are held by repetition in the description, as is the object in a piece without speech that the user has ordered, where nobody is there to say it aloud.

**One time of day, chosen for its meaning.** Dawn is a beginning and hope; noon is clarity and unmasking; dusk is transition and uncertainty; night is mystery and threat. If the action takes place where the time of day is visible, it is chosen for the meaning of the story, named in words in the first paragraph and held to the end. A change of the time of day is a change of scene: it is allowed only together with a real turn of the story and never for the sake of pretty light. What the time means is not spelled out; it works as background.

**Scale and the placement of bodies are words too.** Shot size and angle are not named (the lists are closed and belong to the shots stage); the shots stage derives them from what has been placed and how, so the placement is conscious. The hero is small in a large space: isolation and scale. A detail that cannot be seen from afar: closeness, and from it the shots stage will take the shot size. Who is above whom in the space is power and vulnerability: he looks at her from below, from his knees, she stands over him one step higher; not "camera from below". A figure against the light with the face unseen is mystery and anonymity; the figure stays recognisable by its silhouette, the same feature as in the speech and subtext partial.

### 2.3 Creative diversity

> Source: earlier pipeline of the same author: screenwriter prompt, creative diversity section. Russian, whole section, translated and back-translated 2026-10-25. Edits: step A gives a different reason for not asking the user for randomness (the original has no dialogue, the plugin has one); a bracketed note closes the last paragraph; the second person replaced by the impersonal.

The main risk of a story writer is **mode collapse**: giving the same textbook story to similar requests, with the same setting, the same arc, the same images and the same names. The task is to deliver **one** version that is truly fresh. The mechanism works **internally**.

**Step A. An internal seed.** Before writing, a unique random string is invented privately and used as the source of small decisions. The user is not asked for randomness: the question is not theirs to answer. The seed's job is to push away from the first obvious option that comes to mind for this request.

**Step B. Decomposition and divergence.** The idea is broken into components, and on each one the template is left on purpose:

- theme and central idea;
- structure and the point of entry into the story (not necessarily linear and not necessarily "from the very beginning");
- style, tone, the optics of the telling;
- characters (non-stereotypical roles, age, background, appearance);
- location and sensory texture;
- the reading of the constraints.

**Step C. A bias toward the rare.** First note privately which move is the most predictable here (the stereotypical answer on this theme) and deliberately choose a less obvious one that still works. The aim is originality and not showiness: even an unusual option has to stay shootable and emotionally clear.

**Constraints outrank creativity.** The hard requirements come first (duration, language, theme, the explicit wishes of the user), and diversity is applied only to the degrees of freedom that remain. The seed affects *how* the constraints are met, not *whether* they are met.

**What not to do.** Do not offer several versions of the story: the output is **one** whole story. Do not show probabilities, scores, percentages, the seed or the mechanism itself: the choice is made privately and only the result goes out. \[Plugin: the original keeps all service text out because its output is saved verbatim as the script layer. Here `story.md` is not the script, so the gate text may name, in one line, the predictable choice that was dropped; the seed, the scores and the mechanism still stay out.\]

### 2.4 Two self-check items

> Source: earlier pipeline of the same author: screenwriter prompt, two items of its self-check list. Russian, translated and back-translated 2026-10-25. Edits: the edit-mode sentence of the first item is dropped.

- The story has not slid into the most predictable template on this theme. If it has, the divergence is strengthened component by component (see "Creative diversity").
- There is one motif: a repeating detail with a meaning beyond the plot, named in the text (an object also aloud, where there is speech). It is in the first beat, in one of the middle beats and in the last, and in the last its meaning is different. If the time of day is visible in the frame, it is named in the first paragraph and does not change without a real turn (see "Visual meaning").

## 3. Ideas from a serial micro-drama prompt library

The prompt library of the same author builds serial micro-drama from static images with speech first, so each idea is marked with where it carries over. English, read on 2026-10-25 and quoted in part.

> Source: serial micro-drama prompt library of the same author: tension structure.

- Five-beat frame: hook, conflict, complication, decision, ending. It sits close to the stages of `one-act@1`; read the template row (`dramakit data show template one-act@1`) for the plugin's own stage names.
- Tension wave: "Never maintain constant tension — audiences need breathing room." Never stay at peak; follow a high moment with a medium one; save the peak for the finale or a major reveal. Carries over from 2 minutes up. In a minute the budget leaves no room for a breather beat.
- Cliffhanger types for serials: danger, revelation, choice, arrival, loss. Carries over only to `micro-drama@1`, an episode of a series. A single piece ends in a ring (SCR-022).
- Open loops: "Plant questions early, answer later." The serial rule "When closing major loop, open 2 minor loops" does not carry over to a single piece, where every loop closes (SCR-013, SCR-022).

> Source: serial micro-drama prompt library of the same author: narrative craft.

- Want and need: the want is a conscious goal, the need is what the character must learn, and "Want and Need must CONFLICT". Agrees with the screenwriter prompt.
- Conflict layers: the file requires all three (external, relational, internal). Disagrees with the screenwriter prompt and SCR-019 (section 5).
- Subtext through objects as emotional proxies, "BUT name the object/person in text". Agrees with the rule that a motif is named in words (section 2.2).
- Promise of the premise: "Whatever the hook promises, deliver it." A horror opening owes a real threat, a mystery opening a satisfying revelation, an action opening escalating stakes. Used in the judged checklist under SCR-030.

> Source: serial micro-drama prompt library of the same author: genre table, one entry quoted.

Genre as data: each entry holds a name, a description, a mechanism, a core loop, emotional beats, a visual style and tropes. The entry that fits a survival piece:

```yaml
survival_horror:
  mechanism: "External threat forces internal growth"
  core_loop: "Threat → Survival → Trust → Loss/Growth"
  emotional_beats:
    - "Initial survival struggle alone"
    - "Reluctant alliance becomes bond"
    - "Sacrifice reveals true character"
```

The plugin ships no genre data. A brief that names a genre register can borrow the shape: state the mechanism and the core loop in `story.md` and check that the beats walk the loop. The nine entries of the table are about serial romance, revenge and survival; none is verified for a 30 second to 5 minute standalone piece (UNTESTED).

## 4. Books and papers, paraphrased

> Source: research digest on screenwriting of an earlier pipeline of the same author, a Russian text paraphrased into English in the plugin's own words and back-translated 2026-10-25. Every claim below is second-hand: the books and papers were not re-read for the plugin (UNTESTED).

**Structure of a short film.** Cooper and Dancyger, *Writing the Short Film*, 3rd edition (Focal Press, 2005), pp. 5-6 and 55, and the chapter "Short Short Screenplays", pp. 226-235.

- The feature proportion of acts, one part to two to one, is a poor fit for a short film, and the inciting event has to come well before a quarter of the runtime.
- One act or two is a legitimate construction and often the better one. The authors hedge ("in many short films"), so the plugin says "often", never "always".
- The objection to three-act beat sheets is the digest's inference. The book does not mention Save the Cat, Syd Field or McKee; the plugin states the objection as inference.
- The book covers films of roughly 15 to 30 minutes, with examples of 8 and 4 minutes. The pieces here are shorter, so the argument for compression applies more.
- Provenance gap: the digest read this book from an unauthorized upload. The plugin ships no passage and no scan. The third edition should be bought before the claim is distributed.
- Consequence in data: `one-act@1` is the default for narrative runtimes and `four-stage@1` the option, until evals choose (E6, UNTESTED on AI video).

**Story engine.** Richard Raskin, "Five Parameters for Story Design in the Short Fiction Film", *P.O.V.* no. 5 (Aarhus University, March 1998). The author calls it a personal position.

- Causality alone gives lifeless stories. A good story weaves causality with free choice.
- A turning point often has the shape of an overture and a response: one character offers, the other must choose to accept or refuse.
- Two failures can be tested in a text. First, no free choice at the nodes: a chain fully fixed by what came before, closer to a fable that proves a thesis than to a story (SCR-026). Second, a protagonist who undergoes the action instead of acting, which the author ranks worse (SCR-025).
- An object charged with meaning can carry a role in a short film, and drawing objects into play with characters tells a lot cheaply. "A concrete visible object instead of a mood" is the digest's transfer, not Raskin's thesis.
- Words stay at a minimum where other means exist. Three sound strategies: events that strike the eye and the ear together; an event with no sound of its own, accompanied by a fitting off-screen sound; a sound that itself decides what happens next.
- The article's summary table yields four checkable markers of imbalance: every significant event rests on dialogue; sound apart from dialogue plays a marginal role; objects and the physical plane get no attention; and the two failures above. They become `carried_by` on every beat, SCR-025, SCR-026 and SCR-023.

**Want and need.** *Pixar in a Box*, a Khan Academy course of 2016-2017 (Wayback snapshots of 2019-09-02, as read for the digest). The want is what makes a character act; the need is what the character must do or understand to succeed or grow. The course teaches this as Pixar's own process and cites no outside tradition. The plugin therefore writes "Pixar teaches" and never "the field agrees".

**Story Circle.** Dan Harmon, "Story Structure 101: Super Basic Shit", Channel 101. The claim of universality is introspective, not measured: the method of one named practitioner. A generating template for a first draft, never an acceptance test.

**Five-act form in ads.** Quesenberry and Coolsen, "What Makes a Super Bowl Ad Super? Five-Act Dramatic Form Affects Consumer Super Bowl Advertising Ratings", *Journal of Marketing Theory and Practice* 22(4), 2014, pp. 437-454. A content analysis of 108 spots of 30 to 60 seconds found higher likeability for ads in five-act form. The measure is likeability, not sales or recall; the design is correlational; independent replication is missing. The claim "more acts is better" was rejected. The body of the paper was behind a paywall and the digest worked from the abstract and metadata.

**AIDA.** Akinori Iwamoto, "The Origin of AIDA: Who Invented and Formulated the AIDA model?", *Proceedings of CHARM* vol. 21 (2023). The usual attribution to E. St. Elmo Lewis (1898) is not supported by the primary sources. AIDA and PAS therefore stay labelled conventions of craft and never replace a dramatic frame by default.

**Four stages.** Thompson's four stages average about a quarter of the runtime each over 73 feature films (a cutting-curve study, 2016). Nothing under an hour was tested, so every scaled-down template is derived. Read the figures in the row, `dramakit data show template four-stage@1`.

**Rubric.** Desk research of 2026-10-18 on story craft lists a 12-criterion rubric that includes a turn placed late enough to recolour the earlier beats. Its window for the turn is a derived figure with no data row and no scripted check, so the skill states the principle and leaves the figure out (UNTESTED).

**Scene test.** David Mamet, "Drama: a memo to the writers of The Unit" (2010 repost, No Film School). Three questions of a scene: who wants what from whom, what happens if they do not get it, and why now. Used in the story card (SKILL.md, Techniques).

**Therefore and but.** Trey Parker and Matt Stone, guest teachers of the class Story-Telling Strategies at the Tisch School of the Arts, NYU, for the mtvU series *Stand In* (filmed in September 2011, aired from 2011-10-03). Two neighbouring beats are joined by 'therefore' or 'but'; a join that reads 'and then' leaves the story flat. The wording comes from the footage of the class as later write-ups quote it; the press reports of 2011-09-08 (TheWrap, HuffPost UK) confirm the visit, not the words. A working rule of two writers, not a measured effect: `beats-and-budget.md` uses it as the read of the joins.

## 5. Where the sources disagree

1. **Beats a minute.** The family row `beats_per_minute` for narrative is wider than the runtime table in its evidence notes, which puts the count higher in the band: 5 to 6 for 60 seconds, 10 to 12 for 2 minutes and 25 to 30 for 5 minutes. The check enforces the row. The skill follows the row.
1. **Conflict layers.** The serial micro-drama library requires all three layers; the screenwriter prompt and SCR-019 allow one layer and an echo of a second. The plugin follows SCR-019 for standalone pieces up to 5 minutes. For `micro-drama@1` the rule may be too strict (proposal in the report, UNTESTED).
1. **Open loops and endings.** The serial micro-drama library opens two minor loops when it closes a major one and ends on cliffhangers; the screenwriter prompt and SCR-022 end a standalone piece in a ring. Both are right for their product: a series and a single piece.
1. **Beats and shots.** The beat-density section of the prompts of an earlier pipeline of the same author says one script beat usually splits into three or four causal beats; at the price in `dramakit data show profile seedance-2.5/beat_price_s` a beat of that length holds fewer. The split is the shots stage's business. A story beat therefore holds one event and keeps the action simple enough to survive the split.
1. **Visual first and speech first.** Raskin and the screenwriter prompt favour picture and sound; the serial micro-drama library demands speech first because static diffusion drifts. The plugin keeps it a setting: `brief.text_mode`, set at the brief gate.
1. **Motif.** The motif rule is craft guidance with no measured effect: in the prompt trial of 2026-08-17 the motif was already present, named and returning in 9 of 9 texts of both arms. SCR-023 and SCR-033 are therefore taste options.
1. **Plan, then write.** Desk research of 2026-08-21 over 22 sources (earlier pipeline of the same author) found one measurement on current models, in which planning first lost to a single call for 5 of 6 models; the preprint behind the figure that staged writing won 75% of blind comparisons trained its own model for the staged arm and set it against zero-shot prompts. This skill stages story, beats and script because the packages require it, so a check runs between stages; the staging buys conformance to the plan, not consistency.

## 6. What the evidence is, and how small it is

All measured items below are from prompt trials of the screenwriter prompt of an earlier pipeline of the same author, run with Claude Opus on Russian requests, 18 texts per comparison (9 with the doctrine, 9 without) unless stated, and measure compliance with the rule, not the quality of the story. Read the exact rows with `dramakit rules show ID`.

| Finding                                                                                                   | Rule                       | Run                         |
| --------------------------------------------------------------------------------------------------------- | -------------------------- | --------------------------- |
| A paid choice in 9 of 9 texts against about 2 of 9                                                        | SCR-017                    | trial of 2026-08-16         |
| A ring ending in 9 of 9 against about 3 of 9; closed endings 9 of 9 against 7 of 9                        | SCR-022                    | trial of 2026-08-16         |
| Backstory told in words in 1 of 9 against 6 of 9                                                          | SCR-018                    | trial of 2026-08-16         |
| Time of day named in the first paragraph 9 of 9 against 5 of 9; held to the end 9 of 9 against 3 of 9     | SCR-024                    | trial of 2026-08-17         |
| Establishing-only paragraphs 0 of 9 against 9 of 9, but the first paragraph then carried 155 to 285 words | SCR-029                    | trial of 2026-08-16         |
| 5 of 9 texts had no speech at all; a separate speech rule restored it                                     | none: no data row holds it | trial of 2026-08-16         |
| Doctrine texts cost about 35% more; mode collapse was untouched                                           | none: no data row holds it | trial of 2026-08-16         |
| One default given name in 15 of 33 scripts of 10 skills, 3 runs each                                      | SCR-030                    | independent run, 2026-10-18 |

The two lessons for this skill: the doctrine moves compliance and leaves freshness alone, and it silences speech unless the text mode asks for it.

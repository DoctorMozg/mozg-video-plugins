"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const Review = require("../review.js");

const EXAMPLES = path.join(__dirname, "..", "examples");

function example(name) {
  return JSON.parse(fs.readFileSync(path.join(EXAMPLES, `${name}.json`), "utf8"));
}

function harbour(...names) {
  const raw = {};
  for (const name of names) raw[name] = example(name);
  return Review.sectionsOf(raw);
}

function shot(id, start, end, extra) {
  return Object.assign(
    { id, order: 0, track: "V1", start_s: start, end_s: end, origin: "generated", text: id, characters: [], props: [], refs: [], findings: [] },
    extra,
  );
}

function drama(shots, extra) {
  return Object.assign(
    {
      section: "drama",
      needs: [],
      film: { title: "t", package_id: "t", mode: "generated", runtime_s: 12 },
      beats: [],
      shots,
      assets: [],
    },
    extra,
  );
}

function attempt(step, n, state, extra) {
  return Object.assign({ step, n, kind: "video", state, chosen: false, endpoint: "e" }, extra);
}

describe("reading the data files", () => {
  it("leaves a missing or broken section out", () => {
    assert.deepEqual(Review.sectionsOf(undefined), { drama: null, fal: null, animation: null, resolve: null });
    assert.deepEqual(Review.sectionsOf({ drama: "text", fal: null }), { drama: null, fal: null, animation: null, resolve: null });
  });

  it("keeps a section that is there", () => {
    const sections = harbour("drama");
    assert.equal(sections.drama.film.package_id, "harbour-morning");
    assert.equal(sections.fal, null);
  });
});

describe("the gate asked", () => {
  const at = (written_at, gate) => Object.assign({ written_at, needs: [] }, gate ? { gate } : {});

  it("is the gate of the newest section that names one", () => {
    const sections = Review.sectionsOf({
      drama: Object.assign(at("2026-10-18T16:20:00Z", { id: "G5", asks: "a" }), { section: "drama" }),
      fal: Object.assign(at("2026-10-18T17:05:00Z", { id: "takes", asks: "b" }), { section: "fal" }),
      resolve: Object.assign(at("2026-10-18T18:10:00Z"), { section: "resolve" }),
    });
    assert.deepEqual(Review.currentGate(sections), { id: "takes", asks: "b" });
  });

  it("compares the moments, not the text, across time zones", () => {
    const sections = Review.sectionsOf({
      drama: Object.assign(at("2026-10-18T19:00:00+03:00", { id: "G5", asks: "a" }), { section: "drama" }),
      fal: Object.assign(at("2026-10-18T16:30:00Z", { id: "takes", asks: "b" }), { section: "fal" }),
    });
    assert.equal(Review.currentGate(sections).id, "takes");
  });

  it("is none when no section names a gate", () => {
    assert.equal(Review.currentGate(harbour("fal", "resolve")), null);
  });
});

describe("the brief", () => {
  it("lists what the brief says in a fixed order and leaves out what it does not", () => {
    const film = { brief: { style_line: "Muted.", idea: "A harbour wakes.", tone: "" } };
    assert.deepEqual(Review.briefRows(film), [
      ["Idea", "A harbour wakes."],
      ["Style", "Muted."],
    ]);
  });

  it("has no rows for a film without a brief", () => {
    assert.deepEqual(Review.briefRows({ title: "t" }), []);
    assert.deepEqual(Review.briefRows(null), []);
  });

  it("tells a beat by its id, place, act and function", () => {
    const { beats } = harbour("drama").drama;
    assert.equal(Review.beatLine(beats[0]), "b1 · 0:00.0–0:08.0 · hook");
    assert.equal(Review.beatLine(Object.assign({}, beats[1], { act: 2 })), "b2 · 0:08.0–0:16.0 · act 2 · ending");
  });
});

describe("numbers as the page writes them", () => {
  it("writes seconds as minutes and tenths", () => {
    assert.equal(Review.seconds(0), "0:00.0");
    assert.equal(Review.seconds(4), "0:04.0");
    assert.equal(Review.seconds(75.25), "1:15.3");
  });

  it("carries a rounding into the next minute", () => {
    assert.equal(Review.seconds(59.96), "1:00.0");
  });

  it("never writes a negative time", () => {
    assert.equal(Review.seconds(-2), "0:00.0");
  });

  it("writes money in dollars and cents and counts in words", () => {
    assert.equal(Review.money(3.025), "$3.02");
    assert.equal(Review.counted(1, "shot"), "1 shot");
    assert.equal(Review.counted(0, "shot"), "0 shots");
  });

  it("takes the length of the film from whatever reaches furthest", () => {
    const sections = Review.sectionsOf({ drama: drama([shot("a", 0, 14)], { song: { length_s: 20, sections: [] } }) });
    assert.equal(Review.filmLength(sections), 20);
    assert.equal(Review.filmLength(Review.sectionsOf({})), 0);
  });
});

describe("takes", () => {
  const groups = Review.groupTakes(example("fal").attempts);
  const byStep = new Map(groups.map((group) => [group.step, group]));

  it("groups attempts by step in the order the steps first appear", () => {
    assert.deepEqual(
      groups.map((group) => group.step),
      ["harbour-plate", "fisherman-ref", "narration_s01", "harbour-plate-fix1", "s01", "s02", "s03", "s03-redraw1", "s04"],
    );
  });

  it("marks a step with a chosen attempt as chosen, whatever failed before it", () => {
    const s02 = byStep.get("s02");
    assert.equal(s02.state, "chosen");
    assert.equal(s02.chosen.n, 2);
    assert.deepEqual(s02.attempts.map((one) => one.n), [1, 2]);
  });

  it("calls a step whose last attempt still runs open", () => {
    const [group] = Review.groupTakes([attempt("a", 1, "refused"), attempt("a", 2, "pending")]);
    assert.equal(group.state, "open");
  });

  it("calls a step whose last attempt failed lost", () => {
    assert.equal(byStep.get("s04").state, "lost");
  });

  it("calls a step that came back but was not chosen done", () => {
    const [group] = Review.groupTakes([attempt("a", 1, "fetched", { file: "a.mp4" })]);
    assert.equal(group.state, "done");
  });

  it("orders attempts by their number, not by the order written", () => {
    const [group] = Review.groupTakes([attempt("a", 3, "failed"), attempt("a", 1, "failed"), attempt("a", 2, "failed")]);
    assert.deepEqual(group.attempts.map((one) => one.n), [1, 2, 3]);
  });

  it("adds up what every attempt of a step cost", () => {
    assert.equal(byStep.get("s02").usd, 0.48);
    assert.equal(byStep.get("s04").usd, 0);
    const [group] = Review.groupTakes([attempt("a", 1, "verified", { usd: 0.48 }), attempt("a", 2, "verified", { usd: 0.25 })]);
    assert.equal(group.usd, 0.73);
  });

  it("keeps a redraw as a step of its own, tied to the request it draws again", () => {
    const redraw = byStep.get("s03-redraw1");
    assert.equal(redraw.shot, "s03");
    assert.deepEqual(redraw.attempts[0].redraws, { step: "s03", file: "../media/takes/s03/s03-t1.mp4" });
    assert.ok(byStep.has(redraw.attempts[0].redraws.step));
    assert.equal(byStep.get("s03").attempts[0].file, redraw.attempts[0].redraws.file);
  });

  it("keeps who wrote the prompt of an attempt", () => {
    assert.deepEqual(byStep.get("s03-redraw1").attempts[0].prompt, { by: "agent", agent: "takes-writer" });
    assert.equal(byStep.get("s03").attempts[0].prompt, undefined);
  });

  it("counts a take animkit rendered as the take of its shot, beside fal's", () => {
    const sections = Review.sectionsOf({
      drama: drama([shot("s1", 0, 3), shot("s2", 3, 6), shot("s3", 6, 9)]),
      fal: { section: "fal", needs: [], plan: {}, attempts: [attempt("s1", 1, "verified", { file: "s1.mp4" })] },
      animation: {
        section: "animation",
        needs: [],
        attempts: [attempt("s2", 1, "verified", { file: "s2.mp4", endpoint: "animkit/render", usd: 0 })],
      },
    });
    assert.deepEqual(Review.takeCoverage(sections), { total: 3, missing: ["s3"] });
  });
});

describe("what needs the person", () => {
  it("puts errors first, then warnings, then notes, each with its section", () => {
    const needs = Review.needsOf(harbour("drama", "fal", "resolve"));
    assert.deepEqual(
      needs.map((need) => [need.level, need.section]),
      [
        ["error", "drama"],
        ["error", "resolve"],
        ["error", "fal"],
        ["warning", "drama"],
        ["warning", "fal"],
        ["note", "drama"],
      ],
    );
  });

  it("names a step that has no usable take, with its last state and reason", () => {
    const needs = Review.needsOf(harbour("fal")).filter((need) => need.level === "error");
    assert.equal(needs.length, 1);
    assert.equal(needs[0].shot, "s04");
    assert.equal(needs[0].text, "s04 t1 failed: Timed out after 600 s in the queue. No take of the step is usable.");
  });

  it("names a refused step without a reason plainly", () => {
    const fal = { plan: { plan_id: "p", spent_usd: 0 }, attempts: [attempt("a", 2, "refused")] };
    const [need] = Review.needsOf(Review.sectionsOf({ fal }));
    assert.equal(need.text, "a t2 was refused. No take of the step is usable.");
  });

  it("warns when the money spent passes the estimate", () => {
    const fal = example("fal");
    fal.plan.spent_usd = 4;
    const needs = Review.needsOf(Review.sectionsOf({ fal }));
    assert.ok(needs.some((need) => need.level === "warning" && need.text === "Spent $4.00 against an estimate of $3.60."));
  });

  it("stays quiet about money when the plan has no estimate", () => {
    const fal = example("fal");
    delete fal.plan.estimate_usd;
    fal.plan.spent_usd = 400;
    assert.ok(Review.needsOf(Review.sectionsOf({ fal })).every((need) => !need.text.startsWith("Spent")));
  });

  it("counts the shots changed since the approved version", () => {
    const changes = { against: "G3", approved_at: "2026-10-18T15:02:00Z", new: ["a", "b"], changed: ["c"], removed: [] };
    const needs = Review.needsOf(Review.sectionsOf({ drama: drama([], { changes }) }));
    assert.deepEqual(needs, [
      { level: "note", section: "drama", text: "3 shots differ from the version approved at G3: 2 new, 1 changed." },
    ]);
  });

  it("agrees the verb with one changed shot", () => {
    const changes = { against: "G4", approved_at: "2026-10-18T15:02:00Z", new: [], changed: ["c"], removed: [] };
    const [need] = Review.needsOf(Review.sectionsOf({ drama: drama([], { changes }) }));
    assert.equal(need.text, "1 shot differs from the version approved at G4: 1 changed.");
  });

  it("says nothing of changes when none differ", () => {
    const changes = { against: "G3", approved_at: "2026-10-18T15:02:00Z", new: [], changed: [], removed: [] };
    assert.deepEqual(Review.needsOf(Review.sectionsOf({ drama: drama([], { changes }) })), []);
  });
});

describe("the timeline strip", () => {
  it("draws beats, the main line and one audio lane per kind", () => {
    const lanes = Review.stripLanes(harbour("drama"));
    assert.deepEqual(lanes.map((lane) => lane.name), ["Beats", "V1", "A1", "A2"]);
    assert.deepEqual(lanes[2].items.map((item) => item.kind), ["speech"]);
    assert.deepEqual(lanes[3].items.map((item) => item.kind), ["music"]);
  });

  it("marks each shot with its take, its change and its worst finding", () => {
    const v1 = Review.stripLanes(harbour("drama", "fal")).find((lane) => lane.name === "V1");
    assert.deepEqual(
      v1.items.map((item) => [item.shot, item.take, item.change, item.level]),
      [
        ["s01", "chosen", null, null],
        ["s02", "chosen", null, "warning"],
        ["s03", "chosen", "changed", null],
        ["s04", "lost", null, null],
      ],
    );
  });

  it("draws the song with its silent sections and the inserts on V2", () => {
    const song = {
      length_s: 12,
      sections: [
        { name: "intro", start_s: 0, end_s: 2, silent: true },
        { name: "verse", start_s: 2, end_s: 12, silent: false },
      ],
    };
    const shots = [shot("a", 0, 6), shot("b", 6, 12), shot("i", 7, 8, { track: "V2", insert_over: "b" })];
    const lanes = Review.stripLanes(Review.sectionsOf({ drama: drama(shots, { song }) }));
    assert.deepEqual(lanes.map((lane) => lane.name), ["Song", "V2", "V1"]);
    assert.deepEqual(lanes[0].items.map((item) => [item.kind, item.label]), [
      ["silent", "intro (silent)"],
      ["section", "verse"],
    ]);
    assert.deepEqual(lanes[1].items.map((item) => item.shot), ["i"]);
  });

  it("gives a windowed shot the take of the shot it is cut from", () => {
    const shots = [shot("a", 0, 4), shot("b", 4, 6, { window: { from: "a", in_s: 1, out_s: 3 } })];
    const fal = { plan: { plan_id: "p", spent_usd: 0 }, attempts: [attempt("a", 1, "verified", { chosen: true, file: "a.mp4" })] };
    const v1 = Review.stripLanes(Review.sectionsOf({ drama: drama(shots), fal })).find((lane) => lane.name === "V1");
    assert.deepEqual(v1.items.map((item) => item.take), ["chosen", "chosen"]);
  });

  it("draws nothing without the drama section", () => {
    assert.deepEqual(Review.stripLanes(harbour("fal")), []);
  });

  it("puts a shot on its newest redraw that has a take, not on a redraw still waiting", () => {
    const redrawOf = (step, n, state, extra) => attempt(step, n, state, Object.assign({ redraws: { step: "a" } }, extra));
    const v1Takes = (attempts) =>
      Review.stripLanes(Review.sectionsOf({ drama: drama([shot("a", 0, 4)]), fal: { plan: { plan_id: "p", spent_usd: 0 }, attempts } }))
        .find((lane) => lane.name === "V1")
        .items.map((item) => item.take);
    const first = attempt("a", 1, "verified", { file: "a.mp4" });
    assert.deepEqual(v1Takes([first, redrawOf("a-redraw1", 1, "submitted")]), ["done"]);
    assert.deepEqual(v1Takes([first, redrawOf("a-redraw1", 1, "verified", { chosen: true, file: "r1.mp4" })]), ["chosen"]);
    const schedule = Review.animaticSchedule(
      Review.sectionsOf({
        drama: drama([shot("a", 0, 4)]),
        fal: {
          plan: { plan_id: "p", spent_usd: 0 },
          attempts: [first, redrawOf("a-redraw1", 1, "verified", { file: "r1.mp4" }), redrawOf("a-redraw2", 1, "verified", { file: "r2.mp4" })],
        },
      }),
    );
    assert.equal(schedule[0].media.src, "r2.mp4");
  });

  it("draws the conform plan as its tracks, gaps marked", () => {
    const lanes = Review.montageLanes(example("resolve"));
    assert.deepEqual(lanes.map((lane) => lane.name), ["V1", "A1"]);
    assert.deepEqual(lanes[0].items.map((item) => item.kind), ["clip", "clip", "clip", "gap"]);
  });

  it("spaces the ruler so that labels never crowd", () => {
    assert.equal(Review.tickStep(100), 1);
    assert.equal(Review.tickStep(10), 10);
    assert.equal(Review.tickStep(0.01), 300);
  });
});

describe("the storyboard", () => {
  it("is one group when the beats carry no act", () => {
    const groups = Review.cardsByAct(example("drama"));
    assert.deepEqual(groups.map((group) => [group.label, group.shots.length]), [["Shots", 4]]);
  });

  it("groups by act in act order, a shot without one last, play order kept inside", () => {
    const beats = [
      { id: "b2", act: 2, start_s: 6, end_s: 12 },
      { id: "b1", act: 1, start_s: 0, end_s: 6 },
    ];
    const shots = [shot("a", 0, 3, { beat_id: "b1" }), shot("b", 3, 6, { beat_id: "b1" }), shot("c", 6, 9, { beat_id: "b2" }), shot("d", 9, 12)];
    const groups = Review.cardsByAct(drama(shots, { beats }));
    assert.deepEqual(groups.map((group) => [group.label, group.shots.map((one) => one.id)]), [
      ["Act 1", ["a", "b"]],
      ["Act 2", ["c"]],
      ["No act", ["d"]],
    ]);
  });

  it("lets a shot's own act win over its beat's", () => {
    const beats = [{ id: "b1", act: 1, start_s: 0, end_s: 6 }];
    const groups = Review.cardsByAct(drama([shot("a", 0, 3, { beat_id: "b1", act: 2 })], { beats }));
    assert.deepEqual(groups.map((group) => group.label), ["Act 2"]);
  });

  it("is empty without the drama section", () => {
    assert.deepEqual(Review.cardsByAct(null), []);
  });
});

describe("the animatic", () => {
  it("shows sketches before any take exists", () => {
    const schedule = Review.animaticSchedule(harbour("drama"));
    assert.deepEqual(schedule.map((entry) => entry.media), [
      { type: "image", src: "sketches/s01-t1.png" },
      { type: "image", src: "sketches/s02-t1.png" },
      { type: "image", src: "sketches/s03-t1.png" },
      { type: "image", src: "sketches/s04-t1.png" },
    ]);
  });

  it("shows the chosen take, else the last that came back, else the sketch", () => {
    const schedule = Review.animaticSchedule(harbour("drama", "fal"));
    assert.deepEqual(schedule.map((entry) => entry.media.src), [
      "../media/takes/s01/s01-t1.mp4",
      "../media/takes/s02/s02-t2.mp4",
      "../media/takes/s03/s03-redraw1-t1.mp4",
      "sketches/s04-t1.png",
    ]);
  });

  it("starts a window at its place in the take it is cut from", () => {
    const shots = [shot("a", 0, 4), shot("b", 4, 6, { window: { from: "a", in_s: 1.5, out_s: 3.5 } })];
    const fal = { plan: { plan_id: "p", spent_usd: 0 }, attempts: [attempt("a", 1, "verified", { chosen: true, file: "a.mp4" })] };
    const schedule = Review.animaticSchedule(Review.sectionsOf({ drama: drama(shots), fal }));
    assert.deepEqual(schedule[1].media, { type: "video", src: "a.mp4", in_s: 1.5 });
  });

  it("plays an insert with a picture over its base shot", () => {
    const shots = [shot("a", 0, 6, { sketch: "a.png" }), shot("i", 2, 3, { track: "V2", sketch: "i.png" })];
    const schedule = Review.animaticSchedule(Review.sectionsOf({ drama: drama(shots) }));
    assert.equal(Review.frameAt(schedule, 1).entry.shot, "a");
    const over = Review.frameAt(schedule, 2.5);
    assert.equal(over.entry.shot, "i");
    assert.equal(over.offset, 0.5);
  });

  it("keeps the base shot under an insert that has nothing to show yet", () => {
    const shots = [shot("a", 0, 6, { sketch: "a.png" }), shot("i", 2, 3, { track: "V2" })];
    const schedule = Review.animaticSchedule(Review.sectionsOf({ drama: drama(shots) }));
    assert.equal(Review.frameAt(schedule, 2.5).entry.shot, "a");
  });

  it("counts a shot's end as the start of the next", () => {
    const schedule = Review.animaticSchedule(harbour("drama"));
    assert.equal(Review.frameAt(schedule, 4).entry.shot, "s02");
    assert.equal(Review.frameAt(schedule, 16), null);
  });
});

describe("what the judge found", () => {
  const finding = (severity, question, evidence) => ({ severity, question, evidence });

  it("heads the rows with the decision and why it fell so", () => {
    const rows = Review.judgeRows({ decision: "flag", why: "a take is flagged for the person, never edited" });
    assert.equal(rows.decision, "flag");
    assert.equal(rows.head, "Judge flagged it: a take is flagged for the person, never edited");
  });

  it("names each decision in its own words", () => {
    const head = (decision) => Review.judgeRows({ decision, why: "w" }).head;
    assert.equal(head("pass"), "Judge passed it: w");
    assert.equal(head("fix"), "Judge asks for a fix: w");
    assert.equal(head("redraw"), "Judge asks for a redraw: w");
    assert.equal(head("flag"), "Judge flagged it: w");
  });

  it("says where in the take a fault lies, as a moment or a span", () => {
    assert.equal(Review.whenWords(2.1, 2.4), "2.10\u20132.40 s");
    assert.equal(Review.whenWords(2.1), "at 2.10 s");
    assert.equal(Review.whenWords(0), "at 0.00 s");
    assert.equal(Review.whenWords(2.1, 2.1), "at 2.10 s");
  });

  it("leaves the time out when there is no start, and never draws a span that runs backwards", () => {
    assert.equal(Review.whenWords(undefined, undefined), null);
    assert.equal(Review.whenWords(undefined, 2.4), null);
    assert.equal(Review.whenWords("soon", 2.4), null);
    assert.equal(Review.whenWords(2.4, 2.1), "at 2.40 s");
  });

  it("puts the time on the rows of the faults that have one and on no other", () => {
    const rows = Review.judgeRows({
      decision: "redraw",
      why: "w",
      failed: [
        { severity: "critical", question: "Q1?", evidence: "e1", from_s: 2.1, to_s: 2.4 },
        { severity: "major", question: "Q2?", evidence: "e2" },
      ],
      minor: [{ severity: "minor", question: "Q3?", evidence: "e3", from_s: 3.2 }],
    });
    assert.deepEqual(rows.failed, [
      { severity: "critical", question: "Q1?", evidence: "e1", when: "2.10\u20132.40 s" },
      { severity: "major", question: "Q2?", evidence: "e2" },
    ]);
    assert.deepEqual(rows.minor, [{ severity: "minor", question: "Q3?", evidence: "e3", when: "at 3.20 s" }]);
  });

  it("keeps the faults that decide apart from the minor remarks", () => {
    const rows = Review.judgeRows({
      decision: "fix",
      why: "w",
      failed: [finding("critical", "Q1?", "e1")],
      minor: [finding("minor", "Q2?", "e2")],
    });
    assert.deepEqual(rows.failed, [{ severity: "critical", question: "Q1?", evidence: "e1" }]);
    assert.deepEqual(rows.minor, [{ severity: "minor", question: "Q2?", evidence: "e2" }]);
  });

  it("draws a scan finding once, as its evidence only repeats it", () => {
    const [redraw] = example("fal").attempts.filter((one) => one.step === "s03-redraw1");
    const [freeze] = Review.judgeRows(redraw.judge).failed;
    assert.match(freeze.question, /^freeze: /);
    assert.equal("evidence" in freeze, false);
    const [own] = Review.judgeRows({ decision: "flag", why: "w", failed: [finding("major", "Q?", "seen")] }).failed;
    assert.equal(own.evidence, "seen");
  });

  it("has no rows for a pass that found nothing", () => {
    const rows = Review.judgeRows({ decision: "pass", why: "w" });
    assert.deepEqual([rows.failed, rows.minor, rows.notes], [[], [], []]);
  });

  it("carries the line about what was not judged", () => {
    const rows = Review.judgeRows({ decision: "pass", why: "w", not_judged: "motion is not judged" });
    assert.deepEqual(rows.notes, ["motion is not judged"]);
  });

  it("reads the judge blocks of the fal example", () => {
    const judged = example("fal").attempts.filter((one) => one.judge);
    assert.deepEqual(
      judged.map((one) => [one.step, one.judge.decision]),
      [
        ["harbour-plate", "fix"],
        ["harbour-plate-fix1", "pass"],
        ["s01", "pass"],
        ["s02", "relip"],
        ["s03", "redraw"],
        ["s03-redraw1", "flag"],
      ],
    );
    for (const one of judged) assert.ok(Review.judgeRows(one.judge).head.length > 0);
  });

  it("times the faults of the redrawn take in the fal example", () => {
    const [take] = example("fal").attempts.filter((one) => one.step === "s03");
    const rows = Review.judgeRows(take.judge);
    assert.deepEqual(rows.failed.map((one) => one.when), ["2.10\u20132.40 s"]);
    assert.deepEqual(rows.minor.map((one) => one.when), ["at 3.20 s"]);
    assert.equal(rows.notes.length, 1);
  });

  it("lists the flagged take among the needs the writer put there", () => {
    const needs = Review.needsOf(harbour("fal"));
    const flagged = needs.filter((need) => need.shot === "s03");
    assert.deepEqual(flagged.map((need) => need.level), ["warning"]);
  });
});

describe("measures and face drift", () => {
  const take = (step, n) => example("fal").attempts.find((one) => one.step === step && one.n === n);

  it("heads a relip as the user's choice, not the judge's", () => {
    const rows = Review.judgeRows({ decision: "relip", why: "the lips trail the speech" });
    assert.equal(rows.head, "User asked for a relip: the lips trail the speech");
  });

  it("puts every measure of the spoken take of the fal example on its own line", () => {
    const view = Review.metricRows(take("s02", 2).metrics);
    assert.deepEqual(
      view.rows.map((row) => [row.label, row.text]),
      [
        ["The fisherman", "similarity 0.74 (min 0.66) \u00b7 skin a* 15.2 b* 18.7, drift 2.3"],
        ["audio follow", "peak 0.81, lag +0.02 s"],
        ["lip offset", "sound 240 ms late (peak 0.58), The fisherman"],
        ["The fisherman", "voice similarity 0.83 over 3.4 s of speech"],
        ["prefilter", "exposure 0.44 \u00b7 blur 2.6 \u00b7 hash c3e1f4d0b6a29871"],
      ],
    );
    assert.equal(
      view.method,
      "yunet 2023mar, auraface 1.0, mediapipe-face-landmarker 0.10.21, ffmpeg 7.1, speechbrain/spkrec-ecapa-voxceleb 0f99f2d0",
    );
  });

  it("names an extra face, the flags as written and a face nobody could read", () => {
    const rows = Review.metricRows(take("s03-redraw1", 1).metrics).rows;
    assert.deepEqual(rows.slice(0, 3).map((row) => [row.label, row.flags, row.unread === true]), [
      ["The fisherman", ["copy paste"], false],
      ["The fisherman", ["reflection"], false],
      ["The fisherman", [], true],
    ]);
    assert.equal(Review.metricRows(take("s03", 1).metrics).rows[1].label, "extra face");
  });

  it("says cannot tell for a reading under its floor and never shows its value", () => {
    const rows = Review.metricRows({
      audio_follow: { readable: false, peak: 0.12 },
      lip_offset: { readable: false, ms: 170, peak: 0.16, person: "A" },
    }).rows;
    assert.deepEqual(rows, [
      { label: "audio follow", text: "cannot tell", unread: true },
      { label: "lip offset", text: "cannot tell", unread: true },
    ]);
  });

  it("says the mouth does not follow the speech, with its peak, where the measure found so", () => {
    const rows = Review.metricRows({
      lip_offset: { readable: false, peak: 0.09, person: "The fisherman", follows: false },
    }).rows;
    assert.deepEqual(rows, [
      { label: "lip offset", text: "the mouth does not follow the speech within 300 ms (peak 0.09), The fisherman", unread: true },
    ]);
  });

  it("gives each speaking person a row, an unread voice with the speech it heard and never its value", () => {
    const rows = Review.metricRows({
      speaker: [
        { person: "A", readable: true, similarity: 0.614, speech_s: 5.26, reference: "a".repeat(64) },
        { person: "B", readable: false, similarity: 0.2, speech_s: 1.2 },
        { person: "C", readable: false },
      ],
    }).rows;
    assert.deepEqual(rows, [
      { label: "A", text: "voice similarity 0.61 over 5.3 s of speech" },
      { label: "B", text: "voice: cannot tell (1.2 s of speech)", unread: true },
      { label: "C", text: "voice: cannot tell", unread: true },
    ]);
  });

  it("adds the skin's distance from the face sheet and the warm share where they were measured", () => {
    const rows = Review.metricRows({
      faces: [{ person: "A", readable: true, skin: { a: 15.2, b: 18.7, drift: 2.3, sheet_drift: 4.1 } }],
      prefilter: { exposure: 0.44, blur: 2.6, warm_share: 0.31, hash: "c3e1f4d0b6a29871" },
    }).rows;
    assert.deepEqual(rows.map((row) => row.text), [
      "skin a* 15.2 b* 18.7, drift 2.3, 4.1 from the sheet",
      "exposure 0.44 \u00b7 blur 2.6 \u00b7 warm 0.31 \u00b7 hash c3e1f4d0b6a29871",
    ]);
  });

  it("says when no face was found, and links a take the file may repeat", () => {
    const rows = Review.metricRows({
      faces: [],
      prefilter: { exposure: 0.5, blur: 2, hash: "f0e1c3c7870f1e7c", duplicate_of: "../media/takes/s01/s01-t1.mp4" },
    }).rows;
    assert.deepEqual(rows[0], { label: "faces", text: "none found" });
    assert.equal(rows[1].repeats, "../media/takes/s01/s01-t1.mp4");
  });

  it("words an offset by which comes first, as the measure signs it", () => {
    assert.deepEqual([40, -240, 0.4].map(Review.offsetWords), ["sound 40 ms early", "sound 240 ms late", "in sync"]);
  });

  it("finds the curve only where the fal section sends one", () => {
    assert.equal(Review.driftOf(harbour("drama")), null);
    const fal = example("fal");
    delete fal.drift;
    assert.equal(Review.driftOf(Review.sectionsOf({ fal })), null);
    assert.equal(Review.driftOf(harbour("fal")).length, 1);
  });

  it("draws the curve of the fal example in film order, the outlier lowest", () => {
    const fal = example("fal");
    const curve = Review.driftCurve(fal.drift[0], fal.attempts, 480, 120);
    assert.equal(curve.person, "The fisherman");
    assert.equal(curve.floor, 0);
    assert.deepEqual(
      curve.points.map((point) => [point.x, point.y, point.shot, point.take, point.outlier]),
      [
        [0, 31.2, "s02", "s02 t2", false],
        [240, 74.4, "s03", "s03 t1", true],
        [480, 8.4, "s03", "s03-redraw1 t1", false],
      ],
    );
  });

  it("lowers the axis for a take that scored below zero and centres a lone take", () => {
    const below = Review.driftCurve({ person: "A", points: [{ step: "s1", n: 1, similarity: 1 }, { step: "s2", n: 1, similarity: -0.2 }] }, [], 100, 60);
    assert.equal(below.floor, -0.2);
    assert.deepEqual(below.points.map((point) => [point.x, point.y, point.shot]), [[0, 0, null], [100, 60, null]]);
    const lone = Review.driftCurve({ person: "A", points: [{ step: "s1", n: 2, similarity: 0.5 }] }, [], 100, 60);
    assert.deepEqual([lone.points[0].x, lone.points[0].y, lone.points[0].take], [50, 30, "s1 t2"]);
  });
});

describe("the pick among candidates", () => {
  const take = (step, n) => example("fal").attempts.find((one) => one.step === step && one.n === n);

  it("puts the pick of the fal example under its chosen take and none under the take it beat", () => {
    const picked = take("s01", 1);
    assert.equal(picked.chosen, true);
    assert.deepEqual(Review.pickLine(picked.pick), {
      text: "Picked over t2 in both orders",
      why: "the mist clears across the harbour mouth; in t2 it hangs still",
      state: "applied",
    });
    assert.equal(take("s01", 2).pick, undefined);
  });

  it("says a pick is only offered until the user applies it", () => {
    assert.deepEqual(Review.pickLine({ over: [1], both_orders: true, applied: false }), {
      text: "Picked over t1 in both orders; offered, not applied",
      why: null,
      state: "offered",
    });
  });

  it("says a take named in one order only holds no pick", () => {
    const line = Review.pickLine({ over: [2], both_orders: false, applied: false, why: "steadier" });
    assert.deepEqual(line, { text: "Named over t2 in one order only, so the pick does not hold", why: "steadier", state: "void" });
  });

  it("says a keep with no take beaten is the only take kept", () => {
    assert.deepEqual(Review.pickLine({ over: [], both_orders: true, applied: true, why: "kept by the user's word" }), {
      text: "Kept as the only take",
      why: "kept by the user's word",
      state: "applied",
    });
  });

  it("names every take it was picked over", () => {
    assert.equal(Review.pickLine({ over: [1, 3], both_orders: true, applied: true }).text, "Picked over t1 and t3 in both orders");
    assert.equal(Review.pickLine({ over: [1, 2, 4], both_orders: true, applied: true }).text, "Picked over t1, t2 and t4 in both orders");
  });
});

describe("QC rows", () => {
  const qc = (shot, code, extra) =>
    Object.assign({ shot, code, severity: "issue", disposition: "open", source: "judge", decided_by: "none" }, extra);
  const film = (...ids) => drama(ids.map((id, at) => shot(id, at, at + 1)));
  const withRows = (rows, shots = []) =>
    Review.sectionsOf({ drama: film(...shots), fal: { plan: { plan_id: "p", spent_usd: 0 }, attempts: [], qc: rows } });
  const order = (sections) => Review.qcByShot(sections).map((group) => group.shot);
  const codes = (sections) => Review.qcByShot(sections)[0].rows.map((row) => row.code);

  describe("reading them", () => {
    it("takes the rows of every section that has some, in the order the sections are listed", () => {
      const rows = Review.qcRowsOf(harbour("drama", "fal", "resolve"));
      assert.deepEqual(
        rows.map((row) => [row.shot, row.code, row.source]),
        [
          ["s03", "morphing", "judge"],
          ["s03", "freeze", "judge"],
          ["s03", "framing", "judge"],
          ["s04", "black_frames", "check"],
        ],
      );
    });

    it("finds none in a 0.3.0 section, which has no field for them", () => {
      const sections = harbour("drama");
      assert.deepEqual(Review.qcRowsOf(sections), []);
      assert.equal(Review.qcWritten(sections), false);
      assert.deepEqual(Review.qcByShot(sections), []);
    });

    it("tells an empty list, a check that found nothing, from a section that has no list", () => {
      assert.equal(Review.qcWritten(withRows([])), true);
      assert.deepEqual(Review.qcByShot(withRows([])), []);
      assert.equal(Review.qcWritten(Review.sectionsOf({ fal: { plan: { plan_id: "p", spent_usd: 0 }, attempts: [] } })), false);
    });

    it("ignores a field that is no list", () => {
      const sections = Review.sectionsOf({ fal: { qc: "none" }, resolve: { qc: null } });
      assert.equal(Review.qcWritten(sections), false);
      assert.deepEqual(Review.qcRowsOf(sections), []);
    });

    it("has nothing without any section", () => {
      const sections = Review.sectionsOf(undefined);
      assert.deepEqual([Review.qcRowsOf(sections), Review.qcWritten(sections), Review.qcByShot(sections)], [[], false, []]);
    });
  });

  describe("by shot", () => {
    it("lists the shots as the film plays them, and the shots it does not list last", () => {
      const rows = [qc("c", "x"), qc("zz", "x"), qc("a", "x"), qc("x10", "x"), qc("x9", "x")];
      assert.deepEqual(order(withRows(rows, ["a", "b", "c"])), ["a", "c", "x9", "x10", "zz"]);
    });

    it("counts the digits of a shot id as a number when no film is there to give the order", () => {
      const sections = Review.sectionsOf({ fal: { qc: [qc("s10", "x"), qc("s2", "x"), qc("s1", "x")] } });
      assert.deepEqual(order(sections), ["s1", "s2", "s10"]);
    });

    it("gathers the rows of one shot from different sections under it", () => {
      const groups = Review.qcByShot(harbour("drama", "fal", "resolve"));
      assert.deepEqual(
        groups.map((group) => [group.shot, group.rows.length]),
        [
          ["s03", 3],
          ["s04", 1],
        ],
      );
    });

    it("puts a blocker before an issue before an fyi", () => {
      const rows = [qc("a", "p", { severity: "fyi" }), qc("a", "q", { severity: "blocker" }), qc("a", "r")];
      assert.deepEqual(codes(withRows(rows, ["a"])), ["q", "r", "p"]);
    });

    it("puts what is open before what is closed, even a closed blocker before nothing open", () => {
      const rows = [
        qc("a", "closed-blocker", { severity: "blocker", disposition: "best_possible", decided_by: "user" }),
        qc("a", "open-fyi", { severity: "fyi" }),
        qc("a", "closed-fyi", { severity: "fyi", disposition: "creative_intent", decided_by: "agent" }),
      ];
      assert.deepEqual(codes(withRows(rows, ["a"])), ["open-fyi", "closed-blocker", "closed-fyi"]);
    });

    it("counts a row that will be fixed as still open", () => {
      const rows = [qc("a", "p", { disposition: "will_fix", decided_by: "agent" }), qc("a", "q", { disposition: "best_possible", decided_by: "user" })];
      const [group] = Review.qcByShot(withRows(rows, ["a"]));
      assert.deepEqual([group.open, group.closed], [1, 1]);
    });

    it("settles a tie by code, reading digits as numbers", () => {
      const rows = [qc("a", "q10"), qc("a", "q9"), qc("a", "b")];
      assert.deepEqual(codes(withRows(rows, ["a"])), ["b", "q9", "q10"]);
    });

    it("puts a severity this page does not know after the ones it does", () => {
      const rows = [qc("a", "new", { severity: "catastrophe" }), qc("a", "old", { severity: "fyi" })];
      assert.deepEqual(codes(withRows(rows, ["a"])), ["old", "new"]);
    });

    it("leaves the order of the section's own list as written", () => {
      const rows = [qc("b", "y"), qc("a", "z", { severity: "blocker" }), qc("a", "x", { severity: "fyi" })];
      const sections = withRows(rows, ["a", "b"]);
      Review.qcByShot(sections);
      assert.deepEqual(sections.fal.qc.map((row) => row.code), ["y", "z", "x"]);
    });

    it("reads the fal and resolve examples as two shots, the worst first in each", () => {
      const groups = Review.qcByShot(harbour("drama", "fal", "resolve"));
      assert.deepEqual(
        groups.map((group) => [group.shot, group.rows.map((row) => row.code), group.open, group.closed, group.blockers]),
        [
          ["s03", ["morphing", "freeze", "framing"], 2, 1, 1],
          ["s04", ["black_frames"], 1, 0, 1],
        ],
      );
    });
  });

  describe("counted", () => {
    it("counts open rows and the blockers among them, and leaves a closed blocker out", () => {
      const rows = [
        qc("a", "p", { severity: "blocker" }),
        qc("a", "q", { severity: "blocker", disposition: "creative_intent", decided_by: "user" }),
        qc("b", "r"),
      ];
      assert.deepEqual(Review.qcSummary(rows), { total: 3, open: 2, closed: 1, blockers: 1 });
    });

    it("counts nothing in an empty list", () => {
      assert.deepEqual(Review.qcSummary([]), { total: 0, open: 0, closed: 0, blockers: 0 });
    });

    it("says it in a line, and says plainly that there are no rows", () => {
      assert.equal(Review.qcLine({ total: 0, open: 0, closed: 0, blockers: 0 }), "No QC rows.");
      assert.equal(Review.qcLine({ total: 4, open: 3, closed: 1, blockers: 2 }), "3 open (2 blockers), 1 closed");
      assert.equal(Review.qcLine({ total: 2, open: 1, closed: 1, blockers: 1 }), "1 open (1 blocker), 1 closed");
      assert.equal(Review.qcLine({ total: 2, open: 0, closed: 2, blockers: 0 }), "0 open, 2 closed");
    });
  });

  describe("one row in words", () => {
    it("makes an open blocker stand out", () => {
      const view = Review.qcRowView(qc("a", "morphing", { severity: "blocker" }));
      assert.deepEqual([view.severity, view.standsOut, view.closed, view.state], ["blocker", true, false, "open"]);
    });

    it("lets a blocker that was decided stop standing out, and reads it as closed", () => {
      const view = Review.qcRowView(qc("a", "morphing", { severity: "blocker", disposition: "best_possible", decided_by: "user" }));
      assert.deepEqual([view.standsOut, view.closed, view.state], [false, true, "closed: best possible"]);
    });

    it("keeps an issue from standing out, however open", () => {
      assert.equal(Review.qcRowView(qc("a", "freeze")).standsOut, false);
    });

    it("says closed on both closed dispositions and on neither of the others", () => {
      const state = (disposition) => Review.qcRowView(qc("a", "c", { disposition }));
      assert.deepEqual([state("best_possible").closed, state("best_possible").state], [true, "closed: best possible"]);
      assert.deepEqual([state("creative_intent").closed, state("creative_intent").state], [true, "closed: creative intent"]);
      assert.deepEqual([state("will_fix").closed, state("will_fix").state], [false, "will fix"]);
      assert.deepEqual([state("open").closed, state("open").state], [false, "open"]);
    });

    it("shows who decided and what found it", () => {
      const view = (source, decided_by) => Review.qcRowView(qc("a", "c", { source, decided_by }));
      assert.deepEqual([view("judge", "none").source, view("judge", "none").decided], ["from judge", "not decided"]);
      assert.deepEqual([view("check", "user").source, view("check", "user").decided], ["from check", "decided by user"]);
      assert.deepEqual([view("agent", "agent").source, view("agent", "agent").decided], ["from agent", "decided by agent"]);
      assert.equal(view("user", "user").source, "from user");
    });

    it("shows a word it does not know as written", () => {
      const view = Review.qcRowView(qc("a", "c", { disposition: "wait_and_see", decided_by: "owner" }));
      assert.deepEqual([view.state, view.closed, view.decided], ["wait and see", false, "decided by owner"]);
    });

    it("carries the note when there is one and nothing when there is not", () => {
      assert.equal(Review.qcRowView(qc("a", "c", { note: "Held for 0.75 s." })).note, "Held for 0.75 s.");
      assert.equal(Review.qcRowView(qc("a", "c")).note, null);
    });
  });
});

describe("cut pairs", () => {
  const side = (step, extra) => Object.assign({ step }, extra);
  const question = (severity, answer, extra) => Object.assign({ question: `${severity} ${answer}?`, severity, answer }, extra);
  const pair = (extra) =>
    Object.assign(
      { join: "a-b", earlier: side("a"), later: side("b"), questions: [], decision: "pass", why: "w" },
      extra,
    );
  const withPairs = (pairs) => Review.sectionsOf({ fal: { plan: { plan_id: "p", spent_usd: 0 }, attempts: [], pairs } });

  describe("reading them", () => {
    it("reads the one join of the fal example, flagged on the later take", () => {
      const [only] = Review.pairsOf(harbour("fal"));
      const rows = Review.pairRows(only);
      assert.deepEqual([rows.join, rows.kind, rows.decision], ["s01-s02", "cut", "flag"]);
      assert.equal(rows.head, "Pair flagged: a major fault on a cut, and the redraw of s02 was refused, so the person decides");
      assert.deepEqual(rows.sides.map((one) => [one.step, one.shot, one.faulted]), [["s01", "s01", false], ["s02", "s02", true]]);
      assert.deepEqual([rows.failed.length, rows.unverified.length, rows.passed.length], [1, 0, 2]);
    });

    it("is null without the field, a list when fal sent one, even an empty one", () => {
      assert.equal(Review.pairsOf(harbour("drama", "resolve")), null);
      assert.equal(Review.pairsOf(Review.sectionsOf({ fal: { plan: { plan_id: "p", spent_usd: 0 }, attempts: [] } })), null);
      assert.deepEqual(Review.pairsOf(withPairs([])), []);
    });

    it("ignores a field that is no list, and pairs another section carries", () => {
      assert.equal(Review.pairsOf(withPairs("none")), null);
      assert.equal(Review.pairsOf(Review.sectionsOf({ drama: { pairs: [pair()] } })), null);
    });
  });

  describe("the two frames", () => {
    it("opens each take on the frame the judge saw and says which point it is", () => {
      const rows = Review.pairRows(
        pair({ earlier: side("a", { file: "a.mp4", at_s: 3.96 }), later: side("b", { file: "b.mp4", at_s: 0.5 }) }),
      );
      assert.deepEqual(
        rows.sides.map((one) => [one.role, one.src, one.frame]),
        [
          ["earlier", "a.mp4#t=3.96", "out point at 3.96 s"],
          ["later", "b.mp4#t=0.5", "in point at 0.50 s"],
        ],
      );
    });

    it("opens a take whose frame is its first a tenth in, as every other video on the page", () => {
      const [, later] = Review.pairRows(pair({ later: side("b", { file: "b.mp4", at_s: 0 }) })).sides;
      assert.deepEqual([later.src, later.frame], ["b.mp4#t=0.1", "in point at 0.00 s"]);
    });

    it("names the point alone when the frame has no time, and has no player before the take is fetched", () => {
      const [earlier, later] = Review.pairRows(pair({ earlier: side("a", { file: "a.mp4" }) })).sides;
      assert.deepEqual([earlier.src, earlier.frame], ["a.mp4#t=0.1", "out point"]);
      assert.deepEqual([later.src, later.shot, later.frame], [null, null, "in point"]);
    });

    it("marks no side on a pass and only the side named on a fault", () => {
      const faulted = (extra) => Review.pairRows(pair(extra)).sides.map((one) => one.faulted);
      assert.deepEqual(faulted({}), [false, false]);
      assert.deepEqual(faulted({ decision: "redraw", faulted: "earlier" }), [true, false]);
      assert.deepEqual(faulted({ decision: "flag", faulted: "later" }), [false, true]);
    });
  });

  describe("the questions", () => {
    it("puts the failed questions worst first, keeping the order asked within a severity", () => {
      const rows = Review.pairRows(
        pair({
          decision: "redraw",
          faulted: "later",
          questions: [
            question("minor", "fail", { question: "m1", evidence: "e" }),
            question("major", "fail", { question: "j1", evidence: "e" }),
            question("critical", "fail", { question: "c1", evidence: "e" }),
            question("major", "fail", { question: "j2", evidence: "e" }),
          ],
        }),
      );
      assert.deepEqual(rows.failed.map((one) => one.question), ["c1", "j1", "j2", "m1"]);
    });

    it("keeps apart what failed, what the frames could not settle and what agreed", () => {
      const rows = Review.pairRows(
        pair({ questions: [question("major", "pass"), question("critical", "unverified"), question("minor", "fail", { evidence: "e" })] }),
      );
      assert.deepEqual(
        [rows.failed, rows.unverified, rows.passed],
        [
          [{ severity: "minor", question: "minor fail?", evidence: "e" }],
          [{ severity: "critical", question: "critical unverified?" }],
          [{ severity: "major", question: "major pass?" }],
        ],
      );
    });

    it("counts an answer this page does not know as unsettled, never as a pass", () => {
      const rows = Review.pairRows(pair({ questions: [question("major", "maybe")] }));
      assert.deepEqual([rows.failed.length, rows.unverified.length, rows.passed.length], [0, 1, 0]);
    });

    it("puts a severity this page does not know after the ones it does", () => {
      const rows = Review.pairRows(
        pair({ questions: [question("grave", "fail", { evidence: "e" }), question("minor", "fail", { evidence: "e" })] }),
      );
      assert.deepEqual(rows.failed.map((one) => one.severity), ["minor", "grave"]);
    });

    it("has no rows for a join judged on no question", () => {
      const rows = Review.pairRows(pair());
      assert.deepEqual([rows.failed, rows.unverified, rows.passed], [[], [], []]);
    });

    it("leaves the order of the written questions as it was", () => {
      const written = pair({ questions: [question("minor", "fail", { evidence: "e" }), question("critical", "fail", { evidence: "e" })] });
      Review.pairRows(written);
      assert.deepEqual(written.questions.map((one) => one.severity), ["minor", "critical"]);
    });
  });

  describe("the decision", () => {
    it("names each decision in its own words, and one it does not know as written", () => {
      const head = (decision) => Review.pairRows(pair({ decision, why: "w" })).head;
      assert.equal(head("pass"), "Pair passed: w");
      assert.equal(head("redraw"), "Pair asks for a redraw: w");
      assert.equal(head("flag"), "Pair flagged: w");
      assert.equal(head("hold_for_owner"), "Pair judge: hold for owner: w");
    });

    it("has no kind when the plan gave none", () => {
      assert.equal(Review.pairRows(pair()).kind, null);
      assert.equal(Review.pairRows(pair({ kind: "continuous" })).kind, "continuous");
    });

    it("counts the joins by decision, a word it does not know as other", () => {
      const pairs = ["pass", "pass", "redraw", "flag", "hold"].map((decision) => pair({ decision }));
      assert.deepEqual(Review.pairSummary(pairs), { total: 5, pass: 2, redraw: 1, flag: 1, other: 1 });
      assert.deepEqual(Review.pairSummary([]), { total: 0, pass: 0, redraw: 0, flag: 0, other: 0 });
    });

    it("says it in a line that names only the decisions there are, and plainly when none was judged", () => {
      assert.equal(Review.pairLine({ total: 0, pass: 0, redraw: 0, flag: 0, other: 0 }), "No join judged.");
      assert.equal(Review.pairLine({ total: 1, pass: 0, redraw: 0, flag: 1, other: 0 }), "1 join: 1 flagged");
      assert.equal(Review.pairLine({ total: 5, pass: 2, redraw: 1, flag: 1, other: 1 }), "5 joins: 2 passed, 1 to redraw, 1 flagged, 1 other");
    });

    it("adds no need of its own, since the writer lists what needs the person", () => {
      const without = harbour("fal");
      delete without.fal.pairs;
      assert.deepEqual(Review.needsOf(harbour("fal")), Review.needsOf(without));
    });
  });
});

describe("observed against planned", () => {
  const difference = { about: "hero: right hand", planned: "nothing named", observed: "a cup" };
  const row = (shotId, extra, proposal) =>
    Object.assign(
      { shot: shotId, differences: [difference], proposal: Object.assign({ kind: "retake", text: "t", status: "open" }, proposal) },
      extra,
    );
  const withRows = (rows, shots = []) =>
    Review.sectionsOf({ drama: drama(shots.map((id, at) => shot(id, at, at + 1)), { observed: rows }) });

  describe("reading them", () => {
    it("reads the one row of the drama example: s03 compared at its out point, a sentence carried into s04", () => {
      const [only] = Review.observedOf(harbour("drama"));
      const view = Review.observedRowView(only);
      assert.deepEqual([view.shot, view.at, view.target, view.status, view.open], ["s03", "at 3.96 s", "s04", "open", true]);
      assert.equal(view.change, "Carry a sentence into the next shot: The fisherman sits in the stern of the small blue boat with an oar in his right hand.");
      assert.deepEqual(view.differences.map((one) => one.about), ["fisherman: screen position", "fisherman: right hand", "Small blue boat: where"]);
    });

    it("is null without the field, a list when drama sent one, even an empty one", () => {
      assert.equal(Review.observedOf(harbour("fal", "resolve")), null);
      assert.equal(Review.observedOf(Review.sectionsOf({ drama: drama([]) })), null);
      assert.deepEqual(Review.observedOf(withRows([])), []);
    });

    it("ignores a field that is no list, and rows another section carries", () => {
      assert.equal(Review.observedOf(withRows({ shot: "a" })), null);
      assert.equal(Review.observedOf(Review.sectionsOf({ fal: { observed: [row("a")] } })), null);
    });

    it("lists the rows as the film plays the shots, those it does not list last, and leaves the written list alone", () => {
      const rows = [row("c"), row("x10"), row("a", { at_s: 2 }), row("x9"), row("a", { at_s: 1 })];
      const sections = withRows(rows, ["a", "b", "c"]);
      assert.deepEqual(
        Review.observedOf(sections).map((one) => [one.shot, one.at_s]),
        [["a", 2], ["a", 1], ["c", undefined], ["x9", undefined], ["x10", undefined]],
      );
      assert.deepEqual(sections.drama.observed.map((one) => one.shot), ["c", "x10", "a", "x9", "a"]);
    });
  });

  describe("one row in words", () => {
    it("names each kind of change in its own words, and one it does not know as written", () => {
      const change = (kind) => Review.observedRowView(row("a", {}, { kind, text: "t" })).change;
      assert.equal(change("start_state"), "Start the next shot from what the take shows: t");
      assert.equal(change("carried_sentence"), "Carry a sentence into the next shot: t");
      assert.equal(change("retake"), "Retake to the plan: t");
      assert.equal(change("new_prompt"), "new prompt: t");
    });

    it("keeps a proposal open until it is accepted or rejected, whatever other word is sent", () => {
      const view = (status) => Review.observedRowView(row("a", {}, { status }));
      assert.deepEqual([view("open").open, view("accepted").open, view("rejected").open], [true, false, false]);
      assert.deepEqual([view("on_hold").open, view("on_hold").status], [true, "on hold"]);
    });

    it("has no time and no target when the row names none", () => {
      const view = Review.observedRowView(row("a"));
      assert.deepEqual([view.at, view.target], [null, null]);
    });

    it("carries every difference as written", () => {
      assert.deepEqual(Review.observedRowView(row("a")).differences, [difference]);
    });
  });

  describe("counted", () => {
    it("counts the open proposals and the answered ones", () => {
      const rows = [row("a"), row("b", {}, { status: "accepted" }), row("c", {}, { status: "rejected" }), row("d", {}, { status: "later" })];
      assert.deepEqual(Review.observedSummary(rows), { total: 4, open: 2, answered: 2 });
      assert.deepEqual(Review.observedSummary([]), { total: 0, open: 0, answered: 0 });
    });

    it("says it in a line, and plainly when no take was compared", () => {
      assert.equal(Review.observedLine({ total: 0, open: 0, answered: 0 }), "No take compared.");
      assert.equal(Review.observedLine({ total: 3, open: 1, answered: 2 }), "1 open, 2 answered");
    });

    it("adds no need of its own, since the writer lists what needs the person", () => {
      const without = harbour("drama");
      delete without.drama.observed;
      assert.deepEqual(Review.needsOf(harbour("drama")), Review.needsOf(without));
    });
  });
});

describe("the canon of a series episode", () => {
  const entry = (rule, extra) => Object.assign({ rule, kind: "scripted", level: "error", text: rule }, extra);
  const withCanon = (canon) => Review.sectionsOf({ drama: drama([], { canon }) });

  describe("reading it", () => {
    it("renders both entries of the drama example, the open one first and the cleared one with what cleared it", () => {
      const views = Review.canonOf(harbour("drama")).map(Review.canonEntryView);
      assert.deepEqual(
        views.map((view) => [view.rule, view.kind, view.level, view.open, view.state]),
        [
          ["CAN-004", "scripted check", "error", true, "open"],
          ["CAN-012", "judged", "warning", false, "cleared by ruling-1 of the series bible: the echo is meant"],
        ],
      );
      assert.deepEqual([views[0].path, views[0].fix], ["assets[1].plate_id", "Cast the fisherman's oilskin plate for s03."]);
      assert.equal(views[1].fix, null);
    });

    it("finds the open entry of the example among the needs, where the writer put it", () => {
      const [open] = Review.canonOf(harbour("drama"));
      const needs = Review.needsOf(harbour("drama")).filter((need) => need.rule === open.rule);
      assert.deepEqual(
        needs.map((need) => [need.level, need.section, need.shot, need.where, need.text]),
        [["error", "drama", "s03", open.path, open.text]],
      );
    });

    it("is null without the field, a list when drama sent one, even an empty one", () => {
      assert.equal(Review.canonOf(harbour("fal", "resolve")), null);
      assert.equal(Review.canonOf(Review.sectionsOf({ drama: drama([]) })), null);
      assert.deepEqual(Review.canonOf(withCanon([])), []);
    });

    it("ignores a field that is no list, and a list another section carries", () => {
      assert.equal(Review.canonOf(withCanon({ rule: "CAN-001" })), null);
      assert.equal(Review.canonOf(Review.sectionsOf({ fal: { canon: [entry("CAN-001")] } })), null);
    });

    it("lists the open entries first, each group as written, and leaves the written list alone", () => {
      const written = [entry("a", { cleared_by: "r" }), entry("b"), entry("c", { cleared_by: "r" }), entry("d")];
      const sections = withCanon(written);
      assert.deepEqual(Review.canonOf(sections).map((one) => one.rule), ["b", "d", "a", "c"]);
      assert.deepEqual(sections.drama.canon.map((one) => one.rule), ["a", "b", "c", "d"]);
    });
  });

  describe("one entry in words", () => {
    it("shows a kind it does not know as written, and no place or fix when the entry names none", () => {
      const view = Review.canonEntryView(entry("CAN-001", { kind: "cross_checked" }));
      assert.deepEqual([view.kind, view.path, view.fix], ["cross checked", null, null]);
    });
  });

  describe("counted", () => {
    it("counts the open entries and the cleared ones", () => {
      const entries = [entry("a"), entry("b", { cleared_by: "r" }), entry("c")];
      assert.deepEqual(Review.canonSummary(entries), { total: 3, open: 2, cleared: 1 });
      assert.deepEqual(Review.canonSummary([]), { total: 0, open: 0, cleared: 0 });
    });

    it("says it in a line, and plainly when no rule is broken", () => {
      assert.equal(Review.canonLine({ total: 0, open: 0, cleared: 0 }), "No rule of canon broken.");
      assert.equal(Review.canonLine({ total: 2, open: 1, cleared: 1 }), "1 open, 1 cleared");
    });

    it("adds no need of its own, since the writer lists what needs the person", () => {
      const without = harbour("drama");
      delete without.drama.canon;
      assert.deepEqual(Review.needsOf(harbour("drama")), Review.needsOf(without));
    });
  });
});

describe("the things kept out of the pictures", () => {
  const entry = { scope: "shot", id: "s02", what: "lamp", instead: "Above the box there is only empty black darkness." };

  it("is null without the field and a list when drama sent one", () => {
    assert.equal(Review.keepOutOf(harbour("drama")), null);
    assert.deepEqual(Review.keepOutOf(Review.sectionsOf({ drama: drama([], { keep_out: [entry] }) })), [entry]);
  });

  it("says what is kept out of where, and what is there instead", () => {
    assert.deepEqual(Review.keepOutView(entry), {
      what: "lamp",
      where: "shot s02",
      instead: "Above the box there is only empty black darkness.",
    });
  });
});

describe("the quick look", () => {
  const plan = { plan_id: "p", spent_usd: 12, estimate_usd: 10 };
  const qc = (shotId, code, extra) =>
    Object.assign({ shot: shotId, code, severity: "issue", disposition: "open", source: "judge", decided_by: "none" }, extra);
  const taken = (step, n, extra) => attempt(step, n, "verified", Object.assign({ file: `${step}-t${n}.mp4`, shot: step }, extra));
  const sectionsWith = (shots, attempts, rows, assets) =>
    Review.sectionsOf({
      drama: drama(shots, { assets: assets || [] }),
      fal: { plan, attempts, needs: [], qc: rows },
    });

  describe("events", () => {
    const need = (text, extra) => Object.assign({ level: "warning", text }, extra);

    it("makes one event of a rule that fires on many shots, with the shots as chips", () => {
      const events = Review.eventsOf([
        need("Shot 's1' opens wide", { rule: "SHT-059", shot: "s1" }),
        need("Shot 's2' opens wide", { rule: "SHT-059", shot: "s2" }),
        need("Shot 's1' again", { rule: "SHT-059", shot: "s1" }),
      ]);
      assert.equal(events.length, 1);
      assert.equal(events[0].count, 3);
      assert.deepEqual(events[0].shots, ["s1", "s2"]);
      assert.equal(events[0].needs.length, 3);
    });

    it("groups rule-less texts that differ only in ids and the detail after the first clause", () => {
      const events = Review.eventsOf([
        need("s14-redraw1 t1 is flagged by the judge: scale off by 1.3", { shot: "s14" }),
        need("i03-redraw2 t1 is flagged by the judge: scene flash", { shot: "i03" }),
        need("Spent $5 against an estimate of $4."),
      ]);
      assert.deepEqual(events.map((one) => one.count), [2, 1]);
    });

    it("keeps levels apart and lists errors first", () => {
      const events = Review.eventsOf([need("same", {}), need("same", { level: "error" })]);
      assert.deepEqual(events.map((one) => [one.level, one.urgent]), [["error", true], ["warning", false]]);
    });
  });

  describe("findings by attempt", () => {
    const shots = [shot("s1", 0, 4), shot("s2", 4, 8)];
    const attempts = [taken("s1", 1), taken("s1", 2), taken("s1-redraw1", 1, { shot: "s1", redraws: { step: "s1", n: 2 } }), taken("s2", 1)];

    it("keeps the rows of the latest attempt open and folds the rows of earlier ones into a count", () => {
      const rows = [
        qc("s1", "framing", { attempt: { step: "s1", n: 1 }, note: "old" }),
        qc("s1", "action", { attempt: { step: "s1", n: 2 }, note: "still there", severity: "blocker" }),
        qc("s1-redraw1", "morphing", { attempt: { step: "s1-redraw1", n: 1 }, note: "new", severity: "blocker" }),
      ];
      const digest = Review.qcDigest(sectionsWith(shots, attempts, rows));
      const one = digest.shots.find((item) => item.shot === "s1");
      assert.deepEqual(one.active.map((item) => item.row.code), ["morphing"]);
      assert.deepEqual(one.earlier.map((item) => item.row.code).sort(), ["action", "framing"]);
      assert.deepEqual([digest.counts.active, digest.counts.earlier, digest.counts.blockers], [1, 2, 1]);
    });

    it("ranks by the attempt field alone: a note that starts like a tag names no attempt", () => {
      const rows = [
        qc("s1", "framing", { attempt: { step: "s1", n: 1 }, note: "old" }),
        qc("s1", "action", { attempt: { step: "s1", n: 2 }, note: "s1 t1: tagged like an old one", severity: "blocker" }),
        qc("s1", "light", { note: "s1 t1: written with no attempt", severity: "blocker" }),
      ];
      const digest = Review.qcDigest(sectionsWith(shots, attempts, rows));
      const one = digest.shots.find((item) => item.shot === "s1");
      assert.deepEqual(one.active.map((item) => item.row.code).sort(), ["action", "light"]);
      assert.deepEqual(one.earlier.map((item) => item.row.code), ["framing"]);
    });

    it("separates closed rows and fyi rows from the open list but counts them", () => {
      const rows = [
        qc("s2", "a", { disposition: "best_possible" }),
        qc("s2", "b", { severity: "fyi" }),
        qc("s2", "c", { severity: "blocker", disposition: "will_fix" }),
      ];
      const digest = Review.qcDigest(sectionsWith(shots, attempts, rows));
      assert.deepEqual(digest.counts, { active: 1, blockers: 1, blockersOpen: 0, fyi: 1, closed: 1, earlier: 0 });
    });

    it("treats a row with no attempt tag as current", () => {
      const digest = Review.qcDigest(sectionsWith(shots, attempts, [qc("s1", "x", { note: "no tag" })]));
      assert.equal(digest.counts.active, 1);
    });

    it("groups open rows by code and drops a trailing frame number from the code", () => {
      const items = ["cut_seen:22", "cut_seen:25", "framing"].map((code, at) => ({ shot: `s${at}`, row: qc(`s${at}`, code), view: {} }));
      const groups = Review.codeGroups(items);
      assert.deepEqual(groups.map((group) => [group.code, group.shots.length]), [["cut_seen", 2], ["framing", 1]]);
    });
  });

  describe("the summary", () => {
    it("counts blockers still open, shots without a take, and the spend against the estimate", () => {
      const shots = [shot("s1", 0, 4), shot("s2", 4, 8), shot("t1", 8, 9, { origin: "title" })];
      const rows = [qc("s1", "x", { severity: "blocker" }), qc("s2", "y", { severity: "blocker", disposition: "will_fix" })];
      const info = Review.summaryOf(sectionsWith(shots, [taken("s1", 1)], rows));
      assert.equal(info.blockers.blockersOpen, 1);
      assert.equal(info.blockers.blockers, 2);
      assert.deepEqual(info.coverage, { total: 2, missing: ["s2"] });
      assert.deepEqual([info.spent, info.estimate], [12, 10]);
      assert.equal(info.now.length, 1);
    });
  });

  describe("plates", () => {
    const asset = (id, used_by, extra) => Object.assign({ id, kind: "location view", source: "generate", used_by }, extra);
    const scened = [shot("s1", 0, 4, { scene_id: "sc1" }), shot("s2", 4, 8, { scene_id: "sc1" }), shot("s3", 8, 12, { scene_id: "sc2" })];
    const plate = (step, n, extra) => attempt(step, n, "verified", Object.assign({ kind: "image", asset: step, file: `${step}-t${n}.png` }, extra));

    it("attaches a plate used inside one scene to that scene and leaves the rest global", () => {
      const found = Review.resourcesOf(sectionsWith(scened, [], [], [asset("a", ["s1", "s2"]), asset("b", ["s2", "s3"]), asset("c", [], { kind: "character reference" })]));
      assert.deepEqual(Array.from(found.scenes.keys()), ["sc1"]);
      assert.deepEqual(found.scenes.get("sc1").map((one) => one.id), ["a"]);
      assert.deepEqual(found.global.map((group) => [group.key, group.plates.map((one) => one.id)]), [["cast", ["c"]], ["places", ["b"]]]);
    });

    it("shows the chosen version and keeps the others as older versions", () => {
      const attempts = [plate("a", 1), plate("a", 2, { chosen: true }), plate("a", 3)];
      const found = Review.resourcesOf(sectionsWith(scened, attempts, [], [asset("a", ["s1"])]));
      const one = found.scenes.get("sc1")[0];
      assert.equal(one.file, "a-t2.png");
      assert.deepEqual(one.older.map((old) => old.n), [3, 1]);
    });

    it("uses the file the package names and keeps every attempt as older", () => {
      const found = Review.resourcesOf(sectionsWith(scened, [plate("a", 1)], [], [asset("a", ["s1"], { file: "ref.png" })]));
      const one = found.scenes.get("sc1")[0];
      assert.equal(one.file, "ref.png");
      assert.equal(one.older.length, 1);
    });

    it("splits an act into scenes in play order, and a shot without a scene forms its own group", () => {
      const groups = Review.scenesIn([...scened, shot("s4", 12, 14)]);
      assert.deepEqual(groups.map((group) => [group.scene, group.shots.length, group.start_s, group.end_s]), [["sc1", 2, 0, 8], ["sc2", 1, 8, 12], [null, 1, 12, 14]]);
    });
  });

  describe("a shot's headline", () => {
    it("names the top open finding, else the package's own worst finding, else nothing", () => {
      const digest = { active: [{ row: { severity: "blocker", code: "action" }, view: { note: "s1 t2: it fails", state: "open" } }] };
      assert.deepEqual(Review.shotHeadline(shot("s1", 0, 1), digest), { level: "error", text: "action: it fails" });
      const flagged = shot("s1", 0, 1, { findings: [{ level: "note", rule: "R", text: "n" }, { level: "warning", rule: "W", text: "w" }] });
      assert.deepEqual(Review.shotHeadline(flagged, undefined), { level: "warning", text: "W: w" });
      assert.equal(Review.shotHeadline(shot("s1", 0, 1), undefined), null);
    });
  });
});

describe("the states a shot shows", () => {
  it("says what a shot starts and what a later shot is sent", () => {
    const starts = shot("a", 0, 6, { states: [{ subject: "fisherman", state: "soaked", role: "starts" }] });
    const holds = shot("b", 6, 12, {
      states: [{ subject: "fisherman", state: "soaked", role: "holds", plate: "fisherman-soaked" }],
    });
    assert.deepEqual(Review.stateLines(starts), ["fisherman starts soaked"]);
    assert.deepEqual(Review.stateLines(holds), ["fisherman soaked, sent fisherman-soaked"]);
  });

  it("says nothing for a shot with no state", () => {
    assert.deepEqual(Review.stateLines(shot("a", 0, 6)), []);
  });
});

describe("the states a series episode carries", () => {
  it("adds a row for each state carried or reverted after the brief", () => {
    const film = {
      brief: { idea: "a storm" },
      carried: [
        { subject: "noor", state: "oilskin", status: "carried", episode: 2 },
        { subject: "bo", state: "cap", status: "reverted", episode: 1 },
      ],
    };
    assert.deepEqual(Review.briefRows(film), [
      ["Idea", "a storm"],
      ["State carried", "noor: oilskin, started in episode 2"],
      ["State reverted", "bo: cap, started in episode 1"],
    ]);
  });
});

describe("the live tab", () => {
  function fakeDoc(paused) {
    return { hidden: false, querySelectorAll: () => paused.map((value) => ({ paused: value })) };
  }

  function fakeWin(data) {
    return { REVIEW_DATA: data };
  }

  it("names when the page was last refreshed and that no gate is open", () => {
    const sections = harbour("drama");
    sections.drama.written_at = "2026-10-18T16:20:00Z";
    delete sections.drama.gate;
    const info = Review.summaryOf(sections);
    assert.equal(info.gate, null);
    assert.equal(info.updated, "16:20");
    assert.equal(Review.newestWrite({ drama: null, fal: null, animation: null, resolve: null }), null);
  });

  it("redraws once when the data changed and not again for the same data", async () => {
    const win = fakeWin({ drama: example("drama") });
    let redraws = 0;
    const next = { value: example("drama") };
    const poll = Review.watchData(fakeDoc([]), win, () => redraws++, async () => {
      win.REVIEW_DATA = { drama: next.value };
    });

    assert.equal(await poll(), false);
    next.value = Object.assign({}, example("drama"), { written_at: "2026-10-19T09:00:00Z" });
    assert.equal(await poll(), true);
    assert.equal(await poll(), false);
    assert.equal(redraws, 1);
  });

  it("leaves a hidden tab and a playing take alone, then catches up", async () => {
    const win = fakeWin({ drama: example("drama") });
    const doc = fakeDoc([false, true]);
    let redraws = 0;
    const poll = Review.watchData(doc, win, () => redraws++, async () => {
      win.REVIEW_DATA = { drama: Object.assign({}, example("drama"), { written_at: "2026-10-19T09:00:00Z" }) };
    });

    doc.hidden = true;
    assert.equal(await poll(), false);
    doc.hidden = false;
    assert.equal(await poll(), false, "a take is playing");
    assert.equal(redraws, 0);
    doc.querySelectorAll = () => [{ paused: true }];
    assert.equal(await poll(), true);
    assert.equal(redraws, 1);
  });

  it("does not stack a poll on one that is still loading", async () => {
    const win = fakeWin({ drama: example("drama") });
    let release = () => {};
    let loads = 0;
    const poll = Review.watchData(fakeDoc([]), win, () => {}, () => {
      loads++;
      return new Promise((resolve) => (release = resolve));
    });
    const first = poll();
    assert.equal(await poll(), false);
    release();
    await first;
    assert.equal(loads, 1);
  });

  it("reloads every data file with a fresh script tag and drops the tag after", async () => {
    const added = [];
    const doc = {
      head: { appendChild: (node) => added.push(node) },
      createElement: () => ({ remove() { this.removed = true; } }),
    };
    const done = Review.reloadData(doc);
    assert.equal(added.length, 4);
    const srcs = added.map((node) => node.src);
    assert.deepEqual(srcs.map((src) => src.split("?")[0]), ["data/drama.js", "data/fal.js", "data/animation.js", "data/resolve.js"]);
    added[0].onload();
    added[1].onerror();
    added[2].onload();
    added[3].onerror();
    await done;
    assert.ok(added.every((node) => node.removed));
    const again = Review.reloadData(doc);
    assert.notEqual(added[4].src, srcs[0], "the query changes, so the browser does not serve a cached copy");
    added.slice(4).forEach((node) => node.onload());
    await again;
  });

  it("names the folds that were open by their summary and order", () => {
    const fold = (text, open) => ({ open, querySelector: () => ({ textContent: text }) });
    const doc = { querySelectorAll: () => [fold("beats", true), fold("beats", false), fold("notes", true)] };
    assert.deepEqual(Review.foldKeys(doc).map((one) => one.key), ["beats#0", "beats#1", "notes#0"]);
  });
});

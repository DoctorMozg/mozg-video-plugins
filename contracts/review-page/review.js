/* The review page of a film. Pure functions turn the section data (window.REVIEW_DATA, one key per
   section) into lanes, cards and a schedule; a small DOM layer draws them. Data text is always set
   as text, never as markup, since it comes from scripts and generators. */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
    return;
  }
  root.Review = api;
  const doc = root.document;
  if (!doc) return;
  if (doc.readyState === "loading") {
    doc.addEventListener("DOMContentLoaded", () => api.mount(doc, root));
  } else {
    api.mount(doc, root);
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const SECTIONS = ["drama", "fal", "animation", "resolve"];
  const POLL_MS = 4000;
  const LEVELS = ["error", "warning", "note"];
  const DONE = new Set(["completed", "fetched", "verified"]);
  const LOST = new Set(["refused", "failed", "cancelled", "orphaned", "released"]);
  const TICK_STEPS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
  const MIN_TICK_PX = 64;
  // The width of the lane names; review.css sets the same in --lane-label.
  const LANE_LABEL_PX = 56;
  const AUDIO_KINDS = ["speech", "music", "sound"];
  // A video opens a tenth in, so a browser that draws no frame before playback still shows one.
  const FIRST_FRAME_S = 0.1;

  // ---- pure functions ----------------------------------------------------------------------

  function sectionsOf(raw) {
    const data = raw && typeof raw === "object" ? raw : {};
    const found = {};
    for (const name of SECTIONS) {
      const section = data[name];
      found[name] = section && typeof section === "object" ? section : null;
    }
    return found;
  }

  function counted(count, word) {
    return `${count} ${word}${count === 1 ? "" : "s"}`;
  }

  // A list a writer sent, or null when the section or the field is missing; an empty list still counts.
  function listIn(section, field) {
    return section && Array.isArray(section[field]) ? section[field] : null;
  }

  // A word this page does not know sorts after the ones it does, so a newer writer's word never jumps the queue.
  function rankIn(order, word) {
    const place = order.indexOf(word);
    return place < 0 ? order.length : place;
  }

  function asWritten(word) {
    return String(word).replace(/_/g, " ");
  }

  function seconds(value) {
    const tenths = Math.round(Math.max(0, value) * 10);
    const minutes = Math.floor(tenths / 600);
    const rest = ((tenths - minutes * 600) / 10).toFixed(1).padStart(4, "0");
    return `${minutes}:${rest}`;
  }

  function money(usd) {
    return `$${usd.toFixed(2)}`;
  }

  function filmLength(sections) {
    const ends = [0];
    const drama = sections.drama;
    if (drama) {
      ends.push(drama.film.runtime_s);
      for (const shot of drama.shots) ends.push(shot.end_s);
      for (const cue of drama.audio || []) ends.push(cue.end_s);
      if (drama.song) ends.push(drama.song.length_s);
    }
    if (sections.resolve) ends.push(sections.resolve.timeline.duration_s);
    return Math.max(...ends);
  }

  function groupState(sorted, chosen) {
    if (chosen) return "chosen";
    const last = sorted[sorted.length - 1];
    if (DONE.has(last.state)) return "done";
    if (LOST.has(last.state)) return "lost";
    return "open";
  }

  function firstOf(list, key) {
    const found = list.find((item) => item[key] !== undefined);
    return found ? found[key] : null;
  }

  // Attempts of each step in submission order; groups keep the order the steps first appear in.
  function groupTakes(attempts) {
    const groups = new Map();
    for (const attempt of attempts || []) {
      if (!groups.has(attempt.step)) groups.set(attempt.step, []);
      groups.get(attempt.step).push(attempt);
    }
    return Array.from(groups, ([step, list]) => {
      const sorted = list.slice().sort((a, b) => a.n - b.n);
      const chosen = sorted.find((attempt) => attempt.chosen) || null;
      return {
        step,
        kind: sorted[0].kind,
        shot: firstOf(sorted, "shot"),
        asset: firstOf(sorted, "asset"),
        attempts: sorted,
        chosen,
        usd: sorted.reduce((sum, attempt) => sum + (attempt.usd || 0), 0),
        state: groupState(sorted, chosen),
      };
    });
  }

  // A redraw replaces the request it draws again once it has a take, so a shot shows the newest one.
  // fal's takes and animkit's in one list: both are attempts of a step named for its shot.
  function takeSource(sections) {
    const attempts = ["fal", "animation"].flatMap((name) => listIn(sections[name], "attempts") || []);
    return { attempts };
  }

  function takeIndex(fal) {
    const groups = groupTakes(fal ? fal.attempts : []);
    const index = new Map(groups.map((group) => [group.step, group]));
    for (const group of groups) {
      const replaced = firstOf(group.attempts, "redraws");
      if (replaced && usableTake(group)) index.set(replaced.step, group);
    }
    return index;
  }

  // The take a cut would use: the chosen one, else the last that came back with a file.
  function usableTake(group) {
    if (!group) return null;
    if (group.chosen && group.chosen.file) return group.chosen;
    const fetched = group.attempts.filter((attempt) => DONE.has(attempt.state) && attempt.file);
    return fetched.length ? fetched[fetched.length - 1] : null;
  }

  function sourceStep(shot) {
    return shot.window ? shot.window.from : shot.id;
  }

  function worstLevel(findings) {
    const levels = (findings || []).map((finding) => LEVELS.indexOf(finding.level));
    return levels.length ? LEVELS[Math.min(...levels)] : null;
  }

  function byLevel(a, b) {
    return LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level);
  }

  function changeNeed(changes) {
    const parts = [
      [changes.new.length, "new"],
      [changes.changed.length, "changed"],
      [changes.removed.length, "removed"],
    ].filter(([count]) => count > 0);
    if (!parts.length) return null;
    const total = parts.reduce((sum, [count]) => sum + count, 0);
    const told = parts.map(([count, word]) => `${count} ${word}`).join(", ");
    return {
      level: "note",
      section: "drama",
      text: `${counted(total, "shot")} ${total === 1 ? "differs" : "differ"} from the version approved at ${changes.against}: ${told}.`,
    };
  }

  const JUDGE_HEAD = {
    pass: "Judge passed it",
    fix: "Judge asks for a fix",
    redraw: "Judge asks for a redraw",
    flag: "Judge flagged it",
    relip: "User asked for a relip",
  };

  // Where in a take a fault lies: a moment, or a span when it lasts; hundredths, since a frame is 0.04 s.
  function whenWords(from, to) {
    if (typeof from !== "number") return null;
    const at = from.toFixed(2);
    if (typeof to !== "number" || to <= from) return `at ${at} s`;
    return `${at}\u2013${to.toFixed(2)} s`;
  }

  // The judge's word under an attempt, as rows the page draws: the faults that decide, the minor
  // remarks apart, and what it did not look at. A scan finding names itself, so its evidence is dropped.
  function judgeRows(judge) {
    const rows = (list) =>
      (list || []).map((one) => {
        const row = { severity: one.severity, question: one.question };
        if (one.evidence !== one.question) row.evidence = one.evidence;
        const when = whenWords(one.from_s, one.to_s);
        return when ? { ...row, when } : row;
      });
    return {
      decision: judge.decision,
      head: `${JUDGE_HEAD[judge.decision]}: ${judge.why}`,
      failed: rows(judge.failed),
      minor: rows(judge.minor),
      notes: judge.not_judged ? [judge.not_judged] : [],
    };
  }

  const LOST_WORDS = {
    refused: "was refused",
    failed: "failed",
    cancelled: "was cancelled",
    orphaned: "was left orphaned",
    released: "was released",
  };

  function takeNeeds(fal) {
    const needs = [];
    for (const group of groupTakes(fal.attempts)) {
      if (group.state !== "lost") continue;
      const last = group.attempts[group.attempts.length - 1];
      const reason = last.reason ? `: ${last.reason.replace(/[.\s]+$/, "")}` : "";
      needs.push({
        level: "error",
        section: "fal",
        shot: group.shot || undefined,
        text: `${group.step} t${last.n} ${LOST_WORDS[last.state]}${reason}. No take of the step is usable.`,
      });
    }
    const plan = fal.plan;
    if (plan.estimate_usd !== undefined && plan.spent_usd > plan.estimate_usd) {
      needs.push({
        level: "warning",
        section: "fal",
        text: `Spent ${money(plan.spent_usd)} against an estimate of ${money(plan.estimate_usd)}.`,
      });
    }
    return needs;
  }

  // What the writers listed, then what the page can tell from the data itself; errors first.
  function needsOf(sections) {
    const needs = [];
    for (const name of SECTIONS) {
      const section = sections[name];
      if (!section || !Array.isArray(section.needs)) continue;
      for (const need of section.needs) needs.push(Object.assign({ section: name }, need));
    }
    if (sections.fal) needs.push(...takeNeeds(sections.fal));
    const changes = sections.drama && sections.drama.changes;
    const changed = changes ? changeNeed(changes) : null;
    if (changed) needs.push(changed);
    return needs.sort(byLevel);
  }

  const QC_SEVERITIES = ["blocker", "issue", "fyi"];
  const QC_CLOSED = new Set(["best_possible", "creative_intent"]);
  const QC_STATE_WORDS = {
    open: "open",
    will_fix: "will fix",
    best_possible: "closed: best possible",
    creative_intent: "closed: creative intent",
  };
  const QC_DECIDED_WORDS = { user: "decided by user", agent: "decided by agent", none: "not decided" };
  const SHOT_ORDER = new Intl.Collator("en", { numeric: true });

  function qcClosed(row) {
    return QC_CLOSED.has(row.disposition);
  }

  // Compares shot ids as the film plays them; ids the film does not list come last, digits read as numbers.
  function filmOrder(sections) {
    const film = (sections.drama && sections.drama.shots) || [];
    const place = new Map(film.map((shot, index) => [shot.id, index]));
    const placeOf = (id) => (place.has(id) ? place.get(id) : place.size);
    return (a, b) => placeOf(a) - placeOf(b) || SHOT_ORDER.compare(a, b);
  }

  // The rows of every section, in the order the sections are listed; a section without the field adds none.
  function qcRowsOf(sections) {
    return SECTIONS.flatMap((name) => listIn(sections[name], "qc") || []);
  }

  // An empty list still counts: checks that ran and found nothing differ from checks that never ran.
  function qcWritten(sections) {
    return SECTIONS.some((name) => listIn(sections[name], "qc") !== null);
  }

  // A blocker counts only while it is open: a closed one was decided, and stays in the table as closed.
  function qcSummary(rows) {
    const closed = rows.filter(qcClosed).length;
    const blockers = rows.filter((row) => row.severity === "blocker" && !qcClosed(row)).length;
    return { total: rows.length, open: rows.length - closed, closed, blockers };
  }

  function qcLine(summary) {
    if (!summary.total) return "No QC rows.";
    const blockers = summary.blockers ? ` (${counted(summary.blockers, "blocker")})` : "";
    return `${summary.open} open${blockers}, ${summary.closed} closed`;
  }

  // What still needs a decision comes first in its shot: open before closed, then the worst, then by code.
  function byQcPriority(a, b) {
    return (
      Number(qcClosed(a)) - Number(qcClosed(b)) ||
      rankIn(QC_SEVERITIES, a.severity) - rankIn(QC_SEVERITIES, b.severity) ||
      SHOT_ORDER.compare(a.code, b.code)
    );
  }

  // Shots in the order of the film, each with its rows and their counts.
  function qcByShot(sections) {
    const order = filmOrder(sections);
    const groups = new Map();
    for (const row of qcRowsOf(sections)) {
      if (!groups.has(row.shot)) groups.set(row.shot, []);
      groups.get(row.shot).push(row);
    }
    return Array.from(groups, ([shot, rows]) => ({ shot, rows: rows.sort(byQcPriority), ...qcSummary(rows) })).sort(
      (a, b) => order(a.shot, b.shot),
    );
  }

  // One row in words; a disposition or a decider this page does not know is shown as written.
  function qcRowView(row) {
    return {
      severity: row.severity,
      code: row.code,
      state: QC_STATE_WORDS[row.disposition] || asWritten(row.disposition),
      closed: qcClosed(row),
      standsOut: row.severity === "blocker" && !qcClosed(row),
      source: `from ${row.source}`,
      decided: QC_DECIDED_WORDS[row.decided_by] || `decided by ${row.decided_by}`,
      note: row.note || null,
    };
  }

  // ---- the quick look: grouped events, folded findings, plates by place ----------------------

  const EVENT_SHAPE_CHARS = 40;
  const SEVERITY_LEVEL = { blocker: "error", issue: "warning", fyi: "note" };
  const BLOCKER_NOW = 3;
  const SHOWN_CHIPS = 5;
  const SHOWN_RULES = 12;

  // Ids and numbers differ from shot to shot; what is left of the opening clause is the shape of the sentence.
  function needShape(text) {
    const shape = String(text)
      .replace(/\b[a-z]{1,3}\d+(?:-[a-z0-9]+)*\b/gi, "#")
      .replace(/\d+(?:\.\d+)?/g, "#");
    const clause = shape.indexOf(":");
    return shape.slice(0, clause > 0 && clause <= EVENT_SHAPE_CHARS * 2 ? clause : EVENT_SHAPE_CHARS);
  }

  // The same rule over many shots reads as one event: grouped by rule, else by the shape of the text.
  function eventsOf(needs) {
    const groups = new Map();
    for (const need of needs) {
      const key = `${need.level}|${need.rule || needShape(need.text)}`;
      if (!groups.has(key)) {
        groups.set(key, { level: need.level, rule: need.rule || null, section: need.section, text: need.text, needs: [], shots: [] });
      }
      const group = groups.get(key);
      group.needs.push(need);
      if (need.shot && !group.shots.includes(need.shot)) group.shots.push(need.shot);
    }
    return Array.from(groups.values())
      .map((group) => ({ ...group, count: group.needs.length, urgent: group.level === "error" }))
      .sort(byLevel);
  }

  // A QC row names the attempt it was made on in its attempt field; null when it names none.
  function attemptTag(row) {
    const found = row.attempt;
    return found ? { step: found.step, n: found.n } : null;
  }

  // Attempts rank by submission order, so the latest one of a shot is the highest rank among its tags.
  function attemptRanks(fal) {
    const ranks = new Map();
    ((fal && fal.attempts) || []).forEach((attempt, place) => ranks.set(`${attempt.step}#${attempt.n}`, place));
    return ranks;
  }

  // A redraw is a step of its own; QC rows filed under it belong to the shot it serves.
  function stepShots(fal) {
    const found = new Map();
    for (const group of groupTakes(fal ? fal.attempts : [])) if (group.shot) found.set(group.step, group.shot);
    return found;
  }

  // QC rows per shot, sorted into what is current and what is folded: the rows of earlier attempts, closed
  // rows and fyi rows leave the open list but stay counted and reachable.
  function qcDigest(sections) {
    const ranks = attemptRanks(sections.fal);
    const owners = stepShots(sections.fal);
    const order = filmOrder(sections);
    const byOwner = new Map();
    for (const group of qcByShot(sections)) {
      const owner = owners.get(group.shot) || group.shot;
      if (!byOwner.has(owner)) byOwner.set(owner, []);
      byOwner.get(owner).push(...group.rows);
    }
    const rankOf = (row) => {
      const tag = attemptTag(row);
      const place = tag ? ranks.get(`${tag.step}#${tag.n}`) : undefined;
      return place === undefined ? null : place;
    };
    const shots = Array.from(byOwner, ([shot, rows]) => {
      const ranked = rows.slice().sort(byQcPriority).map((row) => [row, rankOf(row)]);
      const latest = Math.max(-1, ...ranked.map(([, place]) => (place === null ? -1 : place)));
      const buckets = { active: [], fyi: [], closed: [], earlier: [] };
      for (const [row, place] of ranked) {
        const item = { shot, row, view: qcRowView(row) };
        if (place !== null && place < latest) buckets.earlier.push(item);
        else if (qcClosed(row)) buckets.closed.push(item);
        else if (row.severity === "fyi") buckets.fyi.push(item);
        else buckets.active.push(item);
      }
      return { shot, ...buckets };
    }).sort((a, b) => order(a.shot, b.shot));
    const all = (key) => shots.flatMap((one) => one[key]);
    const active = all("active");
    const blockers = active.filter((item) => item.row.severity === "blocker");
    return {
      shots,
      counts: {
        active: active.length,
        blockers: blockers.length,
        blockersOpen: blockers.filter((item) => item.row.disposition === "open").length,
        fyi: all("fyi").length,
        closed: all("closed").length,
        earlier: all("earlier").length,
      },
    };
  }

  // Items of one bucket by QC code; the worst severity first, then the code seen on most shots.
  function codeGroups(items) {
    const groups = new Map();
    for (const item of items) {
      const code = item.row.code.replace(/:\d+$/, "");
      if (!groups.has(code)) groups.set(code, { code, severity: item.row.severity, items: [], shots: [] });
      const group = groups.get(code);
      group.items.push(item);
      if (!group.shots.includes(item.shot)) group.shots.push(item.shot);
      if (rankIn(QC_SEVERITIES, item.row.severity) < rankIn(QC_SEVERITIES, group.severity)) group.severity = item.row.severity;
    }
    return Array.from(groups.values()).sort(
      (a, b) =>
        rankIn(QC_SEVERITIES, a.severity) - rankIn(QC_SEVERITIES, b.severity) ||
        b.shots.length - a.shots.length ||
        SHOT_ORDER.compare(a.code, b.code),
    );
  }

  // Generated shots that no take serves yet.
  function takeCoverage(sections) {
    const drama = sections.drama;
    if (!drama) return null;
    const takes = takeIndex(takeSource(sections));
    const wanted = drama.shots.filter((shot) => shot.origin === "generated");
    return {
      total: wanted.length,
      missing: wanted.filter((shot) => !usableTake(takes.get(sourceStep(shot)))).map((shot) => shot.id),
    };
  }

  function stageLine(name, section) {
    if (!section) return "not written yet";
    if (name === "drama") return `${counted(section.shots.length, "shot")} \u00b7 ${counted(section.beats.length, "beat")} \u00b7 ${counted(section.assets.length, "plate")}`;
    if (name === "fal" || name === "animation") {
      const groups = groupTakes(section.attempts);
      const lost = groups.filter((group) => group.state === "lost").length;
      return `${counted(groups.length, "step")} \u00b7 ${counted(section.attempts.length, "attempt")} \u00b7 ${lost} lost`;
    }
    const clips = section.timeline.tracks.flatMap((track) => track.clips);
    const gaps = clips.filter((clip) => clip.state === "gap").length;
    return `${counted(clips.length, "clip")} \u00b7 ${counted(gaps, "gap")} \u00b7 ${section.render ? "rendered" : "not rendered"}`;
  }

  // The newest time any section was written, as the HH:MM the page was last refreshed at.
  function newestWrite(sections) {
    const times = SECTIONS.map((name) => (sections[name] ? sections[name].written_at : null)).filter(Boolean);
    if (!times.length) return null;
    const newest = times.reduce((a, b) => (Date.parse(b) > Date.parse(a) ? b : a));
    return newest.replace("T", " ").slice(11, 16);
  }

  // What fits one screen: the gate, the state of each stage, the counts that matter and the few items for the owner now.
  function summaryOf(sections) {
    const events = eventsOf(needsOf(sections));
    const digest = qcDigest(sections);
    const plan = sections.fal ? sections.fal.plan : null;
    const urgent = events.filter((event) => event.urgent);
    const blockerGroups = codeGroups(digest.shots.flatMap((one) => one.active)).filter(
      (group) => group.severity === "blocker" && group.items.some((item) => item.row.disposition === "open"),
    );
    return {
      gate: currentGate(sections),
      updated: newestWrite(sections),
      stages: SECTIONS.map((name) => ({
        name,
        writtenAt: sections[name] ? sections[name].written_at : null,
        line: stageLine(name, sections[name]),
      })),
      errors: urgent.reduce((sum, event) => sum + event.count, 0),
      blockers: digest.counts,
      coverage: takeCoverage(sections),
      spent: plan ? plan.spent_usd : null,
      estimate: plan && plan.estimate_usd !== undefined ? plan.estimate_usd : null,
      now: [
        ...urgent.map((event) => ({ kind: "event", event })),
        ...blockerGroups.slice(0, BLOCKER_NOW).map((group) => ({ kind: "qc", group })),
      ],
    };
  }

  const RESOURCE_KINDS = [
    ["cast", "Cast", /character|face|source photo|performer/i],
    ["places", "Places", /location|place/i],
    ["props", "Props", /prop/i],
  ];

  function resourceKind(kind) {
    const found = RESOURCE_KINDS.find(([, , pattern]) => pattern.test(kind));
    return found ? [found[0], found[1]] : ["other", "Other"];
  }

  // The version a plate is used as, and the older ones: the file the package names, else the chosen or newest fetched attempt.
  function plateOf(asset, attempts) {
    const fetched = attempts.filter((attempt) => attempt.file).sort((a, b) => b.n - a.n);
    const picked = fetched.find((attempt) => attempt.chosen) || fetched.find((attempt) => DONE.has(attempt.state)) || fetched[0] || null;
    const file = asset.file || (picked ? picked.file : null);
    const older = fetched
      .filter((attempt) => attempt.file !== file)
      .map((attempt) => ({ n: attempt.n, file: attempt.file, state: attempt.state, chosen: attempt.chosen }));
    return { id: asset.id, kind: asset.kind, source: asset.source, brief: asset.brief || null, used_by: asset.used_by, file, older };
  }

  // Plates used inside one scene go with that scene; the rest are global, grouped as cast, places and props.
  function resourcesOf(sections) {
    const drama = sections.drama;
    const found = { global: [], scenes: new Map() };
    if (!drama) return found;
    const sceneOf = new Map(drama.shots.filter((shot) => shot.scene_id).map((shot) => [shot.id, shot.scene_id]));
    const versions = new Map();
    for (const attempt of (sections.fal && sections.fal.attempts) || []) {
      if (attempt.kind !== "image" || !attempt.asset) continue;
      if (!versions.has(attempt.asset)) versions.set(attempt.asset, []);
      versions.get(attempt.asset).push(attempt);
    }
    const groups = new Map(RESOURCE_KINDS.map(([key, label]) => [key, { key, label, plates: [] }]).concat([["other", { key: "other", label: "Other", plates: [] }]]));
    for (const asset of drama.assets) {
      const plate = plateOf(asset, versions.get(asset.id) || []);
      const scenes = new Set(asset.used_by.map((id) => sceneOf.get(id)).filter(Boolean));
      if (scenes.size === 1) {
        const scene = scenes.values().next().value;
        if (!found.scenes.has(scene)) found.scenes.set(scene, []);
        found.scenes.get(scene).push(plate);
      } else {
        groups.get(resourceKind(asset.kind)[0]).plates.push(plate);
      }
    }
    found.global = Array.from(groups.values()).filter((group) => group.plates.length);
    return found;
  }

  // The shots of an act in play order, split by scene; shots that name no scene form one group.
  function scenesIn(shots) {
    const groups = new Map();
    for (const shot of shots) {
      const key = shot.scene_id || "";
      if (!groups.has(key)) groups.set(key, { scene: shot.scene_id || null, shots: [] });
      groups.get(key).shots.push(shot);
    }
    return Array.from(groups.values()).map((group) => ({
      ...group,
      start_s: Math.min(...group.shots.map((shot) => shot.start_s)),
      end_s: Math.max(...group.shots.map((shot) => shot.end_s)),
    }));
  }

  // The note without the attempt it opens with; the state when the row has no note.
  function noteOf(view) {
    return view.note ? view.note.replace(/^\S+ t\d+:\s*/, "") : view.state;
  }

  // One line for a shot row: the worst finding that still counts, else what the package flagged on the shot.
  function shotHeadline(shot, digest) {
    const top = digest && digest.active[0];
    if (top) return { level: SEVERITY_LEVEL[top.row.severity] || "note", text: `${top.row.code}: ${noteOf(top.view)}` };
    const flagged = (shot.findings || []).slice().sort(byLevel)[0];
    return flagged ? { level: flagged.level, text: `${flagged.rule}: ${flagged.text}` } : null;
  }

  const PAIR_HEAD = { pass: "Pair passed", redraw: "Pair asks for a redraw", flag: "Pair flagged" };
  const PAIR_SEVERITIES = ["critical", "major", "minor"];
  const PAIR_POINT = { earlier: "out point", later: "in point" };
  const PROPOSAL_WORDS = {
    start_state: "Start the next shot from what the take shows",
    carried_sentence: "Carry a sentence into the next shot",
    retake: "Retake to the plan",
  };
  const ANSWERED = new Set(["accepted", "rejected"]);

  // The joins the cut-pair judge saw, as fal wrote them; null until fal sends the field.
  function pairsOf(sections) {
    return listIn(sections.fal, "pairs");
  }

  // The player opens on the frame the judge saw: the out point of the earlier take, the in point of the later.
  function pairSide(side, role, faulted) {
    const when = whenWords(side.at_s);
    const start = typeof side.at_s === "number" ? Math.max(side.at_s, FIRST_FRAME_S) : FIRST_FRAME_S;
    return {
      role,
      step: side.step,
      shot: side.shot || null,
      src: side.file ? `${side.file}#t=${start}` : null,
      frame: when ? `${PAIR_POINT[role]} ${when}` : PAIR_POINT[role],
      faulted: faulted === role,
    };
  }

  // One join in words: the failed questions worst first, then what the frames could not settle, then what
  // agreed. An answer this page does not know counts as unsettled, never as a pass.
  function pairRows(pair) {
    const failed = [];
    const unverified = [];
    const passed = [];
    for (const one of pair.questions) {
      const row = { severity: one.severity, question: one.question };
      if (one.evidence) row.evidence = one.evidence;
      if (one.answer === "fail") failed.push(row);
      else if (one.answer === "pass") passed.push(row);
      else unverified.push(row);
    }
    failed.sort((a, b) => rankIn(PAIR_SEVERITIES, a.severity) - rankIn(PAIR_SEVERITIES, b.severity));
    return {
      join: pair.join,
      kind: pair.kind || null,
      decision: pair.decision,
      head: `${PAIR_HEAD[pair.decision] || `Pair judge: ${asWritten(pair.decision)}`}: ${pair.why}`,
      sides: [pairSide(pair.earlier, "earlier", pair.faulted), pairSide(pair.later, "later", pair.faulted)],
      failed,
      unverified,
      passed,
    };
  }

  function pairSummary(pairs) {
    const [pass, redraw, flag] = ["pass", "redraw", "flag"].map(
      (decision) => pairs.filter((pair) => pair.decision === decision).length,
    );
    return { total: pairs.length, pass, redraw, flag, other: pairs.length - pass - redraw - flag };
  }

  function pairLine(summary) {
    if (!summary.total) return "No join judged.";
    const parts = [
      [summary.pass, "passed"],
      [summary.redraw, "to redraw"],
      [summary.flag, "flagged"],
      [summary.other, "other"],
    ].filter(([count]) => count > 0);
    return `${counted(summary.total, "join")}: ${parts.map(([count, word]) => `${count} ${word}`).join(", ")}`;
  }

  // The takes compared with their shots, in the order of the film; null until drama sends the field.
  function observedOf(sections) {
    const rows = listIn(sections.drama, "observed");
    if (!rows) return null;
    const order = filmOrder(sections);
    return rows.slice().sort((a, b) => order(a.shot, b.shot));
  }

  // A proposal stays open until the person accepts or rejects it, whatever other word a writer sends.
  function proposalOpen(row) {
    return !ANSWERED.has(row.proposal.status);
  }

  // One compared take in words; a kind or a status this page does not know is shown as written.
  function observedRowView(row) {
    const proposal = row.proposal;
    return {
      shot: row.shot,
      at: whenWords(row.at_s),
      differences: row.differences,
      change: `${PROPOSAL_WORDS[proposal.kind] || asWritten(proposal.kind)}: ${proposal.text}`,
      target: proposal.target || null,
      status: asWritten(proposal.status),
      open: proposalOpen(row),
    };
  }

  function observedSummary(rows) {
    const open = rows.filter(proposalOpen).length;
    return { total: rows.length, open, answered: rows.length - open };
  }

  function observedLine(summary) {
    if (!summary.total) return "No take compared.";
    return `${summary.open} open, ${summary.answered} answered`;
  }

  const CANON_KINDS = { scripted: "scripted check", judged: "judged" };

  // An entry stays open until the writer names what cleared it.
  function canonOpen(entry) {
    return !entry.cleared_by;
  }

  // The rules of canon a series episode breaks or broke, open ones first; null until drama sends the field.
  function canonOf(sections) {
    const entries = listIn(sections.drama, "canon");
    if (!entries) return null;
    return entries.filter(canonOpen).concat(entries.filter((entry) => !canonOpen(entry)));
  }

  // One entry in words; a kind this page does not know is shown as written.
  function canonEntryView(entry) {
    const open = canonOpen(entry);
    return {
      rule: entry.rule,
      kind: CANON_KINDS[entry.kind] || asWritten(entry.kind),
      level: entry.level,
      text: entry.text,
      path: entry.path || null,
      fix: entry.fix || null,
      open,
      state: open ? "open" : `cleared by ${entry.cleared_by}`,
    };
  }

  function canonSummary(entries) {
    const open = entries.filter(canonOpen).length;
    return { total: entries.length, open, cleared: entries.length - open };
  }

  function canonLine(summary) {
    if (!summary.total) return "No rule of canon broken.";
    return `${summary.open} open, ${summary.cleared} cleared`;
  }

  // The things kept out of the pictures, as drama listed them; null until drama sends the field.
  function keepOutOf(sections) {
    return listIn(sections.drama, "keep_out");
  }

  // One entry in words: what is kept out of which place, scene or shot, and what is there instead.
  function keepOutView(entry) {
    return {
      what: entry.what,
      where: `${entry.scope} ${entry.id}`,
      instead: entry.instead,
    };
  }

  function shotClip(shot, takes) {
    const group = takes.get(sourceStep(shot));
    return {
      kind: "shot",
      shot: shot.id,
      label: shot.id,
      start_s: shot.start_s,
      end_s: shot.end_s,
      change: shot.change || null,
      take: group ? group.state : null,
      level: worstLevel(shot.findings),
    };
  }

  function stripLanes(sections) {
    const drama = sections.drama;
    const takes = takeIndex(takeSource(sections));
    const lanes = [];
    if (!drama) return lanes;
    if (drama.song && drama.song.sections.length) {
      lanes.push({
        name: "Song",
        items: drama.song.sections.map((part) => ({
          kind: part.silent ? "silent" : "section",
          label: part.silent ? `${part.name} (silent)` : part.name,
          start_s: part.start_s,
          end_s: part.end_s,
        })),
      });
    }
    if (drama.beats.length) {
      lanes.push({
        name: "Beats",
        items: drama.beats.map((beat) => ({
          kind: "beat",
          label: beat.function ? `${beat.id} ${beat.function}` : beat.id,
          start_s: beat.start_s,
          end_s: beat.end_s,
        })),
      });
    }
    const inserts = drama.shots.filter((shot) => shot.track === "V2");
    if (inserts.length) lanes.push({ name: "V2", items: inserts.map((s) => shotClip(s, takes)) });
    const main = drama.shots.filter((shot) => shot.track === "V1");
    lanes.push({ name: "V1", items: main.map((s) => shotClip(s, takes)) });
    // One audio lane per kind present, numbered as an edit numbers them: speech, music, sound.
    const kinds = AUDIO_KINDS.filter((kind) => (drama.audio || []).some((cue) => cue.kind === kind));
    kinds.forEach((kind, place) => {
      lanes.push({
        name: `A${place + 1}`,
        items: drama.audio
          .filter((cue) => cue.kind === kind)
          .map((cue) => ({ kind, label: cue.label, start_s: cue.start_s, end_s: cue.end_s })),
      });
    });
    return lanes;
  }

  function montageLanes(resolve) {
    if (!resolve) return [];
    return resolve.timeline.tracks.map((track) => ({
      name: track.name,
      items: track.clips.map((clip) => ({
        kind: clip.state === "gap" ? "gap" : "clip",
        shot: clip.shot || null,
        label: clip.label,
        start_s: clip.start_s,
        end_s: clip.end_s,
      })),
    }));
  }

  function actOf(shot, beatActs) {
    if (shot.act !== undefined) return shot.act;
    const act = beatActs.get(shot.beat_id);
    return act === undefined ? null : act;
  }

  // Cards in play order, grouped by act; a film with no acts is one group.
  function cardsByAct(drama) {
    if (!drama) return [];
    const beatActs = new Map(drama.beats.map((beat) => [beat.id, beat.act]));
    const groups = new Map();
    for (const shot of drama.shots) {
      const act = actOf(shot, beatActs);
      const key = act === null ? "none" : String(act);
      if (!groups.has(key)) groups.set(key, { act, shots: [] });
      groups.get(key).shots.push(shot);
    }
    const ordered = Array.from(groups.values()).sort(
      (a, b) => (a.act === null ? Infinity : a.act) - (b.act === null ? Infinity : b.act),
    );
    return ordered.map((group) => ({
      act: group.act,
      label: group.act === null ? (ordered.length === 1 ? "Shots" : "No act") : `Act ${group.act}`,
      shots: group.shots,
    }));
  }

  function mediaOf(shot, takes) {
    const take = usableTake(takes.get(sourceStep(shot)));
    if (take) return { type: "video", src: take.file, in_s: shot.window ? shot.window.in_s : 0 };
    if (shot.sketch) return { type: "image", src: shot.sketch };
    return { type: "none" };
  }

  const BRIEF_ROWS = [
    ["idea", "Idea"],
    ["outcome", "Outcome"],
    ["tone", "Tone"],
    ["audience", "Audience"],
    ["platform", "Platform"],
    ["language", "Language"],
    ["style_line", "Style"],
  ];

  // The brief as label and text, in a fixed order, leaving out what the brief does not say.
  function briefRows(film) {
    const brief = (film && film.brief) || {};
    const rows = BRIEF_ROWS.filter(([key]) => brief[key]).map(([key, label]) => [label, brief[key]]);
    const states = ((film && film.carried) || []).map((each) => [
      each.status === "carried" ? "State carried" : "State reverted",
      `${each.subject}: ${each.state}, started in episode ${each.episode}`,
    ]);
    return [...rows, ...states];
  }

  function beatLine(beat) {
    const told = [beat.id, `${seconds(beat.start_s)}–${seconds(beat.end_s)}`];
    if (beat.act) told.push(`act ${beat.act}`);
    if (beat.function) told.push(beat.function);
    return told.join(" · ");
  }

  // Each tool writes the gate it stops at, so the newest section that names one is the gate asked.
  function currentGate(sections) {
    let found = null;
    for (const name of SECTIONS) {
      const section = sections[name];
      if (!section || !section.gate) continue;
      if (!found || Date.parse(section.written_at) > Date.parse(found.written_at)) found = section;
    }
    return found ? found.gate : null;
  }

  // The animatic: every shot with what it shows, takes once they exist and sketches before.
  function animaticSchedule(sections) {
    const drama = sections.drama;
    if (!drama) return [];
    const takes = takeIndex(takeSource(sections));
    return drama.shots
      .map((shot) => ({
        shot: shot.id,
        track: shot.track,
        start_s: shot.start_s,
        end_s: shot.end_s,
        media: mediaOf(shot, takes),
      }))
      .sort((a, b) => a.start_s - b.start_s || (a.track === "V2") - (b.track === "V2"));
  }

  // An insert with a picture covers the base shot under it, as V2 covers V1 in the cut.
  function frameAt(schedule, time) {
    let base = null;
    let insert = null;
    for (const entry of schedule) {
      if (time < entry.start_s || time >= entry.end_s) continue;
      if (entry.track === "V2") insert = insert || entry;
      else base = base || entry;
    }
    const entry = insert && (insert.media.type !== "none" || !base) ? insert : base;
    return entry ? { entry, offset: time - entry.start_s } : null;
  }

  function signed(value, digits) {
    const sign = value > 0 ? "+" : value < 0 ? "\u2212" : "";
    return `${sign}${Math.abs(value).toFixed(digits)}`;
  }

  // Positive is sound first, as the measure writes it.
  function offsetWords(ms) {
    const rounded = Math.round(ms);
    if (rounded === 0) return "in sync";
    return `sound ${Math.abs(rounded)} ms ${rounded > 0 ? "early" : "late"}`;
  }

  function faceRow(face) {
    const label = face.person || "extra face";
    const flags = (face.flags || []).map(asWritten);
    if (!face.readable) return { label, text: "cannot tell", unread: true, flags };
    const parts = [];
    if (face.similarity) {
      parts.push(`similarity ${face.similarity.median.toFixed(2)} (min ${face.similarity.min.toFixed(2)})`);
    }
    if (face.skin) {
      const drift = typeof face.skin.drift === "number" ? `, drift ${face.skin.drift.toFixed(1)}` : "";
      const sheet = typeof face.skin.sheet_drift === "number" ? `, ${face.skin.sheet_drift.toFixed(1)} from the sheet` : "";
      parts.push(`skin a* ${face.skin.a.toFixed(1)} b* ${face.skin.b.toFixed(1)}${drift}${sheet}`);
    }
    return { label, text: parts.join(" \u00b7 ") || "found", flags };
  }

  // A reading that could not tell is said so, never shown as a value.
  function readingRow(label, reading, words) {
    return reading.readable ? { label, text: words(reading) } : { label, text: "cannot tell", unread: true };
  }

  // One row per speaking person; the seconds heard stay on an unread row, since they say why it could not tell.
  function speakerRow(one) {
    const heard = typeof one.speech_s === "number" ? `${one.speech_s.toFixed(1)} s of speech` : null;
    if (!one.readable) return { label: one.person, text: heard ? `voice: cannot tell (${heard})` : "voice: cannot tell", unread: true };
    return { label: one.person, text: `voice similarity ${one.similarity.toFixed(2)} over ${heard}` };
  }

  // The measures of an attempt as lines; the page shows them and decides nothing from them.
  function metricRows(metrics) {
    const rows = (metrics.faces || []).map(faceRow);
    if (Array.isArray(metrics.faces) && !metrics.faces.length) rows.push({ label: "faces", text: "none found" });
    if (metrics.audio_follow) {
      rows.push(readingRow("audio follow", metrics.audio_follow, (one) => `peak ${one.peak.toFixed(2)}, lag ${signed(one.lag_s, 2)} s`));
    }
    if (metrics.lip_offset && metrics.lip_offset.follows === false) {
      const lip = metrics.lip_offset;
      const who = lip.person ? `, ${lip.person}` : "";
      rows.push({ label: "lip offset", text: `the mouth does not follow the speech within 300 ms (peak ${lip.peak.toFixed(2)})${who}`, unread: true });
    } else if (metrics.lip_offset) {
      rows.push(readingRow("lip offset", metrics.lip_offset, (one) => `${offsetWords(one.ms)} (peak ${one.peak.toFixed(2)}), ${one.person}`));
    }
    rows.push(...(metrics.speaker || []).map(speakerRow));
    if (metrics.prefilter) {
      const { exposure, blur, warm_share: warm, hash, duplicate_of: repeats } = metrics.prefilter;
      const warmth = typeof warm === "number" ? ` \u00b7 warm ${warm.toFixed(2)}` : "";
      const row = { label: "prefilter", text: `exposure ${exposure.toFixed(2)} \u00b7 blur ${blur.toFixed(1)}${warmth} \u00b7 hash ${hash}` };
      rows.push(repeats ? { ...row, repeats } : row);
    }
    return { rows, method: (metrics.method || []).map((one) => `${one.name} ${one.version}`).join(", ") };
  }

  function takesNamed(numbers) {
    const names = numbers.map((n) => `t${n}`);
    return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
  }

  // A pick holds only when both orders named the same take, and it is offered until the user applies it.
  function pickLine(pick) {
    if (pick.over.length === 0) {
      return { text: "Kept as the only take", why: pick.why || null, state: "applied" };
    }
    const over = takesNamed(pick.over);
    let text = `Picked over ${over} in both orders`;
    let state = "applied";
    if (!pick.both_orders) {
      text = `Named over ${over} in one order only, so the pick does not hold`;
      state = "void";
    } else if (!pick.applied) {
      text = `${text}; offered, not applied`;
      state = "offered";
    }
    return { text, why: pick.why || null, state };
  }

  function driftOf(sections) {
    return listIn(sections.fal, "drift");
  }

  // One person's curve: takes evenly spaced in film order, similarity on a fixed axis from 1 down to
  // 0, or lower when a take scored below 0, so two people's curves read on the same scale.
  function driftCurve(series, attempts, width, height) {
    const floor = Math.min(0, ...series.points.map((point) => point.similarity));
    const gap = series.points.length > 1 ? width / (series.points.length - 1) : 0;
    const round = (value) => Math.round(value * 10) / 10;
    const points = series.points.map((point, index) => {
      const attempt = (attempts || []).find((one) => one.step === point.step && one.n === point.n);
      return {
        x: round(series.points.length > 1 ? index * gap : width / 2),
        y: round(height * ((1 - point.similarity) / (1 - floor))),
        shot: attempt && attempt.shot ? attempt.shot : null,
        take: `${point.step} t${point.n}`,
        similarity: point.similarity,
        outlier: point.outlier === true,
      };
    });
    return { person: series.person, floor, points };
  }

  function tickStep(pxPerSecond) {
    return TICK_STEPS.find((step) => step * pxPerSecond >= MIN_TICK_PX) || TICK_STEPS.at(-1);
  }

  // ---- DOM layer ---------------------------------------------------------------------------

  const SVG_NS = "http://www.w3.org/2000/svg";

  function svg(doc, tag, attributes, children) {
    const node = doc.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attributes || {})) {
      if (key === "text") node.textContent = value;
      else node.setAttribute(key, String(value));
    }
    for (const child of children || []) {
      if (child) node.append(child);
    }
    return node;
  }

  function el(doc, tag, props, children) {
    const node = doc.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (value === undefined || value === null || value === false) continue;
      if (key === "text") node.textContent = value;
      else if (key === "className") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : String(value));
    }
    for (const child of children || []) {
      if (child) node.append(child);
    }
    return node;
  }

  function section(ctx, id, title, children) {
    return el(ctx.doc, "section", { id, className: "block", "aria-labelledby": `${id}-title` }, [
      el(ctx.doc, "h2", { id: `${id}-title`, text: title }),
      ...children,
    ]);
  }

  function empty(ctx, text) {
    return el(ctx.doc, "p", { className: "empty", text });
  }

  function shotLink(ctx, shot) {
    return el(ctx.doc, "a", { className: "chip mono", href: `#shot-${shot}`, text: shot });
  }

  function levelMark(ctx, level) {
    return el(ctx.doc, "span", { className: `level level-${level}`, text: level });
  }

  // kind is image, video or audio; a video src may name its own start; a file that does not load leaves a note.
  function picture(ctx, src, alt, kind) {
    if (!src) return el(ctx.doc, "div", { className: "media media-none", text: alt });
    let node;
    if (kind === "video") {
      const start = src.includes("#t=") ? src : `${src}#t=${FIRST_FRAME_S}`;
      node = el(ctx.doc, "video", { src: start, preload: "metadata", controls: true, playsinline: true });
    } else if (kind === "audio") {
      node = el(ctx.doc, "audio", { src, preload: "none", controls: true });
    } else {
      node = el(ctx.doc, "img", { src, alt, loading: "lazy" });
    }
    node.classList.add("media", `media-${kind}`);
    node.addEventListener("error", () => {
      node.replaceWith(el(ctx.doc, "div", { className: "media media-none", text: `missing: ${src}` }));
    });
    return node;
  }

  function header(ctx) {
    const { doc, sections } = ctx;
    const film = sections.drama ? sections.drama.film : null;
    const gate = currentGate(sections);
    const written = SECTIONS.map((name) => {
      const at = sections[name] ? sections[name].written_at.replace("T", " ").slice(0, 16) : "not yet";
      return el(doc, "span", { className: "stamp", text: `${name} ${at}` });
    });
    const toggle = el(doc, "button", {
      type: "button",
      className: "theme",
      text: "Theme",
      "aria-label": "Switch between light and dark",
      onclick: () => switchTheme(ctx),
    });
    return el(doc, "header", { className: "top" }, [
      el(doc, "div", { className: "top-row" }, [
        el(doc, "h1", { text: film ? film.title : "Review" }),
        gate ? el(doc, "span", { className: "gate mono", text: gate.id }) : null,
        toggle,
      ]),
      film
        ? el(doc, "p", {
            className: "facts mono",
            text: [film.mode, `${seconds(film.runtime_s)}`, film.aspect_ratio, film.resolution]
              .filter(Boolean)
              .join(" · "),
          })
        : null,
      el(doc, "p", { className: "stamps" }, written),
    ]);
  }

  function nav(ctx) {
    const links = [
      ["needs", "Needs you"],
      ...(qcWritten(ctx.sections) ? [["qc", "QC"]] : []),
      ["brief", "Brief"],
      ...(canonOf(ctx.sections) ? [["canon", "Canon"]] : []),
      ...(keepOutOf(ctx.sections) ? [["keep-out", "Kept out"]] : []),
      ["timeline", "Timeline"],
      ["references", "References"],
      ["storyboard", "Storyboard"],
      ["animatic", "Animatic"],
      ["takes", "Takes"],
      ...(driftOf(ctx.sections) ? [["drift", "Face drift"]] : []),
      ...(pairsOf(ctx.sections) ? [["pairs", "Pairs"]] : []),
      ...(observedOf(ctx.sections) ? [["observed", "Observed"]] : []),
      ["montage", "Montage"],
    ];
    return el(ctx.doc, "nav", { className: "jump", "aria-label": "Sections" }, [
      ...links.map(([id, label]) => el(ctx.doc, "a", { href: `#${id}`, text: label })),
    ]);
  }

  // What the early gates approve: the brief, then the beats with what changes in each.
  function briefView(ctx) {
    const drama = ctx.sections.drama;
    if (!drama) return section(ctx, "brief", "Brief", [empty(ctx, "No drama data yet.")]);
    const rows = briefRows(drama.film);
    const told = rows.length
      ? el(ctx.doc, "dl", { className: "brief" }, rows.flatMap(([label, text]) => [
          el(ctx.doc, "dt", { text: label }),
          el(ctx.doc, "dd", { text }),
        ]))
      : empty(ctx, "The brief says nothing more than the facts above.");
    const beats = drama.beats.length
      ? el(ctx.doc, "ol", { className: "beats" }, drama.beats.map((beat) =>
          el(ctx.doc, "li", {}, [
            el(ctx.doc, "span", { className: "facts mono", text: beatLine(beat) }),
            beat.text ? el(ctx.doc, "span", { className: "beat-text", text: beat.text }) : null,
          ]),
        ))
      : empty(ctx, "No beats yet.");
    return section(ctx, "brief", "Brief", [
      told,
      el(ctx.doc, "details", { className: "fold" }, [el(ctx.doc, "summary", { text: counted(drama.beats.length, "beat") }), beats]),
    ]);
  }

  function canonEntryNode(ctx, entry) {
    const { doc } = ctx;
    const view = canonEntryView(entry);
    return el(doc, "li", { className: `canon-row ${view.open ? "is-open" : "is-cleared"}` }, [
      levelMark(ctx, view.level),
      el(doc, "span", { className: "chip mono", text: view.rule }),
      el(doc, "span", { className: "muted", text: view.kind }),
      el(doc, "span", { className: "canon-text", text: view.text }),
      view.path ? el(doc, "code", { text: view.path }) : null,
      view.fix ? el(doc, "span", { className: "canon-fix", text: `fix: ${view.fix}` }) : null,
      el(doc, "span", { className: `chip canon-state${view.open ? " is-open" : ""}`, text: view.state }),
    ]);
  }

  // The canon of a series episode under its brief; the open entries are among the needs too, where the writer put them.
  function canonView(ctx) {
    const entries = canonOf(ctx.sections);
    if (!entries) return null;
    const summary = canonSummary(entries);
    return section(ctx, "canon", summary.open ? `Canon (${summary.open} open)` : "Canon", [
      el(ctx.doc, "p", { className: "facts mono", text: canonLine(summary) }),
      el(ctx.doc, "ul", { className: "canon" }, entries.map((entry) => canonEntryNode(ctx, entry))),
    ]);
  }

  // What the pictures must not show, so the owner can say which one to lift.
  function keepOutNode(ctx, entry) {
    const view = keepOutView(entry);
    return el(ctx.doc, "li", { className: "canon-row is-open" }, [
      el(ctx.doc, "span", { className: "chip mono", text: view.what }),
      el(ctx.doc, "span", { className: "muted", text: view.where }),
      el(ctx.doc, "span", { className: "canon-text", text: `instead: ${view.instead}` }),
    ]);
  }

  function keepOutSection(ctx) {
    const entries = keepOutOf(ctx.sections);
    if (!entries || !entries.length) return null;
    return section(ctx, "keep-out", "Kept out of the pictures", [
      el(ctx.doc, "ul", { className: "canon" }, entries.map((entry) => keepOutNode(ctx, entry))),
    ]);
  }

  function clipTitle(item) {
    const told = [item.label, `${seconds(item.start_s)}–${seconds(item.end_s)}`];
    if (item.take) told.push(`take ${item.take}`);
    if (item.change) told.push(item.change);
    if (item.level) told.push(`worst finding: ${item.level}`);
    return told.join(" · ");
  }

  function clipNode(ctx, item, scale) {
    const width = Math.max((item.end_s - item.start_s) * scale - 2, 3);
    const classes = ["clip", `clip-${item.kind}`];
    if (item.take) classes.push(`take-${item.take}`);
    if (item.change) classes.push("changed");
    if (item.level) classes.push(`flag-${item.level}`);
    const tag = item.shot ? "a" : "div";
    return el(
      ctx.doc,
      tag,
      {
        className: classes.join(" "),
        href: item.shot ? `#shot-${item.shot}` : undefined,
        title: clipTitle(item),
        style: `left:${item.start_s * scale}px;width:${width}px`,
      },
      [el(ctx.doc, "span", { text: item.label })],
    );
  }

  function ruler(ctx, length, scale) {
    const step = tickStep(scale);
    const ticks = [];
    for (let at = 0; at <= length + 1e-9; at += step) {
      ticks.push(el(ctx.doc, "span", { className: "tick mono", style: `left:${at * scale}px`, text: seconds(at) }));
    }
    return el(ctx.doc, "div", { className: "ruler" }, ticks);
  }

  // Lanes drawn at a scale in pixels per second, with a playhead the animatic moves.
  function drawStrip(ctx, host, lanes, length, scale) {
    const width = Math.ceil(length * scale) + 8;
    const playhead = el(ctx.doc, "div", { className: "playhead", hidden: true });
    const moveTo = (time) => {
      playhead.hidden = time === null;
      if (time !== null) playhead.style.left = `${LANE_LABEL_PX + time * scale}px`;
    };
    const rows = lanes.map((lane) =>
      el(ctx.doc, "div", { className: `lane lane-${lane.name}` }, [
        el(ctx.doc, "div", { className: "lane-name mono", text: lane.name }),
        el(ctx.doc, "div", { className: "lane-track", style: `width:${width}px` }, lane.items.map((item) => clipNode(ctx, item, scale))),
      ]),
    );
    const ruled = el(ctx.doc, "div", { className: "lane lane-ruler" }, [
      el(ctx.doc, "div", { className: "lane-name" }),
      el(ctx.doc, "div", { className: "lane-track", style: `width:${width}px` }, [ruler(ctx, length, scale)]),
    ]);
    host.replaceChildren(ruled, ...rows, playhead);
    return moveTo;
  }

  function stripControl(ctx, lanes, length, onPlayhead) {
    const { doc } = ctx;
    const host = el(doc, "div", { className: "strip", role: "group", "aria-label": "Timeline" });
    let scale = 0;
    let movePlayhead = () => {};
    const redraw = () => {
      movePlayhead = drawStrip(ctx, host, lanes, length, scale);
    };
    const fit = () => {
      const room = Math.max(host.clientWidth - LANE_LABEL_PX - 8, 240);
      scale = Math.max(room / Math.max(length, 1), 2);
      redraw();
    };
    const zoom = (factor) => {
      scale = Math.min(Math.max(scale * factor, 2), 400);
      redraw();
    };
    const buttons = el(doc, "div", { className: "zoom" }, [
      el(doc, "button", { type: "button", text: "−", "aria-label": "Zoom out", onclick: () => zoom(1 / 1.5) }),
      el(doc, "button", { type: "button", text: "+", "aria-label": "Zoom in", onclick: () => zoom(1.5) }),
      el(doc, "button", { type: "button", text: "Fit", onclick: fit }),
    ]);
    ctx.afterMount.push(fit);
    if (onPlayhead) onPlayhead((time) => movePlayhead(time));
    return [buttons, host];
  }

  function legend(ctx) {
    const keys = [
      ["take-chosen", "take chosen"],
      ["take-done", "take back, not chosen"],
      ["take-open", "take running"],
      ["take-lost", "take refused or failed"],
      ["changed", "changed since approval"],
    ];
    return el(ctx.doc, "p", { className: "legend" }, keys.map(([cls, text]) =>
      el(ctx.doc, "span", { className: "key" }, [el(ctx.doc, "i", { className: `swatch ${cls}` }), el(ctx.doc, "span", { text })]),
    ));
  }

  function timelineView(ctx) {
    const lanes = stripLanes(ctx.sections);
    if (!lanes.length) return section(ctx, "timeline", "Timeline", [empty(ctx, "No drama data yet.")]);
    const length = filmLength(ctx.sections);
    return section(ctx, "timeline", "Timeline", [
      ...stripControl(ctx, lanes, length, (move) => ctx.playheads.push(move)),
      legend(ctx),
    ]);
  }

  function cardMedia(ctx, shot, takes) {
    const media = mediaOf(shot, takes);
    if (media.type === "video") return picture(ctx, media.src, shot.id, "video");
    if (media.type === "image") return picture(ctx, media.src, `sketch of ${shot.id}`, "image");
    return picture(ctx, null, "no sketch or take yet", "image");
  }

  // One line for each state a shot starts or holds, such as `fisherman soaked, from plate x`.
  function stateLines(shot) {
    return (shot.states || []).map((each) =>
      each.role === "starts"
        ? `${each.subject} starts ${each.state}`
        : `${each.subject} ${each.state}, sent ${each.plate}`,
    );
  }

  function cameraLine(shot) {
    const camera = shot.camera || {};
    return [camera.size, camera.angle, camera.movement].filter(Boolean).join(", ");
  }

  function aspectOf(film) {
    const match = /^(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)$/.exec((film && film.aspect_ratio) || "");
    return match ? `${match[1]} / ${match[2]}` : "16 / 9";
  }

  // Plays the schedule against the song when there is one, else against the wall clock.
  function animaticView(ctx) {
    const { doc, sections } = ctx;
    const schedule = animaticSchedule(sections);
    if (!schedule.length) return section(ctx, "animatic", "Animatic", [empty(ctx, "No shots to play yet.")]);
    const length = filmLength(sections);
    const song = sections.drama.song && sections.drama.song.file;
    const video = el(doc, "video", { playsinline: true, preload: "auto", className: "stage-media", hidden: true });
    const image = el(doc, "img", { alt: "", className: "stage-media", hidden: true });
    const blank = el(doc, "div", { className: "stage-blank mono", hidden: true });
    const audio = song ? el(doc, "audio", { src: song, preload: "auto" }) : null;
    video.muted = Boolean(audio);
    const stage = el(doc, "div", { className: "stage", style: `--ratio:${aspectOf(sections.drama.film)}` }, [video, image, blank]);
    const clock = el(doc, "span", { className: "mono", text: `${seconds(0)} / ${seconds(length)}` });
    const now = el(doc, "span", { className: "mono now" });
    const seek = el(doc, "input", { type: "range", min: "0", max: String(length), step: "0.04", value: "0", "aria-label": "Position" });
    const play = el(doc, "button", { type: "button", className: "play", text: "Play" });
    let playing = false;
    let startedAt = 0;
    let offset = 0;
    let current = null;
    const timeNow = () => {
      if (!playing) return offset;
      if (audio) return audio.currentTime;
      return offset + (performance.now() - startedAt) / 1000;
    };
    const show = (time, force) => {
      const frame = frameAt(schedule, time);
      const entry = frame ? frame.entry : null;
      if (entry !== current || force) {
        current = entry;
        video.hidden = image.hidden = blank.hidden = true;
        if (!entry || entry.media.type === "none") {
          blank.hidden = false;
          blank.textContent = entry ? `${entry.shot}: no sketch or take yet` : "";
        } else if (entry.media.type === "image") {
          image.hidden = false;
          image.src = entry.media.src;
        } else {
          video.hidden = false;
          if (video.getAttribute("src") !== entry.media.src) video.setAttribute("src", entry.media.src);
        }
        now.textContent = entry ? entry.shot : "";
      }
      if (entry && entry.media.type === "video") {
        const want = entry.media.in_s + frame.offset;
        if (Math.abs(video.currentTime - want) > 0.25) video.currentTime = want;
        if (playing && video.paused) video.play().catch(() => {});
        if (!playing && !video.paused) video.pause();
      }
      clock.textContent = `${seconds(time)} / ${seconds(length)}`;
      seek.value = String(time);
      for (const move of ctx.playheads) move(time);
    };
    const tick = () => {
      if (!playing) return;
      const time = timeNow();
      if (time >= length) {
        stop(0);
        return;
      }
      show(time, false);
      requestAnimationFrame(tick);
    };
    const start = () => {
      playing = true;
      play.textContent = "Pause";
      startedAt = performance.now();
      if (audio) {
        audio.currentTime = offset;
        audio.play().catch(() => {});
      }
      requestAnimationFrame(tick);
    };
    const stop = (at) => {
      offset = at === undefined ? timeNow() : at;
      playing = false;
      play.textContent = "Play";
      if (audio) audio.pause();
      video.pause();
      show(offset, true);
    };
    play.addEventListener("click", () => (playing ? stop() : start()));
    seek.addEventListener("input", () => {
      const wasPlaying = playing;
      stop(Number(seek.value));
      if (wasPlaying) start();
    });
    ctx.afterMount.push(() => show(0, true));
    const note = song ? "Plays with the song." : "No song: plays against the clock, with the sound of each take.";
    return section(ctx, "animatic", "Animatic", [
      stage,
      el(doc, "div", { className: "transport" }, [play, seek, clock, now]),
      el(doc, "p", { className: "muted", text: note }),
      audio,
    ]);
  }

  function judgeList(ctx, rows) {
    return el(
      ctx.doc,
      "ul",
      { className: "judge-list" },
      rows.map((one) =>
        el(ctx.doc, "li", {}, [
          el(ctx.doc, "span", { className: `chip judge-${one.severity}`, text: one.severity }),
          one.when ? el(ctx.doc, "span", { className: "judge-when mono", text: one.when }) : null,
          el(ctx.doc, "span", { className: "judge-question", text: one.question }),
          one.evidence ? el(ctx.doc, "span", { className: "judge-evidence", text: one.evidence }) : null,
        ]),
      ),
    );
  }

  function foldedList(ctx, summary, rows) {
    if (!rows.length) return null;
    return el(ctx.doc, "details", { className: "judge-minor" }, [
      el(ctx.doc, "summary", { text: summary }),
      judgeList(ctx, rows),
    ]);
  }

  function judgeBlock(ctx, judge) {
    const { doc } = ctx;
    const rows = judgeRows(judge);
    return el(doc, "div", { className: `judge judge-${rows.decision}` }, [
      el(doc, "p", { className: "judge-head", text: rows.head }),
      rows.failed.length ? judgeList(ctx, rows.failed) : null,
      foldedList(ctx, counted(rows.minor.length, "minor remark"), rows.minor),
      ...rows.notes.map((note) => el(doc, "p", { className: "muted", text: note })),
    ]);
  }

  function metricsBlock(ctx, metrics) {
    const { doc } = ctx;
    const view = metricRows(metrics);
    if (!view.rows.length && !view.method) return null;
    return el(doc, "div", { className: "metrics" }, [
      el(doc, "p", { className: "metrics-head", text: "Measures, display only" }),
      el(
        doc,
        "ul",
        { className: "metric-list" },
        view.rows.map((row) =>
          el(doc, "li", { className: row.unread ? "is-unread" : null }, [
            el(doc, "span", { className: "metric-label", text: row.label }),
            el(doc, "span", { className: "mono", text: row.text }),
            ...(row.flags || []).map((flag) => el(doc, "span", { className: "chip metric-flag", text: flag })),
            row.repeats ? el(doc, "a", { className: "mono", href: row.repeats, text: `may repeat ${row.repeats}` }) : null,
          ]),
        ),
      ),
      view.method ? el(doc, "p", { className: "muted", text: `measured with ${view.method}` }) : null,
    ]);
  }

  // A fix or a redraw names the request it works on and links the picture or take it replaced, if that was fetched.
  function chainLine(ctx, className, label, target) {
    const { doc } = ctx;
    return el(doc, "p", { className }, [
      el(doc, "span", { text: `${label} ` }),
      target.file
        ? el(doc, "a", { className: "mono", href: target.file, text: target.step })
        : el(doc, "span", { className: "mono", text: target.step }),
    ]);
  }

  function pickBlock(ctx, pick) {
    const line = pickLine(pick);
    return el(ctx.doc, "p", { className: `pick pick-${line.state}` }, [
      el(ctx.doc, "span", { text: line.text }),
      line.why ? el(ctx.doc, "span", { className: "muted", text: line.why }) : null,
    ]);
  }

  function attemptTile(ctx, attempt) {
    const { doc } = ctx;
    const kind = AUDIO_KINDS.includes(attempt.kind) ? "audio" : attempt.kind;
    const media = attempt.file
      ? picture(ctx, attempt.file, `${attempt.step} t${attempt.n}`, kind)
      : picture(ctx, null, attempt.state, "image");
    const state = LOST.has(attempt.state) ? "lost" : DONE.has(attempt.state) ? "done" : "open";
    const lines = [
      el(doc, "p", { className: "facts" }, [
        el(doc, "span", { className: "mono", text: `t${attempt.n}` }),
        el(doc, "span", { className: `chip take-${attempt.chosen ? "chosen" : state}`, text: attempt.chosen ? "chosen" : attempt.state }),
        attempt.usd !== undefined ? el(doc, "span", { className: "mono", text: money(attempt.usd) }) : null,
      ]),
      attempt.reason ? el(doc, "p", { className: "reason", text: attempt.reason }) : null,
      attempt.verdict
        ? el(doc, "p", { className: attempt.verdict.ok ? "verdict ok" : "verdict bad", text: `${attempt.verdict.ok ? "Passed" : "Failed"} review: ${attempt.verdict.text}` })
        : null,
      attempt.pick ? pickBlock(ctx, attempt.pick) : null,
      attempt.repairs ? chainLine(ctx, "repairs", "Repairs", attempt.repairs) : null,
      attempt.redraws ? chainLine(ctx, "redraws", "Redraw of", attempt.redraws) : null,
      attempt.prompt ? el(doc, "p", { className: "prompt-by mono", text: attempt.prompt.by === "agent" ? `Prompt written by ${attempt.prompt.agent || "an agent"}` : "Prompt written by the code" }) : null,
      attempt.judge ? judgeBlock(ctx, attempt.judge) : null,
      attempt.metrics ? metricsBlock(ctx, attempt.metrics) : null,
    ];
    const flagged = attempt.judge && attempt.judge.decision === "flag";
    return el(doc, "article", { className: `attempt${attempt.chosen ? " is-chosen" : ""}${flagged ? " is-flagged" : ""}` }, [media, el(doc, "div", { className: "card-body" }, lines)]);
  }

  const DRIFT_WIDTH = 480;
  const DRIFT_HEIGHT = 120;
  const DRIFT_PAD = 28;
  // Room on the left for the axis values, so they never sit over the first take's label.
  const DRIFT_AXIS = 44;

  function driftChart(ctx, curve) {
    const { doc } = ctx;
    const [width, height, pad, left] = [DRIFT_WIDTH, DRIFT_HEIGHT, DRIFT_PAD, DRIFT_AXIS];
    const at = (point) => [point.x + left, point.y + pad / 2];
    const axis = (value, y) => [
      svg(doc, "line", { class: "drift-axis", x1: left, x2: width + left, y1: y, y2: y }),
      svg(doc, "text", { class: "drift-tick", x: left - 18, y: y + 4, "text-anchor": "end", text: value.toFixed(1) }),
    ];
    const floorY = height + pad / 2;
    const marks = curve.points.map((point) => {
      const [x, y] = at(point);
      const title = `${point.take}: ${point.similarity.toFixed(2)}${point.outlier ? ", outlier" : ""}`;
      return svg(doc, "g", {}, [
        svg(doc, "circle", { class: `drift-point${point.outlier ? " is-outlier" : ""}`, cx: x, cy: y, r: 5 }, [svg(doc, "title", { text: title })]),
        svg(doc, "text", { class: "drift-label", x, y: floorY + 16, "text-anchor": "middle", text: point.shot || point.take }),
      ]);
    });
    const line = curve.points.map((point) => at(point).join(",")).join(" ");
    const outliers = curve.points.filter((point) => point.outlier).map((point) => point.take);
    return el(doc, "figure", { className: "drift-chart" }, [
      svg(doc, "svg", { viewBox: `0 0 ${width + left + pad} ${height + pad * 2}`, role: "img", "aria-label": `${curve.person}: face similarity in film order` }, [
        ...axis(1, pad / 2),
        ...axis(curve.floor, floorY),
        curve.points.length > 1 ? svg(doc, "polyline", { class: "drift-line", points: line }) : null,
        ...marks,
      ]),
      el(doc, "figcaption", { className: "facts" }, [
        el(doc, "span", { text: curve.person }),
        el(doc, "span", { className: "muted", text: counted(curve.points.length, "take") }),
        outliers.length ? el(doc, "span", { className: "chip drift-outlier", text: `outlier ${outliers.join(", ")}` }) : null,
      ]),
    ]);
  }

  // The drift curve of each person, from the fal section; absent until fal sends the field.
  function driftView(ctx) {
    const drift = driftOf(ctx.sections);
    if (!drift) return null;
    const attempts = ctx.sections.fal.attempts;
    return section(ctx, "drift", "Face drift", [
      el(ctx.doc, "p", { className: "muted", text: "The median similarity of each person's face in each take to their references and accepted takes, in film order. Display only: its bands are UNTESTED." }),
      ...(drift.length
        ? drift.map((series) => driftChart(ctx, driftCurve(series, attempts, DRIFT_WIDTH, DRIFT_HEIGHT)))
        : [empty(ctx, "No face was scored.")]),
    ]);
  }

  function pairSideNode(ctx, side) {
    const { doc } = ctx;
    return el(doc, "figure", { className: `pair-side${side.faulted ? " is-faulted" : ""}` }, [
      picture(ctx, side.src, `${side.step}: no take fetched`, "video"),
      el(doc, "figcaption", { className: "facts" }, [
        el(doc, "span", { className: "mono", text: side.step }),
        side.shot ? shotLink(ctx, side.shot) : null,
        el(doc, "span", { text: side.frame }),
        side.faulted ? el(doc, "span", { className: "chip pair-faulted", text: "faulted" }) : null,
      ]),
    ]);
  }

  function pairNode(ctx, pair) {
    const { doc } = ctx;
    const rows = pairRows(pair);
    return el(doc, "article", { className: `pair pair-${rows.decision}` }, [
      el(doc, "h3", { className: "pair-head" }, [
        el(doc, "span", { className: "mono", text: rows.join }),
        rows.kind ? el(doc, "span", { className: "chip", text: rows.kind }) : null,
      ]),
      el(doc, "div", { className: "pair-sides" }, rows.sides.map((side) => pairSideNode(ctx, side))),
      el(doc, "div", { className: `judge judge-${rows.decision}` }, [
        el(doc, "p", { className: "judge-head", text: rows.head }),
        rows.failed.length ? judgeList(ctx, rows.failed) : null,
        foldedList(ctx, `${counted(rows.unverified.length, "question")} not settled`, rows.unverified),
        foldedList(ctx, `${counted(rows.passed.length, "question")} passed`, rows.passed),
      ]),
    ]);
  }

  // Every judged join with its two frames side by side; the section is absent until fal sends the field.
  function pairsView(ctx) {
    const pairs = pairsOf(ctx.sections);
    if (!pairs) return null;
    const summary = pairSummary(pairs);
    return section(ctx, "pairs", summary.flag ? `Pairs (${summary.flag} flagged)` : "Pairs", [
      el(ctx.doc, "p", { className: "facts mono", text: pairLine(summary) }),
      ...pairs.map((pair) => pairNode(ctx, pair)),
    ]);
  }

  function observedRowNode(ctx, row) {
    const { doc } = ctx;
    const view = observedRowView(row);
    const differences = view.differences.map((one) =>
      el(doc, "li", {}, [
        el(doc, "span", { className: "obs-about", text: one.about }),
        el(doc, "span", { className: "obs-planned", text: `planned: ${one.planned}` }),
        el(doc, "span", { className: "obs-seen", text: `seen: ${one.observed}` }),
      ]),
    );
    return el(doc, "article", { className: `obs-row${view.open ? " is-open" : ""}` }, [
      el(doc, "h3", { className: "obs-head" }, [
        shotLink(ctx, view.shot),
        view.at ? el(doc, "span", { className: "muted mono", text: view.at }) : null,
        el(doc, "span", { className: `chip obs-status-${row.proposal.status}`, text: view.status }),
      ]),
      el(doc, "ul", { className: "obs-diffs" }, differences),
      el(doc, "p", { className: "obs-change" }, [
        el(doc, "span", { text: view.change }),
        view.target ? el(doc, "span", { className: "muted", text: " edits " }) : null,
        view.target ? shotLink(ctx, view.target) : null,
      ]),
    ]);
  }

  // Each take against the shot it serves and the change that follows; absent until drama sends the field.
  function observedView(ctx) {
    const rows = observedOf(ctx.sections);
    if (!rows) return null;
    const summary = observedSummary(rows);
    return section(ctx, "observed", summary.open ? `Observed (${summary.open} open)` : "Observed", [
      el(ctx.doc, "p", { className: "facts mono", text: observedLine(summary) }),
      ...rows.map((row) => observedRowNode(ctx, row)),
    ]);
  }

  // ---- the quick look: views -----------------------------------------------------------------

  const MARK_GLYPH = { error: "!", warning: "!", note: "i" };

  function mark(ctx, level) {
    return el(ctx.doc, "span", { className: `mark mark-${level}`, title: level, "aria-label": level, text: MARK_GLYPH[level] || "?" });
  }

  // Builds the body of a details element when it first opens, so a closed one costs no media.
  function lazy(ctx, summary, build, props) {
    const node = el(ctx.doc, "details", props, [summary]);
    node.addEventListener("toggle", () => {
      if (!node.open || node.dataset.built) return;
      node.dataset.built = "1";
      node.append(build());
    });
    return node;
  }

  // The element a link to this id lands on: a shot, a plate, or the shot a redraw step serves.
  function targetOf(ctx, id) {
    return ctx.targets.get(id) || null;
  }

  function idChip(ctx, id) {
    const target = targetOf(ctx, id);
    return target
      ? el(ctx.doc, "a", { className: "chip mono", href: `#${target}`, text: id })
      : el(ctx.doc, "span", { className: "chip mono", text: id });
  }

  // The first few ids as chips and a "+N" button for the rest.
  function chipRow(ctx, ids, limit) {
    const shown = limit === undefined ? SHOWN_CHIPS : limit;
    const row = el(ctx.doc, "span", { className: "chips" }, ids.map((id, place) => {
      const chip = idChip(ctx, id);
      if (place >= shown) chip.classList.add("extra");
      return chip;
    }));
    if (ids.length > shown) {
      const more = el(ctx.doc, "button", {
        type: "button",
        className: "chip more",
        text: `+${ids.length - shown}`,
        "aria-label": `${ids.length - shown} more`,
        onclick: (event) => {
          event.preventDefault();
          event.stopPropagation();
          row.classList.toggle("is-open");
        },
      });
      row.append(more);
    }
    return row;
  }

  function eventNode(ctx, event) {
    const { doc } = ctx;
    const head = el(doc, "summary", { className: "ev-head" }, [
      mark(ctx, event.level),
      event.rule ? el(doc, "span", { className: "chip mono", text: event.rule }) : null,
      el(doc, "span", { className: "ev-text", text: event.text }),
      event.count > 1 ? el(doc, "span", { className: "ev-count mono", text: `×${event.count}` }) : null,
      event.shots.length ? chipRow(ctx, event.shots) : null,
    ]);
    const body = event.needs.map((need) =>
      el(doc, "li", {}, [
        el(doc, "span", { text: need.text }),
        need.shot ? idChip(ctx, need.shot) : null,
        need.where ? el(doc, "code", { text: need.where }) : null,
      ]),
    );
    return el(doc, "details", { className: `ev ev-${event.level}${event.urgent ? " is-urgent" : ""}` }, [
      head,
      el(doc, "ul", { className: "ev-body" }, body),
    ]);
  }

  function findingLine(ctx, item) {
    const { doc } = ctx;
    return el(doc, "li", { className: `finding${item.view.closed ? " is-closed" : ""}` }, [
      mark(ctx, SEVERITY_LEVEL[item.row.severity] || "note"),
      el(doc, "span", { className: "qc-code mono", text: item.row.code }),
      el(doc, "span", { className: `chip qc-state qc-state-${item.row.disposition}`, text: item.view.state }),
      el(doc, "span", { className: "muted", text: `${item.view.source} · ${item.view.decided}` }),
      el(doc, "span", { className: "finding-note", text: noteOf(item.view) }),
    ]);
  }

  function codeGroupNode(ctx, group) {
    const { doc } = ctx;
    const level = SEVERITY_LEVEL[group.severity] || "note";
    const head = el(doc, "summary", { className: "ev-head" }, [
      mark(ctx, level),
      el(doc, "span", { className: "ev-code mono", text: group.code }),
      el(doc, "span", { className: "ev-text muted", text: noteOf(group.items[0].view) }),
      group.items.length > 1 ? el(doc, "span", { className: "ev-count mono", text: `×${group.items.length}` }) : null,
      chipRow(ctx, group.shots),
    ]);
    const lines = group.items.map((item) => {
      const line = findingLine(ctx, item);
      line.prepend(idChip(ctx, item.shot));
      return line;
    });
    return el(doc, "details", { className: `ev ev-${level}${group.severity === "blocker" ? " is-urgent" : ""}` }, [
      head,
      el(doc, "ul", { className: "ev-body" }, lines),
    ]);
  }

  function summaryTile(ctx, label, value, extra, tone) {
    return el(ctx.doc, "div", { className: `tile${tone ? ` tile-${tone}` : ""}` }, [
      el(ctx.doc, "span", { className: "tile-label", text: label }),
      el(ctx.doc, "strong", { className: "tile-value", text: value }),
      extra ? el(ctx.doc, "span", { className: "tile-extra muted", text: extra }) : null,
    ]);
  }

  function gateNotes(ctx, gate) {
    if (!gate || !gate.message) return null;
    const lines = gate.message.split("\n");
    const summary = el(ctx.doc, "summary", {}, [
      el(ctx.doc, "span", { text: `Gate ${gate.id} notes` }),
      el(ctx.doc, "span", { className: "muted", text: ` · ${counted(lines.length, "line")} · ${lines[0]}` }),
    ]);
    return lazy(ctx, summary, () => el(ctx.doc, "pre", { className: "gate-message", text: gate.message }), {
      id: "gate",
      className: "gate-notes",
    });
  }

  // The first screen: gate, stages, the counts that matter and what needs the owner now.
  function summaryView(ctx) {
    const { doc } = ctx;
    const info = summaryOf(ctx.sections);
    const tiles = [];
    if (info.gate) tiles.push(summaryTile(ctx, "Gate", info.gate.id, info.gate.asks));
    else tiles.push(summaryTile(ctx, "Gate", "no gate open", info.updated ? `updated ${info.updated}` : null));
    const open = info.blockers.blockersOpen;
    const fixing = info.blockers.blockers - open;
    tiles.push(summaryTile(ctx, "Blockers open", String(open), fixing ? `${fixing} more marked will fix` : "none waiting", open ? "bad" : "good"));
    if (info.coverage) {
      const missing = info.coverage.missing.length;
      tiles.push(summaryTile(ctx, "Shots without a take", `${missing} of ${info.coverage.total}`, missing ? info.coverage.missing.slice(0, 6).join(", ") + (missing > 6 ? " ..." : "") : "all covered", missing ? "bad" : "good"));
    }
    if (info.spent !== null) {
      const over = info.estimate !== null && info.spent > info.estimate;
      tiles.push(summaryTile(ctx, "Spent", money(info.spent), info.estimate !== null ? `of ${money(info.estimate)} estimated` : null, over ? "bad" : null));
    }
    tiles.push(summaryTile(ctx, "Errors", String(info.errors), null, info.errors ? "bad" : "good"));
    const stages = info.stages.map((stage) =>
      el(doc, "li", { className: stage.writtenAt ? null : "is-missing" }, [
        el(doc, "strong", { text: stage.name }),
        el(doc, "span", { className: "muted", text: stage.line }),
      ]),
    );
    const now = info.now.length
      ? el(doc, "div", { className: "now-list" }, [
          el(doc, "h3", { text: "Needs you now" }),
          ...info.now.map((item) => (item.kind === "event" ? eventNode(ctx, item.event) : codeGroupNode(ctx, item.group))),
          el(doc, "p", { className: "muted" }, [
            el(doc, "a", { href: "#needs", text: "All needs" }),
            doc.createTextNode(" · "),
            el(doc, "a", { href: "#qc", text: "All findings" }),
          ]),
        ])
      : el(doc, "p", { className: "muted", text: "Nothing needs you right now." });
    return el(doc, "section", { id: "summary", className: "block summary", "aria-label": "Summary" }, [
      el(doc, "div", { className: "tiles" }, tiles),
      el(doc, "ul", { className: "stages" }, stages),
      now,
      gateNotes(ctx, info.gate),
    ]);
  }

  function needsView(ctx) {
    const needs = needsOf(ctx.sections);
    if (!needs.length) return section(ctx, "needs", "Needs you", [empty(ctx, "Nothing open.")]);
    const events = eventsOf(needs);
    const loud = events.filter((event) => event.level !== "note");
    const notes = events.filter((event) => event.level === "note");
    const parts = [el(ctx.doc, "div", { className: "events" }, loud.map((event) => eventNode(ctx, event)))];
    if (notes.length) {
      const count = notes.reduce((sum, event) => sum + event.count, 0);
      parts.push(
        lazy(ctx, el(ctx.doc, "summary", { text: `${counted(count, "note")} (hidden)` }), () =>
          el(ctx.doc, "div", { className: "events" }, notes.map((event) => eventNode(ctx, event))),
        { className: "fold" }),
      );
    }
    return section(ctx, "needs", `Needs you (${needs.length} in ${counted(events.length, "event")})`, parts);
  }

  function foldedFindings(ctx, digest) {
    const { counts } = digest;
    const folds = [
      ["fyi", counts.fyi, "fyi"],
      ["closed", counts.closed, "closed"],
      ["earlier", counts.earlier, "from earlier attempts"],
    ].filter(([, count]) => count);
    if (!folds.length) return null;
    const summary = el(ctx.doc, "summary", { text: `Folded away: ${folds.map(([, count, word]) => `${count} ${word}`).join(" · ")}` });
    return lazy(ctx, summary, () =>
      el(ctx.doc, "div", { className: "folds" }, folds.map(([key, count, word]) =>
        lazy(ctx, el(ctx.doc, "summary", { text: `${count} ${word}` }), () =>
          el(ctx.doc, "div", { className: "events is-muted" }, codeGroups(digest.shots.flatMap((one) => one[key])).map((group) => codeGroupNode(ctx, group))),
        { className: "fold" }),
      )),
    { className: "fold" });
  }

  // Open findings of each shot's latest attempt, one line per rule; everything else is folded and counted.
  function qcView(ctx) {
    if (!qcWritten(ctx.sections)) return null;
    const digest = qcDigest(ctx.sections);
    const { counts } = digest;
    const groups = codeGroups(digest.shots.flatMap((one) => one.active));
    const loud = groups.filter((group) => group.severity === "blocker");
    const rest = groups.filter((group) => group.severity !== "blocker");
    const line = `${counted(counts.blockers, "blocker")} and ${counts.active - counts.blockers} other open, on each shot's latest attempt`;
    const listOf = (list) => el(ctx.doc, "div", { className: "events" }, list.map((group) => codeGroupNode(ctx, group)));
    const folded = (list, word) =>
      list.length
        ? lazy(ctx, el(ctx.doc, "summary", { text: `${counted(list.length, word)} more` }), () => listOf(list), { className: "fold" })
        : null;
    return section(ctx, "qc", `QC (${counts.active} open)`, [
      el(ctx.doc, "p", { className: "facts mono", text: line }),
      listOf(loud.slice(0, SHOWN_RULES)),
      folded(loud.slice(SHOWN_RULES), "blocker rule"),
      folded(rest, "issue rule"),
      foldedFindings(ctx, digest),
    ]);
  }

  function plateNode(ctx, plate) {
    const { doc } = ctx;
    const image = plate.file
      ? el(doc, "a", { className: "plate-link", href: plate.file, target: "_blank", rel: "noopener", "aria-label": `${plate.id} full size` }, [picture(ctx, plate.file, plate.id, "image")])
      : picture(ctx, null, "no file", "image");
    const older = plate.older.length
      ? el(doc, "div", { className: "plate-older" }, plate.older.map((one) =>
          el(doc, "a", { className: "plate-old", href: one.file, target: "_blank", rel: "noopener", title: `t${one.n} ${one.state}` }, [
            el(doc, "img", { src: one.file, alt: `${plate.id} t${one.n}`, loading: "lazy" }),
            el(doc, "span", { className: "mono", text: `t${one.n}` }),
          ]),
        ))
      : null;
    const pop = el(doc, "div", { className: "plate-pop" }, [
      el(doc, "p", { className: "mono", text: `${plate.id} · ${plate.kind} · ${plate.source}` }),
      plate.brief ? el(doc, "p", { text: plate.brief }) : null,
      plate.used_by.length ? el(doc, "p", { className: "users" }, [chipRow(ctx, plate.used_by, 10)]) : el(doc, "p", { className: "muted", text: "no shot uses it" }),
      older ? el(doc, "p", { className: "muted", text: `${counted(plate.older.length, "older version")}` }) : null,
      older,
    ]);
    const tile = el(doc, "figure", { id: `ref-${plate.id}`, className: "plate", tabindex: "0", title: plate.brief ? `${plate.id}: ${plate.brief}` : plate.id }, [
      image,
      el(doc, "figcaption", { className: "mono", text: plate.id }),
      plate.older.length ? el(doc, "span", { className: "plate-more", text: `+${plate.older.length}` }) : null,
      pop,
    ]);
    const flip = () => tile.classList.toggle("flip", tile.getBoundingClientRect().left > ctx.win.innerWidth / 2);
    tile.addEventListener("pointerenter", flip);
    tile.addEventListener("focusin", flip);
    return tile;
  }

  function plateGrid(ctx, plates) {
    return el(ctx.doc, "div", { className: "plates" }, plates.map((plate) => plateNode(ctx, plate)));
  }

  // Cast, places and props that serve more than one scene; per-scene plates sit with their scene.
  function refsView(ctx) {
    const drama = ctx.sections.drama;
    if (!drama || !drama.assets.length) return section(ctx, "references", "References", [empty(ctx, "No references.")]);
    const groups = ctx.resources.global;
    if (!groups.length) return section(ctx, "references", "References", [empty(ctx, "Every plate is used inside one scene; see the storyboard.")]);
    const total = groups.reduce((sum, group) => sum + group.plates.length, 0);
    const parts = groups.map((group) =>
      el(ctx.doc, "details", { className: "plate-group", open: true }, [
        el(ctx.doc, "summary", { text: `${group.label} (${group.plates.length})` }),
        plateGrid(ctx, group.plates),
      ]),
    );
    return section(ctx, "references", `References (${total} global)`, parts);
  }

  function thumb(ctx, shot, takes) {
    const media = mediaOf(shot, takes);
    if (media.type === "video") {
      const src = media.src.includes("#t=") ? media.src : `${media.src}#t=${FIRST_FRAME_S}`;
      return el(ctx.doc, "video", { className: "thumb", src, preload: "metadata", muted: true, playsinline: true, tabindex: "-1" });
    }
    if (media.type === "image") return el(ctx.doc, "img", { className: "thumb", src: media.src, alt: "", loading: "lazy" });
    return el(ctx.doc, "span", { className: "thumb thumb-none", text: "no take" });
  }

  function shotDetail(ctx, shot, takes, digest) {
    const { doc } = ctx;
    const group = takes.get(sourceStep(shot));
    const facts = [
      shot.beat_id ? el(doc, "span", { className: "chip mono", text: shot.beat_id }) : null,
      el(doc, "span", { className: "chip", text: shot.track }),
      group ? el(doc, "span", { className: `chip take-${group.state}`, text: counted(group.attempts.length, "attempt") }) : null,
    ];
    const lines = [
      cameraLine(shot) ? el(doc, "p", { className: "camera", text: cameraLine(shot) }) : null,
      el(doc, "p", { className: "action", text: shot.text }),
      shot.line ? el(doc, "blockquote", { text: shot.line.speaker ? `${shot.line.speaker}: ${shot.line.text}` : shot.line.text }) : null,
      shot.window ? el(doc, "p", { className: "window mono", text: `window of ${shot.window.from}, ${seconds(shot.window.in_s)}–${seconds(shot.window.out_s)}` }) : null,
      shot.insert_over ? el(doc, "p", { className: "window mono", text: `insert over ${shot.insert_over}` }) : null,
      ...stateLines(shot).map((text) => el(doc, "p", { className: "window mono", text })),
      group && firstOf(group.attempts, "redraws") ? el(doc, "p", { className: "window mono", text: `shows the redraw ${group.step}` }) : null,
    ];
    const badges = shot.findings.map((finding) =>
      el(doc, "li", { className: `badge level-${finding.level}`, title: finding.text }, [
        el(doc, "span", { className: "mono", text: finding.rule }),
        el(doc, "span", { text: finding.text }),
      ]),
    );
    const rows = digest ? [...digest.active, ...digest.fyi, ...digest.closed] : [];
    const earlier = digest ? digest.earlier : [];
    return el(doc, "div", { className: "shot-detail" }, [
      cardMedia(ctx, shot, takes),
      el(doc, "div", { className: "card-body" }, [
        el(doc, "p", { className: "facts" }, facts),
        ...lines,
        badges.length ? el(doc, "ul", { className: "badges" }, badges) : null,
        rows.length ? el(doc, "ul", { className: "findings" }, rows.map((item) => findingLine(ctx, item))) : null,
        earlier.length
          ? lazy(ctx, el(doc, "summary", { text: `${counted(earlier.length, "finding")} from earlier attempts` }), () =>
              el(doc, "ul", { className: "findings" }, earlier.map((item) => findingLine(ctx, item))),
            { className: "fold" })
          : null,
      ]),
    ]);
  }

  // One compact row per shot; the card opens on click.
  function shotRow(ctx, shot, takes, digest) {
    const { doc } = ctx;
    const group = takes.get(sourceStep(shot));
    const state = group ? group.state : "none";
    const headline = shotHeadline(shot, digest);
    const blocked = digest && digest.active.some((item) => item.row.severity === "blocker" && item.row.disposition === "open");
    const summary = el(doc, "summary", { className: "shot-sum" }, [
      thumb(ctx, shot, takes),
      el(doc, "span", { className: "shot-id mono", text: shot.id }),
      el(doc, "span", { className: "shot-time mono muted", text: `${seconds(shot.start_s)}–${seconds(shot.end_s)}` }),
      el(doc, "span", { className: `chip take-${state}`, text: state === "none" ? "no take" : state }),
      shot.change ? el(doc, "span", { className: `chip mark-${shot.change}`, text: shot.change }) : null,
      headline ? mark(ctx, headline.level) : null,
      el(doc, "span", { className: `shot-head${headline ? "" : " muted"}`, text: headline ? headline.text : shot.text }),
    ]);
    return lazy(ctx, summary, () => shotDetail(ctx, shot, takes, digest), {
      id: `shot-${shot.id}`,
      className: `shot${blocked ? " is-blocked" : ""}${shot.change ? " changed" : ""}`,
      tabindex: "-1",
    });
  }

  function sceneBlock(ctx, scene, takes) {
    const { doc } = ctx;
    const plates = scene.scene ? ctx.resources.scenes.get(scene.scene) : null;
    return el(doc, "div", { className: "scene" }, [
      scene.scene
        ? el(doc, "h4", { className: "scene-head" }, [
            el(doc, "span", { className: "mono", text: scene.scene }),
            el(doc, "span", { className: "muted mono", text: `${seconds(scene.start_s)}–${seconds(scene.end_s)} · ${counted(scene.shots.length, "shot")}` }),
          ])
        : null,
      plates ? plateGrid(ctx, plates) : null,
      el(doc, "div", { className: "shot-list" }, scene.shots.map((shot) => shotRow(ctx, shot, takes, ctx.digestOf.get(shot.id)))),
    ]);
  }

  function storyboardView(ctx) {
    const groups = cardsByAct(ctx.sections.drama);
    if (!groups.length) return section(ctx, "storyboard", "Storyboard", [empty(ctx, "No drama data yet.")]);
    const takes = takeIndex(takeSource(ctx.sections));
    const acts = groups.map((group) =>
      el(ctx.doc, "div", { className: "act" }, [
        el(ctx.doc, "h3", { text: group.label }),
        ...scenesIn(group.shots).map((scene) => sceneBlock(ctx, scene, takes)),
      ]),
    );
    return section(ctx, "storyboard", "Storyboard", acts);
  }

  // One line per step: its used attempt and what the judge said; older attempts open from the line.
  function takeStep(ctx, group) {
    const { doc } = ctx;
    const used = group.chosen || usableTake(group) || group.attempts[group.attempts.length - 1];
    const earlier = group.attempts.filter((attempt) => attempt !== used);
    const word = used.judge ? judgeRows(used.judge).head : used.reason || used.state;
    const summary = el(doc, "summary", { className: "step-sum" }, [
      el(doc, "span", { className: "mono", text: group.step }),
      el(doc, "span", { className: "chip", text: group.kind }),
      el(doc, "span", { className: `chip take-${group.state}`, text: group.state }),
      group.shot ? idChip(ctx, group.shot) : null,
      el(doc, "span", { className: "muted mono", text: `${counted(group.attempts.length, "attempt")} · ${money(group.usd)}` }),
      el(doc, "span", { className: "step-word", text: word }),
    ]);
    return lazy(ctx, summary, () =>
      el(doc, "div", { className: "step-body" }, [
        el(doc, "div", { className: "attempts" }, [attemptTile(ctx, used)]),
        earlier.length
          ? lazy(ctx, el(doc, "summary", { text: `${counted(earlier.length, "earlier attempt")}` }), () =>
              el(doc, "div", { className: "attempts" }, earlier.map((attempt) => attemptTile(ctx, attempt))),
            { className: "fold" })
          : null,
      ]),
    { className: "step" });
  }

  function takesView(ctx) {
    const fal = ctx.sections.fal;
    if (!fal) return section(ctx, "takes", "Takes", [empty(ctx, "No fal data yet: it appears after the first submission.")]);
    const plan = fal.plan;
    const spend = plan.estimate_usd !== undefined ? `${money(plan.spent_usd)} of ${money(plan.estimate_usd)} estimated` : `${money(plan.spent_usd)} spent`;
    const groups = groupTakes(fal.attempts).map((group) => takeStep(ctx, group));
    return section(ctx, "takes", "Takes", [
      el(ctx.doc, "p", { className: "facts mono", text: `plan ${plan.plan_id} · ${spend}` }),
      groups.length ? el(ctx.doc, "div", { className: "steps" }, groups) : empty(ctx, "No submission yet."),
    ]);
  }

  function montageView(ctx) {
    const resolve = ctx.sections.resolve;
    if (!resolve) return section(ctx, "montage", "Montage", [empty(ctx, "No conform plan yet.")]);
    let movePlayhead = () => {};
    const parts = [...stripControl(ctx, montageLanes(resolve), resolve.timeline.duration_s, (move) => (movePlayhead = move))];
    if (resolve.render) {
      const player = picture(ctx, resolve.render.file, "render", "video");
      // The render is the montage, so its own clock moves the playhead over the tracks.
      player.addEventListener("timeupdate", () => movePlayhead(player.currentTime));
      const rows = resolve.render.qc.map((row) =>
        el(ctx.doc, "tr", {}, [
          el(ctx.doc, "th", { scope: "row", text: row.name }),
          el(ctx.doc, "td", { className: "mono", text: row.value }),
          el(ctx.doc, "td", { className: row.ok === false ? "bad" : row.ok ? "ok" : "muted", text: row.ok === null ? "—" : row.ok ? "pass" : "fail" }),
        ]),
      );
      parts.push(
        el(ctx.doc, "div", { className: "render" }, [
          player,
          el(ctx.doc, "div", { className: "table-wrap" }, [el(ctx.doc, "table", { className: "qc" }, [el(ctx.doc, "tbody", {}, rows)])]),
        ]),
      );
    }
    return section(ctx, "montage", "Montage", parts);
  }

  const THEME_KEY = "review-theme";

  function readTheme(win) {
    try {
      return win.localStorage.getItem(THEME_KEY);
    } catch (error) {
      return null;
    }
  }

  function switchTheme(ctx) {
    const rootNode = ctx.doc.documentElement;
    const dark = rootNode.dataset.theme
      ? rootNode.dataset.theme === "dark"
      : ctx.win.matchMedia && ctx.win.matchMedia("(prefers-color-scheme: dark)").matches;
    rootNode.dataset.theme = dark ? "light" : "dark";
    try {
      ctx.win.localStorage.setItem(THEME_KEY, rootNode.dataset.theme);
    } catch (error) {
      // A page opened from disk may have no storage; the choice then lasts for this visit.
    }
  }

  function followHash(ctx) {
    const target = ctx.win.location.hash.slice(1);
    if (!target.startsWith("shot-") && !target.startsWith("ref-")) return;
    const node = ctx.doc.getElementById(target);
    if (!node) return;
    for (let up = node; up; up = up.parentElement) if (up.tagName === "DETAILS") up.open = true;
    node.scrollIntoView({ block: "center" });
    node.classList.remove("flash");
    void node.offsetWidth;
    node.classList.add("flash");
    node.focus({ preventScroll: true });
  }

  // Where a link to an id lands: shots and plates by their own ids, redraw steps on the shot they serve.
  function targetsOf(sections) {
    const targets = new Map(stepShots(sections.fal));
    for (const [step, shot] of targets) targets.set(step, `shot-${shot}`);
    const drama = sections.drama;
    for (const asset of drama ? drama.assets : []) targets.set(asset.id, `ref-${asset.id}`);
    for (const shot of drama ? drama.shots : []) targets.set(shot.id, `shot-${shot.id}`);
    return targets;
  }

  function draw(doc, win) {
    const sections = sectionsOf(win.REVIEW_DATA);
    const ctx = { doc, win, sections, playheads: [], afterMount: [] };
    ctx.targets = targetsOf(sections);
    ctx.resources = resourcesOf(sections);
    ctx.digestOf = new Map(qcDigest(sections).shots.map((one) => [one.shot, one]));
    const theme = readTheme(win);
    if (theme === "dark" || theme === "light") doc.documentElement.dataset.theme = theme;
    const film = sections.drama ? sections.drama.film : null;
    const gate = currentGate(sections);
    doc.title = `${film ? film.title : "Film"}${gate ? ` · ${gate.id}` : ""} review`;
    const main = el(doc, "main", { className: "page" }, [
      summaryView(ctx),
      needsView(ctx),
      qcView(ctx),
      briefView(ctx),
      canonView(ctx),
      keepOutSection(ctx),
      timelineView(ctx),
      refsView(ctx),
      storyboardView(ctx),
      animaticView(ctx),
      takesView(ctx),
      driftView(ctx),
      pairsView(ctx),
      observedView(ctx),
      montageView(ctx),
    ]);
    doc.getElementById("app").replaceChildren(header(ctx), nav(ctx), main);
    for (const run of ctx.afterMount) run();
    return ctx;
  }

  // A fold is named by its summary text and its order among folds of the same text.
  function foldKeys(doc) {
    const seen = new Map();
    return Array.from(doc.querySelectorAll("details")).map((node) => {
      const summary = node.querySelector("summary");
      const text = summary ? summary.textContent : "";
      const count = seen.get(text) || 0;
      seen.set(text, count + 1);
      return { node, key: `${text}#${count}` };
    });
  }

  // Draws the page again after new data came in, keeping the scroll position and the open folds.
  function redraw(doc, win) {
    const open = new Set(foldKeys(doc).filter(({ node }) => node.open).map(({ key }) => key));
    const top = win.scrollY || 0;
    const ctx = draw(doc, win);
    for (const { node, key } of foldKeys(doc)) if (open.has(key)) node.open = true;
    win.scrollTo(0, top);
    return ctx;
  }

  let reloads = 0;

  // A fresh script tag per data file: it reloads from disk where fetch is refused, and a file
  // that is not written yet only fires an error.
  function reloadData(doc) {
    return Promise.all(
      SECTIONS.map(
        (name) =>
          new Promise((resolve) => {
            const node = doc.createElement("script");
            const done = () => {
              node.remove();
              resolve();
            };
            node.onload = done;
            node.onerror = done;
            reloads += 1;
            node.src = `data/${name}.js?t=${Date.now()}-${reloads}`;
            doc.head.appendChild(node);
          }),
      ),
    );
  }

  function mediaPlaying(doc) {
    return Array.from(doc.querySelectorAll("video, audio")).some((node) => !node.paused);
  }

  // One poll: load the data again and call `remount` only when the content differs. A hidden tab
  // and a playing take wait for the next poll, so nothing is redrawn under a viewer.
  function watchData(doc, win, remount, load) {
    let last = JSON.stringify(sectionsOf(win.REVIEW_DATA));
    let busy = false;
    return async function poll() {
      if (busy || doc.hidden) return false;
      busy = true;
      try {
        await load();
        const now = JSON.stringify(sectionsOf(win.REVIEW_DATA));
        if (now === last || mediaPlaying(doc)) return false;
        last = now;
        remount();
        return true;
      } finally {
        busy = false;
      }
    };
  }

  function mount(doc, win) {
    let ctx = draw(doc, win);
    win.addEventListener("hashchange", () => followHash(ctx));
    followHash(ctx);
    const poll = watchData(doc, win, () => (ctx = redraw(doc, win)), () => reloadData(doc));
    win.setInterval(poll, POLL_MS);
    doc.addEventListener("visibilitychange", poll);
  }

  return {
    sectionsOf,
    stateLines,
    currentGate,
    briefRows,
    beatLine,
    counted,
    seconds,
    money,
    filmLength,
    groupTakes,
    judgeRows,
    whenWords,
    metricRows,
    offsetWords,
    pickLine,
    driftOf,
    driftCurve,
    needsOf,
    eventsOf,
    qcDigest,
    codeGroups,
    takeCoverage,
    summaryOf,
    newestWrite,
    resourcesOf,
    scenesIn,
    shotHeadline,
    qcRowsOf,
    qcWritten,
    qcSummary,
    qcLine,
    qcByShot,
    qcRowView,
    pairsOf,
    pairRows,
    pairSummary,
    pairLine,
    observedOf,
    observedRowView,
    observedSummary,
    observedLine,
    canonOf,
    canonEntryView,
    canonSummary,
    canonLine,
    keepOutOf,
    keepOutView,
    stripLanes,
    montageLanes,
    cardsByAct,
    animaticSchedule,
    frameAt,
    tickStep,
    watchData,
    reloadData,
    foldKeys,
    mount,
  };
});

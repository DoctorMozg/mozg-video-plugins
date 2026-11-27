"""The fenced dramakit commands that cannot run as written on a contract example, and why."""

from __future__ import annotations

from collections.abc import Mapping

NEEDS_ANSWER = "needs the answer file of a judge, which only a review round makes"
NEEDS_ACCEPTED = "needs the accepted findings that the gate writes from a judge's answer"
NEEDS_DECISIONS = "needs the decisions file that the triage writes from the user's answers"
NEEDS_TRANSCRIPT = "needs a transcript file, which no contract example has"
NEEDS_PROBE = "needs the probe file of dvr-probe, and a replay starts no program but dramakit"
NEEDS_ANALYSIS = (
    "needs the song analysis that dvr-analyze-music writes, and a replay starts no program but "
    "dramakit"
)
NEEDS_COPY = "needs the copy of the package that the skill makes before it edits the package"
OWN_FOLDER = "the worked example ran in a folder of its own, on files the example does not have"
TASK_PATH = "the worked example writes <task> for the whole run folder path, not the folder name"
SHOWS_REFUSAL = "the transcript shows the refusal of a repeat on purpose, so it fails as written"
FLOW_NODE = "a node of a flow diagram that names the command without its arguments"
NEEDS_SHEET = "needs a face sheet kept as a file, which no contract example has"
NEEDS_LEDGER = "needs the ledger export that falkit writes after a run, which no replay folder has"
NEEDS_OBSERVED = "needs the observed file that takes observe writes from a ledger export"
NEEDS_MANIFEST = (
    "needs a bound manifest that dvr-manifest bind writes, with its takes on disk, which no "
    "contract example has"
)
NEEDS_VERSIONS = (
    "needs a package whose brief asks for versions and aspects, which no contract example has"
)
NEEDS_KEEPER = "needs the answer of the viewer-keeper in ask mode, which only a viewer round makes"
NEEDS_VIEWING = "needs the viewing.json that ffkit writes from a master, which no replay folder has"
NEEDS_VIEWERS = "needs the answers of blind viewers and the grades of the keeper, made by agents"
NEEDS_BIBLE = "needs a series bible or a draft of one, which no contract example of a package has"

# Keyed by the command as written in the skill, so that a changed line is looked at again.
SKIPPED: Mapping[str, str] = {
    "dramakit review gate <package> <rule ids> <round>/<pass>.answer.json "
    "<round>/<pass>.accepted.json": NEEDS_ANSWER,
    "dramakit review record <package> <all rules> <round>/*.accepted.json": NEEDS_ACCEPTED,
    "dramakit review gate <package> <rule ids> <round>/canon-2/canon.answer.json "
    "<round>/canon-2/canon.accepted.json": NEEDS_ANSWER,
    "dramakit review record <package> <rule ids> "
    "<round>/canon-2/canon.accepted.json": NEEDS_ACCEPTED,
    "dramakit review decide <package> <round>/decisions.json --live <round>/live.json "
    "--role reviewer": NEEDS_DECISIONS,
    "dramakit review decide <package> .mz/task/<task>/decisions.json "
    "--live .mz/task/<task>/check.json --role writer": NEEDS_DECISIONS,
    "dramakit review decide <package> .mz/task/<task>/decisions.json "
    "--live .mz/task/<task>/bible-check.json --role writer": NEEDS_DECISIONS,
    "dramakit review decide <package> .mz/task/<task>/decisions.json "
    "--live .mz/task/<task>/stage-check/report.json --role writer": NEEDS_DECISIONS,
    "dramakit review decide <package> .mz/task/<task>/decisions.json "
    "--live .mz/task/<task>/story-check/report.json --role writer": NEEDS_DECISIONS,
    "dramakit footage transcript <file>": NEEDS_TRANSCRIPT,
    "dramakit footage inventory .mz/task/<task>/inventory_probe.json": NEEDS_PROBE,
    "dramakit footage inventory .mz/task/<task>/inventory_probe.json --into <package>": NEEDS_PROBE,
    "dramakit brief song <package> --analysis <film>/drama/song-analysis.json": NEEDS_ANALYSIS,
    "dramakit brief song drama/package.json --analysis drama/song-analysis.json": OWN_FOLDER,
    "dramakit beats compare .mz/task/<task>/package.before.json <package>": NEEDS_COPY,
    "dramakit package export NightBakery/drama/package.json "
    "--generation-plan <task>/plan_r1.json": TASK_PATH,
    "dramakit package export NightBakery/drama/package.json "
    "--assembly-manifest <task>/manifest_r1.json": TASK_PATH,
    "dramakit check package.json --stage script --strict": OWN_FOLDER,
    "dramakit fountain lint script_draft1.fountain --mode generated": OWN_FOLDER,
    "dramakit fountain lint script.fountain --mode generated": OWN_FOLDER,
    "dramakit script fill package.json": OWN_FOLDER,
    "dramakit queue list HarbourMorning/drama/review_queue.md --open": SHOWS_REFUSAL,
    "dramakit package export <package> --generation-plan "
    "HarbourMorning/drama/export/r1/plan.json": SHOWS_REFUSAL,
    "dramakit package export <package> --assembly-manifest "
    "<film>/drama/export/r1/manifest_s15.json --version s15": NEEDS_VERSIONS,
    "dramakit package export <package> --assembly-manifest "
    "<film>/drama/export/r1/manifest_9x16.json --aspect 9:16": NEEDS_VERSIONS,
    "dramakit package export <package> --assembly-manifest "
    "<film>/drama/export/r1/manifest_s15_9x16.json --version s15 --aspect 9:16": NEEDS_VERSIONS,
    "dramakit package export": FLOW_NODE,
    "dramakit faces crop <package> --asset fisherman-ref --grid 2x4 "
    "--views front,three_quarter_left,three_quarter_right,profile_left,,,,": NEEDS_SHEET,
    "dramakit takes observe <package> --ledger <file> --json "
    "> <film>/review/observed-takes-<n>.json": NEEDS_LEDGER,
    "dramakit takes fit <package> --ledger <file>": NEEDS_LEDGER,
    "dramakit review page <package> --observed <film>/review/observed-takes-<n>.json": (
        NEEDS_OBSERVED
    ),
    "dramakit viewer key <package> --out <round>/key.json --why <round>/why.answer.json": (
        NEEDS_KEEPER
    ),
    "dramakit viewer view <round>/key.json <round>/viewing/viewing.json <round>": NEEDS_VIEWING,
    "dramakit viewer gate <round>/key.json <round> <round>/grades.json": NEEDS_VIEWERS,
    "dramakit review plan <package> --cut <file>": NEEDS_MANIFEST,
    "dramakit review view <package> <round> --cut <file>": NEEDS_MANIFEST,
    'dramakit series open <episode> --day <day> --words "<words>" --series <series>': NEEDS_BIBLE,
    "dramakit series cast <package>": NEEDS_BIBLE,
    'dramakit series release <episode> --package <package> --words "<words>" '
    "--series <series>": NEEDS_BIBLE,
    'dramakit series close <episode> --words "<words>" --series <series>': NEEDS_BIBLE,
    "dramakit series adopt <package> --day <day> --series <series>": NEEDS_BIBLE,
    'dramakit series adopt confirm --group facts --words "<words>" --series <series>': NEEDS_BIBLE,
    'dramakit series init <series> --from <draft> --words "<words>"': NEEDS_BIBLE,
    'dramakit series window --from <draft> --series <series> --words "<words>"': NEEDS_BIBLE,
}

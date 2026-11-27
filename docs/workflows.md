# Workflows

End-to-end routes through the suite, with the skill that owns each step. Back to the [docs index](README.md). Install and first runs are in [getting-started.md](getting-started.md).

Skills load from their descriptions, so a route is a sequence of plain requests. Each skill names the next one in its hand-over message. Every film lives in one folder, `<film>`, with the package in `<film>/drama/`.

```text
idea or song
  -> package            dramaturgy
  -> generation plan    fal-media (fal-plan, fal-run)
  -> bound manifest     dvr-manifest bind
  -> master             ffmpeg-render (ffkit render) or davinci-resolve
  -> upload text        publish
```

## Generated film

The main route: a film made of takes generated on fal.ai.

1. **Package.** Ask for the film and work through the dramaturgy skills in order: `drama-brief`, `drama-story`, `drama-bible` (cast, places, props), `drama-script`, `drama-shots`, `drama-audio`. `drama-review` critiques any stage, and `drama-rework` applies one creative change across all of them.
1. **Seal and export.** `drama-package` seals the package, runs the review round and exports two files for approval: the generation plan (`plan.json`) and the edit manifest skeleton (`manifest.json`), both under `<film>/drama/export/r1/`. The gate shows on the film's review page.
1. **Plates.** `fal-assets` makes the reference plates, voice lines, music beds and GLB props the plan names. A plate is judged and looked at before the clips that use it.
1. **Plan.** `fal-plan` checks the plan and prices it with `falkit estimate`. Run `/fal-media:fal-init` first if no budget is set, because with no budget every billable call is denied.
1. **Run.** `fal-run` submits one job at a time, fetches the files with `falkit fetch`, judges each take and asks you take by take. It resumes after a closed session without paying twice (`falkit plan status`). `fal-seedance` and `fal-h3` make single clips outside a plan.
1. **Hand over.** `falkit ledger export --plan PLAN --out FILE` writes the generation ledger.
1. **Bind.** `dvr-manifest bind --skeleton manifest.json --folder TAKES --ledger FILE --out BOUND.json` binds the takes to the shots. `dvr-probe --manifest BOUND.json` checks every file against its shot.
1. **Render.** Pick one of the two routes below.
1. **Publish.** Deliver a platform file, then ask `publish-listing` for the text.

### Render with ffkit

`ff-render` renders headless with ffmpeg alone: no Resolve, no display.

```bash
ffkit plan BOUND.json                           # nothing runs, read the warnings
ffkit render BOUND.json --out DIR --name film  # film_master.mov, film_review.mp4, film.graph.txt
ffkit verify BOUND.json DIR/film_review.mp4    # again, after a side file changes
```

Grades, effects and graphics ride in side files, never in the manifest. The review file is for looking, and the master goes on to delivery.

### Render with Resolve

Use Resolve when the cut needs hand grading, Fusion titles or hand edits.

1. `resolve-entry` checks the machine and names the project. Every write compares the project name with the one you gave, and no name means no write.
1. `resolve-assemble-ai-media` runs `dvr-doctor status`, bind, `dvr-probe`, `dvr-transcribe --check`, then `dvr-prepare` and a dry `dvr-conform plan`. You approve the conform plan on the review page, a backup is made, and `dvr-conform apply` builds a new timeline beside your work.
1. `resolve-timeline`, `resolve-audio`, `resolve-colour`, `resolve-captions` and `resolve-fusion` polish the cut, each after a fresh `dvr-backup`.
1. `resolve-render` makes the master in a new name under a Media Storage volume, and `resolve-verify` proves it with `ffprobe` and frames.

### Deliver and publish

`resolve-deliver` (`dvr-deliver MASTER OUT --platform ID`) makes platform files with AAC, loudness and a cover. It never uploads. `publish-listing` then reads the package and the delivered cuts, writes candidate titles and captions, holds each to the film, picks in pairs, and writes `<film>/delivery/listing.json` and a readable `listing.md`. It stops when no cut is delivered.

## From a song

A music film starts at the brief. `drama-brief` takes the song file and its section list, and no lyrics are written. Measure the song once, into new files:

```bash
ffkit beats /abs/song.wav --out <film>/drama/song-beats.json
dvr-analyze-music /abs/song.wav --vocals --stem /abs/vocals.wav --beats <film>/drama/song-beats.json --out <film>/drama/song-analysis.json
```

`dramakit brief song` reads the analysis into the brief. From there the route is the generated film. `fal-h3` pins the song as the soundtrack of a clip that a singer lip-syncs.

## Filmed footage

A recap or reel from clips you supply. No generation is needed.

1. `dvr-probe --json --origin footage CLIP...` reads the files, and `dramakit footage inventory REPORT --into PACKAGE` adds them to a footage brief. Neither needs Resolve running.
1. `drama-brief` (footage mode), `drama-story` and `drama-shots` pick clip ranges. `drama-package` exports the manifest. The chain from a real scan file is UNTESTED.
1. For a reel from long or phone footage, `ff-montage` scans for moments (`ffkit scan`), reframes to 9:16, fits a song, burns in captions, and renders with `ffkit render`.
1. Render with `ff-render` or Resolve, as above.

## Animation

Classic 2D animation and 3D stage takes, drawn locally with `animkit`, no generative video.

1. `anim-rig` builds and checks a cutout character from SVG, PSD or PNG art.
1. `anim-shot` writes one shot as a scene with blocking, lip-sync, camera and parallax. `anim-stage` builds a 3D stage from GLB props, cutout cards and primitives.
1. `anim-render` renders to a new name (`animkit render SCENE --out takes/s01-v1.mp4`), checks frames and `ffprobe`, has the take judged, and exports the takes with `animkit takes export ... --out FILE.ledger.json`.
1. Bind beside fal: `dvr-manifest bind --skeleton S --ledger FAL_LEDGER --ledger ANIM_LEDGER --out BOUND`. Render as above.

A film made only of animated takes skips the package and the ledger. `animkit takes manifest` writes the manifest directly.

## An ad

The `ad` family of dramaturgy plans a call to action, legal supers, a brand kit, the product and its packshot, and cut-downs at other aspects. Ad support is UNTESTED on a real ad.

1. Run the generated film route with the `ad` family chosen in the brief.
1. Export each cut-down as its own manifest: `dramakit package export PACKAGE --assembly-manifest OUT --version ID --aspect 9:16`.
1. `ffkit render` draws the end card, the legal super, captions and logo from the manifest, with no graphics file. `ffkit reframe-film MANIFEST --aspect 9:16 --out DIR` writes the crop paths for an aspect version, and `--reframe` takes them at render time.

## A series

`drama-series` keeps the bible and canon of episodes made over time.

1. `dramakit series init` starts the bible on your go. `dramakit series window` plans the next three to five episodes.
1. `dramakit series open EPISODE` makes the episode's film folder and package. The episode then runs the generated film route, with the series beside each skill.
1. After delivery, `dramakit series release` records the package and `dramakit series close` takes its changes into canon. `series adopt` takes in a film made before the bible, and `series retcon` records a change to settled canon.

The canon check refuses a fact that contradicts the bible at export, before any take is paid for.

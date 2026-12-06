# Third-party notices

The repository's own code is Apache-2.0 (see `LICENSE`). This file lists the third-party files that ship inside the tree, then the models that are fetched at run time and are not shipped. Each vendored folder has a JSON record (version, source, npm integrity, sha256 per file) beside its licence, and those records are the source for this file.

## Vendored code

| Component                       | Version | Licence | Copyright                   | Where                                                                                                                                                             |
| ------------------------------- | ------- | ------- | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| three.js and its example addons | 0.187.0 | MIT     | 2010-2026 three.js authors  | `contracts/three/` (source), copies in `plugins/dramaturgy/data/vendor/three/` and `plugins/animation/data/vendor/three/`, with a record `three.json` beside each |
| three-mesh-bvh                  | 0.9.18  | MIT     | 2018 Garrett Johnson        | `contracts/three-mesh-bvh/` (source), copy in `plugins/animation/data/vendor/three-mesh-bvh/`                                                                     |
| flubber                         | 0.4.2   | MIT     | 2017 Noah Veltman           | `plugins/animation/data/vendor/flubber/`                                                                                                                          |
| meshoptimizer simplifier (WASM) | 1.1     | MIT     | 2016-2026 Arseny Kapoulkine | inside three.js: `addons/libs/meshopt_simplifier.module.js` in each three folder                                                                                  |

Notes:

- three.js is vendored as published on npm (`https://registry.npmjs.org/three/-/three-0.187.0.tgz`): the core ES modules and the example addons the stage and blockout pages import. The addons are under `addons/`, mirroring `examples/jsm`. The licence text is `LICENSE` in each three folder.
- The meshoptimizer file carries its own header ("part of meshoptimizer library and is distributed under the terms of MIT License"). It has no separate licence file, so the licence is the one named in that header.
- The copies under `plugins/*/data/` are made by `tools/sync_contracts.py` from `contracts/`, because an installed plugin cannot read outside its own folder.
- flubber and three-mesh-bvh are vendored as their packages' ES or UMD builds, unmodified.

## Fonts

`plugins/ffmpeg-render/data/fonts/` holds 54 TrueType files in 31 families, all under the SIL Open Font License 1.1. Each licence text is in `plugins/ffmpeg-render/data/font_licenses/<family>-OFL.txt` (30 files, since Tektur Condensed shares the Tektur text). The files come from `github.com/google/fonts` at commit `c30b221beb0c1da59d563feb91ec8656a1fa972a`. Per-face source path, sha256, and modification flags are in `plugins/ffmpeg-render/data/font_roster.json`. Some faces are instanced from a variable font and subset, and the families marked RFN carry a Reserved Font Name.

- Alumni Sans
- Amatic SC
- Bad Script
- Caveat
- Dela Gothic One
- Exo 2
- Golos Text
- Inter
- Jost
- Lobster (RFN)
- Manrope
- Marck Script (RFN)
- Montserrat
- Neucha
- Nunito
- Onest
- Oswald
- PT Sans (RFN)
- PT Serif (RFN)
- Pacifico
- Pangolin
- Play (RFN)
- Press Start 2P (RFN)
- Roboto Condensed
- Rubik
- Rubik Mono One
- Russo One (RFN)
- Tektur
- Tektur Condensed
- Unbounded
- Yanone Kaffeesatz

## Models fetched at run time

No model weights are shipped. `contracts/weights/weights.json` is the source record, copied into `plugins/animation/data/`, `plugins/davinci-resolve/data/` and `plugins/ffmpeg-render/data/` as `weights.json`. Each file is downloaded on first use (or by a `doctor weights --fetch` command) into a per-user cache and kept only when its size and sha256 match. The licence column is what the record states.

| Model                   | Used for                         | Licence recorded                                                                                                        |
| ----------------------- | -------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| whisper-large-v3-turbo  | speech to words (faster-whisper) | MIT                                                                                                                     |
| htdemucs                | vocal separation                 | unclear: the model card names none, and the Demucs code is MIT while its maintainer calls the weights licence not clear |
| beat-this-final0        | beat and bar detection           | MIT                                                                                                                     |
| yunet-2023mar           | face detection at cuts           | MIT                                                                                                                     |
| spkrec-ecapa-voxceleb   | voice-identity check             | Apache-2.0                                                                                                              |
| depth-anything-v2-small | depth of painted panels          | Apache-2.0 (the larger variants are CC BY-NC 4.0 and are not pinned)                                                    |
| moge-2-vitl-normal      | stage camera estimate            | MIT (DINOv2 parts Apache-2.0)                                                                                           |

`htdemucs` is the one weight whose licence is recorded as unclear. Check it before using its output commercially.

`plugins/fal-media/data/ml.json` records the weights that falkit's local measures fetch the same way: YuNet (MIT), AuraFace, the MediaPipe Face Landmarker, YAMNet and the SpeechBrain ECAPA files (all Apache-2.0). It also records the licences of the Python packages those measures import (NumPy, OpenCV, MediaPipe, torch, torchaudio and others). The user installs the packages, and none is shipped.

Generative models on fal.ai (image, video, speech, music, 3D) run on fal's servers through its MCP server. Nothing of them is shipped or downloaded, and their terms are fal's and each model owner's.

Rhubarb Lip Sync, which the `animation` plugin can call for lip-sync, is not shipped. The user installs it separately.

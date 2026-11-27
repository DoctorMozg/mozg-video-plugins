# Set pieces for a three.js stage

Provenance: read on 2026-11-22. Input fields, ranges and defaults come from the plugin's pinned schemas (`<plugin>/data/schemas/`, fetched from fal's OpenAPI on 2026-11-22; `falkit schema ENDPOINT` prints them). Behaviour of each model comes from fal's model pages (llms.txt), Tencent's Hunyuan3D API and preprocessors, the TRELLIS.2 repository and its preprocessing code, docs.meshy.ai (image-to-3d, prompting, AI texturing), developers.tripo3d.ai, fal's Hunyuan v3 prompt guide and the SAM 3D paper (arXiv 2511.16624), all read on 2026-11-22. Loader facts are from the source of three.js r187's GLTFLoader. Measured: a Hunyuan 3.1 Pro set piece at its defaults, and one bake-off of a papercraft prop through three endpoints, read by the GLB inspection that `falkit fetch` runs and judged on the stage (n=1 prop, 2026-11-22). Everything else is UNTESTED through the plugin.

<!-- toc:start -->

## Contents

- The route
- The source image
- Words: source-image prompts and texture prompts
- Which endpoint for which job
- Sizes for a stage
- What fetch reports, and the fix
- Placing it on the stage
- What goes wrong, and the fix
- Not covered

<!-- toc:end -->

## The route

A set piece is one prop or building for a stage of the animation plugin's `animkit stage`, made as a GLB:

```
style frame ──► source image (Nano Banana edit) ──► image-to-3D endpoint ──► falkit fetch ──► stage
                one object, flat light, white        face cap, PBR by look     inspection notes   height, yaw
```

- The source image decides most of the result: every model reconstructs what it sees, and a shadow, a second object or a word in the picture becomes geometry or texture.
- Only image-to-3D endpoints are priced here. A text-to-3D endpoint is denied by the guard (`unknown_endpoint`), so words steer the source image, Meshy's `texture_prompt` and SAM 3D's `prompt`.
- A stage takes the GLB as a `kind: mesh` object with `file`, `height` in metres and a numeric `faces` (yaw in degrees); the stage scales it to `height` and stands its base on the floor.

## The source image

Made with `google/nano-banana-2.1/edit` or `fal-ai/nano-banana-pro/edit`, the style frame in `image_urls`, square (`aspect_ratio` `1:1`), at least `1K` (TRELLIS.2 works at 1024 px on the long side; every model takes 512 px or more).

Template (synthesised from the vendor rules below, not tested as a whole):

> Using the reference style frame, render the [prop] alone, centred, filling about 70% of a square frame, three-quarter front view from slightly above, orthographic, flat even studio light, no cast shadows, plain white background, no text or labels, no base or ground, same colours and materials as the reference.

| Rule                                                            | Why                                                                                                                                                           |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| One object, whole, unoccluded, filling more than half the frame | Several objects merge into one mesh; a cut-off part is guessed                                                                                                |
| Three-quarter or front view, near orthographic (a long lens)    | Wide-lens distortion is built into the shape; no study says which of the two gives better backs                                                               |
| Flat, even, shadowless light                                    | Shadows and highlights are baked into the texture as dark or bright patches                                                                                   |
| Plain white background, or clean alpha with hard edges          | TRELLIS.2 crops to alpha above 0.8 with no margin and premultiplies onto black; Hunyuan composites onto white with a border; a feathered edge leaves a fringe |
| No text, labels or logos                                        | Lettering on unseen sides comes back as pseudo-letters                                                                                                        |
| No base, plinth, ground or ground shadow                        | "flat base" and a drawn floor add a slab under the prop                                                                                                       |
| Thick parts over thin ones                                      | Thin parts break or vanish (SAM 3D works on a 64³ grid)                                                                                                       |

The picture is looked at before it goes to a mesh call, as any plate is (`references/plates.md`): a second object, a shadow or a crop is fixed by an edit, not left to the mesh model.

### Extra views

- Only Hunyuan 3.1 Pro takes views on its image endpoint: `back_image_url`, `left_image_url`, `right_image_url`, `top_image_url`, `bottom_image_url`, `left_front_image_url`, `right_front_image_url` (the last two at 45°), each billed together as multi-view.
- A generated view is a guess. Make the front first, derive each view from it by an edit that names the camera ("the same lantern seen from directly behind"), and add only the sides the front cannot show, such as a back that differs from the front.
- Meshy's multi-image endpoint (`meshy/v7.1/multi-image-to-3d`) takes 1 to 4 pictures in `image_urls`.

## Words: source-image prompts and texture prompts

The vendors agree on one order (Meshy's prompting guide, fal's Hunyuan v3 guide, Tripo's developer docs):

```
<object>, <shape and proportions>, <one or two named materials with colours>, <one style>, <constraints>
```

- The object comes first; the first words weigh most.
- Physical materials steer texture ("matte painted wood", "brushed brass"); empty adjectives ("beautiful", "detailed") do nothing. One dominant material, two at most.
- About six details at most; past that the result drifts (Meshy tutorial, 2026-07-15).
- No lighting or camera words in a texture prompt: light belongs to the stage. In the source-image prompt, "flat even light" and "orthographic" are constraints on the picture, not on the mesh.
- Exclusions go into the text ("no base, no ground, no text, single object, no floating parts"): no priced image endpoint takes a negative prompt.
- `texture_prompt` on `meshy/t2.5/image-to-3d` holds at most 800 characters and wins over `texture_image_url` when both are set. `texture_model` `meshy-n1` takes neither a texture prompt nor `enable_pbr`.
- SAM 3D's `prompt` is the label of the object to cut out ("lamp"), and its default is `"car"`: set it on every call.

### Templates by look

The style words "papercraft", "clay" and "miniature" carrying into a texture are UNTESTED: no vendor shows them. The safer route is clean colour without baked light, with the look made by the stage.

| Look                  | Source-image or texture words                                                                                                                                                  | Flags                                         |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------- |
| Miniature, papercraft | `a small wooden lantern, boxy body with a peaked roof, matte painted wood in muted teal and cream, stylized low-poly, clean edges, single object, no base, no ground, no text` | PBR off; Tripo `delight` on                   |
| Realistic             | `an antique brass oil lamp, round reservoir with a tall glass chimney, brushed brass with light patina and clear glass, realistic, single object, no base, no ground`          | PBR on; Tripo `delight` on                    |
| Toon                  | `a cartoon mailbox, exaggerated rounded proportions, smooth red painted metal, cel-shaded flat shading style, minimal geometry, single object, no base`                        | PBR off; the cel shading comes from the stage |

## Which endpoint for which job

`falkit estimate --endpoint ENDPOINT --input 'JSON'` prices every call; no price is copied here. ### Bake-off of 2026-11-22

One papercraft lantern (one Nano Banana 2.1 source image on white) went through three endpoints with a 50k cap. Each GLB was drawn on a `miniature` stage at one camera, `faces` set so each matched the source view. The stage-judge compared each pair against the source with the sides swapped, and no pick followed the side.

| Endpoint and inputs                                                            | Expected cost | File                             | Pairs won                                     |
| ------------------------------------------------------------------------------ | ------------- | -------------------------------- | --------------------------------------------- |
| `fal-ai/hunyuan-3d/v3.1/pro/image-to-3d`, `face_count` 50000, no PBR           | $0.525        | 50,000 triangles, one 4096² PNG  | 2 of 2: colour, look and faults               |
| `fal-ai/trellis-2`, `resolution` 1024, `decimation_target` 50000, 2048 texture | $0.30         | 48,250 triangles, two 2048² WebP | 1 of 2: beat Tripo P2 on colour, look, faults |
| `tripo3d/p2/image-to-3d`, `face_limit` 50000, `delight` on, no PBR             | $1.10         | 47,023 triangles, one 2048² JPEG | 0 of 2: yellowed cream, warped walls          |

- For the `miniature` look, Hunyuan 3.1 Pro with `face_count` near 50k is the default, and TRELLIS.2 at 1024 the cheaper second (n=1 prop, one judge per pair, 2026-11-22). Costs are `falkit estimate` figures of that day.
- For `realistic` and `toon`, and for any prop that is not boxy and flat-coloured, the choice is UNTESTED.
- Layout, camera and light tied in every pair, as they should for one framing; the vote rested on colour, finish and faults.

| Job                                           | Endpoint                                   | Inputs that matter for a stage                                                                                                                                                                                                   |
| --------------------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A stylised prop, open shapes, thin parts      | `fal-ai/trellis-2`                         | `resolution` 512, 1024 (default), 1536; `decimation_target` (vertices, 5k to 2M, default 500k; 20k to 50k for a stage); `texture_size` 1024, 2048 (default), 4096; `remesh` (default on); always PBR, WebP textures, a unit cube |
| A cheap first draft                           | `fal-ai/hunyuan-3d/v3.1/rapid/image-to-3d` | `enable_pbr`, `enable_geometry`; no face count and no views                                                                                                                                                                      |
| A detailed prop with known sides              | `fal-ai/hunyuan-3d/v3.1/pro/image-to-3d`   | `face_count` 40k to 1.5M (default 500k, so always set it); the seven view fields; `enable_pbr`; `generate_type` `Normal` or `Geometry`                                                                                           |
| A light mesh in separate parts                | `meshy/t2.5/image-to-3d`                   | `target_polycount` 100 to 30k (default 15k); `should_texture`; `enable_pbr`; `texture_prompt`; failed calls are not billed                                                                                                       |
| Baked light removed, real-world size          | `tripo3d/p2/image-to-3d`                   | `delight` (default on); `face_limit` 48 to 50k; `auto_size` (metres); `texture_quality`                                                                                                                                          |
| A fast textured mesh with a face cap          | `tripo3d/h3.1/image-to-3d`                 | `face_limit` 1k to 2M; `geometry_quality` and `texture_quality` `standard` or `detailed`; `auto_size`; no delight field                                                                                                          |
| Objects cut out of a photo, with their layout | `fal-ai/sam-3/3d-objects`                  | `prompt` (the label), `mask_urls`, `box_prompts`, `point_prompts`; `export_textured_glb` (default off gives vertex colours); per-object GLBs and a placement in `metadata`                                                       |
| The camera of a reference picture             | `fal-ai/moge-3`                            | the fallback of `animkit stage camera` when its local model is missing: `fov_y` and normalised intrinsics for `--intrinsics`                                                                                                     |

- Leave `quad` off: a quad request on Tripo may return FBX in place of GLB, and H3.1 bills it.
- Name every field whose default costs money or triangles: `face_count` on Hunyuan Pro, `decimation_target` on TRELLIS.2, `texture_quality` on Tripo.
- No model gives real-world scale except Tripo `auto_size` and SAM 3D's metadata; the stage's `height` sets it anyway.

## Sizes for a stage

Every pass of the stage (main, shadow, ambient occlusion, depth of field) draws the whole mesh, and every texture is uploaded whole.

- Aim for 20k to 100k triangles and textures of 1024 to 2048 px per set piece, and set them at generation time (opinion of the GLB research, 2026-11-22). A 4096² texture with mipmaps holds about 89 MB of memory, a 2048² one about 22 MB (arithmetic, not measured).
- Hunyuan's floor is 40k faces; Meshy T2.5 (15k by default) and Tripo P2 (50k at most) fit natively.
- The Hunyuan 3.1 Pro file read on 2026-11-22 had 498,836 triangles and one 4096² PNG at the defaults. With `face_count` 50000 it had exactly 50,000 and still a 4096² PNG: Hunyuan has no texture size input.

## What fetch reports, and the fix

`falkit fetch` reads each GLB it keeps and prints one summary line (triangles, images with type and size, the size of its box) and a note for each problem. The file is kept either way.

| Note                                      | Fix                                                                                                                                                                                                                                                         |
| ----------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Over 100,000 triangles                    | A new call with a cap: `face_count`, `face_limit`, `target_polycount` or `decimation_target`                                                                                                                                                                |
| An image over 2048 px                     | `texture_size` 2048 or 1024 on TRELLIS.2; elsewhere the stage carries it, at the memory cost above                                                                                                                                                          |
| No metallic factor and no metal-rough map | None needed on a stage: it reads such a material as metal 0 with roughness 0.85, since glTF's default metal 1.0 renders black without an environment                                                                                                        |
| OPAQUE with an alpha image                | TRELLIS.2 writes alpha into the texture and leaves the material OPAQUE. The note reads the channel, not its values: an all-opaque channel renders fine, but cut-out parts show solid, so the source image gets a white background with no transparent parts |
| An extension the loader cannot decode     | Draco in `extensionsUsed`, or meshopt or basisu in `extensionsRequired`, makes the stage's loader throw: ask for an uncompressed GLB                                                                                                                        |
| An image that could not be read           | An external file or an unknown type: the GLB is not self-contained, so it is made again                                                                                                                                                                     |

## Placing it on the stage

- The front of a generated mesh is not documented by any vendor: render the stage once, then set `faces` (degrees) until the prop faces the camera as in the reference. In the bake-off, TRELLIS.2 and Hunyuan shared a front and Tripo P2's sat a quarter turn from theirs (`faces` 80 against -10 for one view), so each vendor gets its own `faces`.
- The fetch summary gives the size of the box in the file's units; the stage scales by `height`, so the other two sides follow the model's proportions.
- glTF is +Y up with metres; Hunyuan turns its mesh upright on its node, which the box in the summary already includes.
- SAM 3D's per-object placement recreates the layout of the photo it came from, not of the style frame.

## What goes wrong, and the fix

| Failure                                             | Fix                                                                                          |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| A flat or mirrored back                             | A view of the back on Hunyuan 3.1 Pro, or a three-quarter source image                       |
| Shadows or highlights painted into the texture      | Flat light in the source image; Tripo P2 `delight`; PBR off for the miniature and toon looks |
| Two objects fused into one mesh                     | One object per source image, cut apart by an edit first                                      |
| A slab or plinth under the prop                     | "no base, no ground" in the words; no floor in the picture                                   |
| Floating bits, a missing bottom (SAM 3D)            | A cleaner mask or box prompt; an object less than half hidden and turned less than 45° away  |
| Metal on cloth from TRELLIS.2 at 1024 on some seeds | A new `seed`, or `resolution` 512                                                            |
| A noisy TRELLIS.2 surface                           | Its shape `guidance_rescale` raised; a high texture guidance oversaturates                   |
| Holes or broken parts                               | A higher face count, or thicker parts in the source image                                    |
| Pseudo-letters on the back                          | No text in the source image                                                                  |

## Not covered

- Which model suits each look has one measurement, the bake-off above (n=1, `miniature`); no independent benchmark covers stylised input, vendor rankings disagree and the SAM 3D paper's figures are self-reported. Hunyuan 3.1 Rapid, Tripo H3.1, Meshy T2.5 and SAM 3D have not been run through the plugin.
- Whether "papercraft", "clay" or "miniature" in a prompt carries into the texture, and whether a three-quarter source gives better backs than a front one, are UNTESTED.
- Rodin, Meshy v7.1 single-image, the Hunyuan text-to-3D endpoint and Tripo text-to-3D are not priced, so the guard denies them.
- Rigging and animation of a set piece (`fal-ai/meshy/rigging`) belong to characters, which the stage draws as cards.

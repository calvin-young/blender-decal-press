# Proposal: procedural textures, starting with camo

Status: **proposal** (2026-12-03). Nothing here is decided or built.
Tracked in [#26](https://github.com/calvin-young/blender-decal-press/issues/26).

**Request (owner, 2026-12-03):** "procedural materials generated using Blender's node based system
... don't rely on UV maps ... fully continuous, seamless ... to be printed they have to be baked.
... a camo texture generator, drag some sliders and tweak some settings in a simple UI ... applied
to any arbitrary mesh (Suzanne is a good demo) ... once you're ready to put some decals on top or
export, generate a UV map and bake the texture. This is something I do a lot by hand."

**Short answer:** nothing found does the whole job (a print-scale camo generator plus one-click UV
and bake). Paid camo materials and bake add-ons each cover half. Proposed: a small **separate
add-on** (a name to choose) with one camo node group in mm, a short panel, and a *Bake for Print*
button that makes a UV map and bakes at a print texel density. The baked part is an ordinary
textured part, so Decal Press layers decals on it and flattens it as it already does. Measured
here: an emission bake of a 106 mm Suzanne takes 2 s at 2048 px and 7 s at 4096 px on 8 threads.

## Existing solutions looked at

**Camo generators and materials**

| What | Link | Maintained | License, price | How close | Missing |
|---|---|---|---|---|---|
| KamuflaŽa | [Superhive](https://superhivemarket.com/products/kamuflaza) | Blender 3.6 and 4.2 LTS | paid, asset library | 30 procedural camo materials, many variations, Cycles and EEVEE | Not tested on 5.2; scale in scene units, not checked as mm; no bake or UV step |
| Perfect Camo | [Superhive](https://superhivemarket.com/products/perfect-camo---cycles-and-eevee-camo-material) | not checked | paid | Camo material, several pattern types | Same: a material, no print workflow |
| Procedural Camo Canvas Shader | [Blender Market](https://blendermarket.com/products/pro-camo) | not checked | paid, one .blend | Presets (guerrilla, tiger stripe), Cycles | Fabric look, no bake |
| Blender Procedural Materials: Camouflage PBR Fabric | [Superhive](https://superhivemarket.com/products/blender-procedural-materials_camouflage_pbr-fabric) | not checked | paid | Procedural, seed parameter | Fabric PBR, not an add-on |
| Browser and code generators (ecsplendid/CAMO, camogen) | [CAMO](https://github.com/ecsplendid/CAMO), [camogen-php](https://github.com/gammalogic/camogen-php) | small projects | open source | 2D pattern recipes (woodland, digital) to borrow ideas from | 2D images, not 3D-continuous |

**Bake tools**

| What | Link | License, price | How close | Missing |
|---|---|---|---|---|
| Blender's own Cycles Bake (Emit) | built in | GPL, free | Bakes any node tree to an image through a UV map | Many manual steps: UV map, image, active node, margin, samples, then rewire the material |
| Texture Baker (Rekanyx) | [Superhive](https://superhivemarket.com/products/texture-baker) | GPL, also free on Gumroad; Blender 4.2 to 5.2 | Any material, procedural included, to image textures | General PBR baking; no print texel density, no grayscale target |
| Bake Wrangler | [Blender Market](https://blendermarket.com/products/bake-wrangler) | GPL, $15 to $40 | Node-based bake pipelines | Powerful but heavy for a one-button job |
| SimpleBake | [Blender Market](https://blendermarket.com/products/simplebake---simple-pbr-and-other-baking-in-blender-2) | GPL, paid (seen at $20 on sale) | Popular PBR baker | Listing shows up to Blender 4.0 |
| Sanctus Bake | [Superhive](https://superhivemarket.com/products/sanctus-bake) | GPL, free | Bakes a node's output socket to a texture | Same gap |
| Attribute Baker | [extensions.blender.org](https://extensions.blender.org/add-ons/attribute-baker/) | GPL, free, Blender 5.0+ | Bakes Geometry Nodes attributes to images | Attributes, not shader output |
| Node Wrangler | bundled with Blender | GPL | Texture setups, previews | Not a generator, no bake |

**What's missing everywhere:** pattern scale in mm on the part, grayscale tones for Dual Tone,
and "make UVs + bake at the printer's resolution + rewire" as one step. A hand workflow of
KamuflaŽa (or a home-made node group) plus Texture Baker gets most of the way today, which is
worth trying before building.

## Separate add-on or inside Decal Press

| | Separate add-on (proposed) | Inside Decal Press |
|---|---|---|
| Scope | Decal Press is "not a texture painter" (VISION); patterns are a different job | One install; the bake-then-decal hand-off in one panel |
| Panel | Its own sub-panel in the Material tab | Decal Press's panel is already long |
| Releases | Ships and changes on its own | Tied to Decal Press builds |
| Useful without decals | Yes (patterned parts with no label) | Only with Decal Press installed |
| Integration | Through ordinary data: a baked image texture in Base Color, which Decal Press and Flatten already read | Direct calls |

Either works; the owner's call.

## The node group

- **Coordinates:** Object coordinates. Since 1 unit is 1 mm, the pattern scale is physical, and the
  pattern moves with the part when it is packed (World coordinates would make it slide). Object
  coordinates follow the object's scale, so the group divides by `scale` read through an
  Attribute node of type Object. That keeps the size right on an unapplied scale.
- **3D noise**, so it's continuous across every face and seam: no UVs while editing.
- **Inputs:** Pattern (Woodland blobs: layered thresholded noise; Digital: coordinates snapped to a
  mm grid; Stripes: noise stretched along an axis), Feature Size (mm), Seed, Tones (2 to 5),
  a gray value per tone, Edge Sharpness, Distortion (domain warp).
- **Grayscale presets for Dual Tone:** tones as evenly spaced grays from white to black (e.g. 3
  tones: 0%, 50%, 100% black), which the printer halftones. Which gray steps stay distinct in
  print is for a test print.
- Output into Base Color, so it renders in EEVEE and Cycles like any material.

## UV map and bake

- **UV map:** a new map ("Pattern") from Smart UV Project (0.02 s on the test Suzanne) with an
  island margin; the part's other maps are left alone. Lightmap Pack wastes more space.
- **Texel density:** a pattern edge doesn't need text resolution. 48 px/mm (D-009) over a whole part
  is impossible: the 106 mm test Suzanne would need about 9000 px a side. One texel per printhead dot is
  about 24 px/mm and 12 px/mm already gives 0.08 mm texels, about the ink bleed. Proposed default
  12 px/mm, with 24 as an option.
- **Measured on the workstation** (Blender 5.2.3, Cycles CPU, 1 sample, emission bake, 8 px margin,
  Suzanne scaled to 106 x 76 x 64 mm, 7,872 faces, 17,100 mm², 49% of the UV square used):

| Image | Texel density | 8 threads | All 104 threads |
|---|---|---|---|
| 2048 px | ~11 px/mm | 1.8 s | 1.5 s |
| 4096 px | ~22 px/mm | 6.7 s | 5.6 s |

  The owner's laptop is about 3x slower (AGENTS.md), so about 20 s at 4096 px. A few samples
  (4 to 16) smooth the tone edges at a proportional cost.
- **Margin:** 8 to 16 px extend, so bilinear sampling never reaches past an island edge.
- **After baking:** the material becomes an Image Texture through the Pattern map into Base Color
  (the render UV map set to Pattern). The procedural material is kept (not deleted) so *Edit
  Pattern* can go back to it and re-bake.

## Decals on top

- A baked part is a textured base. Decal Press already layers decals over whatever feeds Base
  Color (`layered_copy` links it into the Mix node's A input), and Flatten already handles "a
  texture alone plus decals" (D-016), enlarging the image where a decal needs more resolution.
- The bake uses one UV map, so the part still has room for decals ([uv-map-limit.md](uv-map-limit.md)).
- Text and QR codes on a patterned base want an opaque backing box (VISION 0.8; the
  [QR proposal](qr-and-instanced-labels.md) always uses one).

## Keeping it live until export (the reverse)

- In Blender, decals can already layer over a live procedural base: it renders fine.
- But Flatten and the 3MF exporter refuse procedural nodes today (D-016: the part keeps its layers
  and warns), and every reader needs a texture.
- To stay live until export, Flatten (both copies, `flatten.py`) would have to bake the procedural
  base on a copy during export: a Cycles bake inside the export, seconds per part, with a UV map
  made on the copy. Possible, but slower exports and a Cycles dependency in the exporter. Proposed
  for later, after the explicit button proves the workflow.

## Recommendation (proposed)

**First slice:** a small add-on with (1) one camo node group (Woodland and Digital patterns, mm
Feature Size, Seed, 2 to 5 gray tones, Sharpness, Distortion) applied to the selected objects from
a short Material-tab panel; (2) *Bake for Print*: Smart UV Project into a new map, 12 px/mm
(24 optional), Cycles emission bake with margin, rewire to the baked image, keep the procedural
material for *Edit Pattern*; (3) a demo on Suzanne. Before building, try the hand workflow once
(an existing material + Texture Baker, free) to confirm what actually saves time.

Later: more patterns, a live-until-export bake in Flatten, and presets checked on a print.

## Tally

**Requested:** a search for existing tools (extensions platform, Superhive/Blender Market,
Gumroad, GitHub; camo generators, procedural packs, bake add-ons, Blender's own nodes and Node
Wrangler) with license, price and maintenance; then a proposal: separate add-on vs. inside Decal
Press; node group design (object coordinates in mm; seed, scale, tones, sharpness, distortion;
grayscale presets for Dual Tone); UV generation and texel density; baking (Cycles emission,
resolution, margin, laptop time); baked textures as the base for decals; keeping the procedural
material live until export; a first slice.

**Assumed:**
- A separate add-on as the proposal (the owner may prefer it inside Decal Press).
- 12 px/mm as the default pattern density; Smart UV Project over Lightmap Pack.
- Object coordinates corrected for object scale; Woodland and Digital as the first two patterns.
- Laptop time from AGENTS.md's "about 3x slower", not measured.
- Paid products' details from their listings only; none was bought or installed.

**Questions not asked:**
- Which camo looks does the owner make by hand most (woodland, digital, tiger stripe, others)?
- What does his hand workflow look like today (which UV method, resolution, bake settings)?
- Separate add-on or inside Decal Press, and a name?
- Should the bake replace the material on the object, or bake into a copy for export only?
- Patterns beyond camo soon (wood grain, carbon fiber, noise)? It changes how general the group is.

**Follow-ups:**
- A Dual Tone test print of gray steps to set the presets.
- Live-until-export baking inside `flatten.py` (both copies).
- Try the hand workflow with Texture Baker before building.

# Proposal: living with Blender's 8 UV map limit

Status: **proposal** (2026-12-03). Step 1 ("now") is built (Unreleased, D-023); step 2 (option C) is [#29](https://github.com/calvin-young/blender-decal-press/issues/29). Issue
[#23](https://github.com/calvin-young/blender-decal-press/issues/23) is the bug that prompted it.

**Question (owner, 2026-12-03):** explain the 8 UV map limit accurately, what users hit, and the
ways around it (flatten as you go, an "erase" decal, sharing UV maps, packing decals into one
image, projecting in the shader).

**Short answer:** the limit is real for `mesh.uv_layers.new()` and Blender's UI, but each decal
doesn't actually need a map of its own. A UV map only matters on the faces whose material reads
it, so **decals on different faces can share one map**. Only decals stacked on the *same* faces
need separate maps. Recommended: (1) now, warn before the limit and offer to flatten (#23);
(2) next, give a new decal a map that no decal on *its* faces uses. The limit then applies to
stacking depth (7 decals on the same face), not to the number of decals on a part.

## What the limit is (checked on Blender 5.2.3, 2026-12-03)

A script on a plane in `blender -b --factory-startup`:

| Test | Result |
|---|---|
| `mesh.uv_layers.new()` for maps 2 to 8 | works |
| `mesh.uv_layers.new()` for a 9th and later | **returns `None`, no exception, no map**. Silent. |
| `mesh.attributes.new(name, "FLOAT2", "CORNER")` for a 9th to 24th map | works; each one also shows in `mesh.uv_layers` (13 listed with 13 made) |
| A UV Map node or Attribute node reading the 13th map, one per material | renders correctly in Cycles and EEVEE |
| Edit Mode round trip with 15 maps; `bm.loops.layers.uv.new()` with 15 maps | kept; the bmesh layer is added |
| **One material** reading N maps (UV Map nodes into a math chain) | Cycles: all of them. EEVEE: the 9th and later read **0** (no warning); about 15 and more stop the render with "Material ... uses too many attributes" |

So "8" is two things: the legacy cap in `uv_layers.new()` and the UV Maps list's + button, and
EEVEE's practical cap of about 8 UV reads **per material**. The mesh itself can hold more
float2 corner attributes, and Cycles reads them. Getting past 8 through `attributes.new` goes
around a limit Blender still enforces in its own API and UI, though, and some code may assume 8
or fewer. The 3MF fork's importer, for example, makes its layer maps with `uv_layers.new`
(`import_3mf/scene.py`), which would fail silently past 8.

## Why each decal has its own UV map today

- A decal is an image laid on its faces through a UV Map node in the layered material
  (AGENTS.md conventions; the 3MF exporter's `layers.py` recognizes that pattern).
- D-010: a new decal gets a map **no material on the object reads** (`_free_layer_uv`). That fixed
  "a decal over part of another moves the first one" (#2), where two decals on the same faces
  wrote the same map.
- That rule is stricter than it needs to be: two decals on disjoint faces never read each other's
  UVs, because each face shows only its own slot's material.

## What users hit (#23)

- Add Decal and Place Decal refuse with "already has 8 UV maps" when `_free_layer_uv` needs a 9th
  name (the check exists). The part's own map counts, so a typical part fits **7 decals**.
- Paths that skip the check (`refit` when a map has gone missing, e.g. after an import or a manual
  edit) call `uv_layers.new()`, get `None` silently, then fail with "UVMap Layer N not found".
- The demo reel saw "ghosted copies of earlier decals". Likely cause (inferred, not confirmed):
  a UV Map node naming a map that doesn't exist falls back to the default UV map, so the image is
  drawn with another decal's UVs.
- Overlapping decals stack in one material copy, so EEVEE's per-material cap means about **8
  stacked decals** on one face before the viewport shows the deepest ones wrong, whatever the map
  count.

## Options

| Option | What it is | Gains | Breaks or costs |
|---|---|---|---|
| **A. Guidance + Flatten** | Panel shows "UV maps: 6 of 8"; at the limit, Add/Place offers *Flatten older decals* instead of a dead end | Small; Flatten exists (D-016) | Flattened decals are no longer editable (undo only); a flattened part is a textured base, which later decals layer on fine |
| **B. Erase decal** | A decal whose image is an opaque box in the base color (a *Backing* option on any decal: `background_color` already exists for Replace) | Lets you cover baked text on a flattened part and put new text over it, in one decal | Works cleanly only on a plain-colored base; on a patterned base the box shows. The old text is still in the texture underneath |
| **C. Share maps across disjoint faces** | `_free_layer_uv` picks a map no decal **on the new decal's faces** uses | No UI; limit becomes stacking depth (7), which EEVEE caps near anyway; every decal still moves, sizes and refits alone (each writes only its own faces' loops) | When a decal's faces change (Refit, Exact Faces re-selected, #12 On Surface re-picking), it may land on faces of a decal sharing its map, so it must move to a free map then. Remove can drop a map only when no decal still reads it (`_uv_maps_in_use` already does that). 3MF: each layer's UVs are written per triangle from its material's map, so sharing is invisible in the file; `adopt_imported` takes whatever map the importer made. Needs tests for each of these |
| **D. More than 8 via `attributes.new`** | Make decal maps as FLOAT2 corner attributes | Proven to render (above) | Goes around Blender's own cap; EEVEE still caps reads per material; importers and other add-ons may use `uv_layers.new`; a future Blender may enforce it. Experiment only |
| **E. Atlas: several decals in one image + map** | Pack decals into one image with one map | Fewest maps and images | Every edit repacks the atlas and rewrites other decals' pixels and UVs; overlapping decals on one face still need layers; the round trip (`dp:decals` matches one image per decal by pixel hash, D-015) would need sub-image records. Flatten already makes an atlas at the end, which is the right time for it |
| **F. Project in the shader** | Texture Coordinate (Object) → per-decal Mapping (the placed frame: centre, u, normal, size) → Image (CLIP); no UV map | No map limit; it matches Place Decal's stored frame (D-017); a moved decal is one matrix change | Every 3MF, OBJ and printer program needs UVs, so **everything must bake at export** (Flatten would compute UVs from the frame; Keep Layers export becomes impossible, and with it the editable round trip of D-015); Solid-mode drawing (D-012) and Bucket Builder's checks would compute it too; a projection reaches through thin walls unless the faces' material assignment limits it (it does today). A large rewrite of how decals are stored |

## Recommendation (proposed)

1. **Now (#23):** a clear count in the decal list ("UV maps 6 / 8") with a note at 7; at the limit,
   Add and Place offer *Flatten Decals* (or flattening all but the selected decal) instead of only
   refusing; `refit` never calls `uv_layers.new()` blindly (check the result, report clearly).
2. **Next: option C.** It removes the limit for the common case (labels spread over a part)
   with no change in the UI or the file format, and keeps the 3MF round trip.
3. **Option B as a small extra:** a *Backing* checkbox (opaque box in the base color) on text
   decals. Also useful on its own for legibility on patterned bases (VISION 0.8's "backing box").
4. **Not now:** D (fragile), E (Flatten already does it at the right moment), F (revisit only if
   #12's On Surface mode makes UVs the bottleneck; it changes the export story).

## Tally

**Requested:** an accurate explanation of the limit, verified by script in Blender 5.2; why each
decal has its own map; what users hit; trade-offs of flatten-as-you-go with UI guidance, an
erase decal, shared maps, a shared image + UV, shader projection with a bake at export; a
recommendation.

**Assumed:**
- That the "ghosted copies" in #23 come from a UV Map node falling back to the default map
  (inferred, not reproduced).
- That decals stacked more than 7 deep on one face are rare on real parts.
- That an erase box in the base color is enough on plain parts (most parts, per VISION).
- The order (guidance first, then C) and that D, E and F wait.

**Questions not asked:**
- How many decals per part does the owner expect on real work: 2 or 3 labels, or dozens of
  stickers as in the demo reel?
- Should Flatten offered at the limit flatten everything, or all but the newest decals?
- Is losing editability of flattened decals acceptable, or is an "unflatten" (keeping the decal
  records with the flattened image) wanted?

**Follow-ups:**
- The 3MF fork's importer uses `uv_layers.new()` for layer maps: a 3MF with more than 8 layers
  per part would lose layers silently. Check and report in the fork.
- `flatten.py` adds its map after removing the decal maps, so it only fails if the part's own maps
  already fill 8; worth a clear message too (change both copies).
- EEVEE's per-material cap: warn when more than 8 decals stack on one face.

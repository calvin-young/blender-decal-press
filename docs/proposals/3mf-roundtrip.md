# Proposal: editable decals after a 3MF round trip

Status: accepted by the owner and built in 0.6.0 (2026-11-30); what was built and where it
differs from this proposal is in [DECISIONS D-015](../DECISIONS.md).

**Question (owner, 2026-11-30):** a part labelled with Decal Press, exported with the blender-3mf-io
fork and imported again, comes back with its decals as plain texture layers. Can the 3MF carry
enough to make them editable again, without a hack?

**Short answer:** yes. Write each part's decal settings as one JSON entry in that part's
`<object>` metadata, in Decal Press's own namespace, and match each entry back to its imported
texture by a hash of the image. The fork already carries namespaced object metadata through
import and export, so the 3MF side needs little or no new code. Other programs drop it; then
the decal stays a correct, printable texture layer, just not editable.

## What a decal is today, and what survives export

| Part of a decal | Where it lives | After export + import with the fork |
|---|---|---|
| Pixels | packed Image | kept: `<texture2d>` PNG, re-imported as an Image (tagged `3mf_path`) |
| Faces it's on, UVs | layered material per face, own UV map | kept: `<multiproperties>` re-imported as Mix nodes (factor = alpha), UV map `UVMap Layer N` |
| Base material | Mix node's A input, `BASE_KEY` on the material | colour kept as layer 0; the custom property is lost |
| Settings: kind, mode, text, colours, font, margin, key colour, fit, offset, angle, scale, size mode, letter height, quarter turns, `fit_rect`, `canvas`, sizes, `uv_map` | `Image.decal_press` (a PropertyGroup) | **lost**: 3MF has nowhere obvious for them, and the exporter doesn't look |
| Image decals' source picture (before keying) | a separate Image | **lost**: only the composited decal is written |

**Minimum to rebuild an editable decal:** the settings above (about 25 small values, under 1 kB
of JSON for a text decal), which Image they belong to, and for image decals the source picture.
Faces and UVs come back from the geometry; the base material can be read from the Mix node.
`font_path` is a local path, so it should travel as a font name with the bundled font as fallback.

## What 3MF offers

- **Namespaced metadata on an object** (`<metadatagroup><metadata name="dp:decals" preserve="1">`,
  with `xmlns:dp` on the model root). Core spec; the value is a string. The part carries its own
  data, so it survives merging part files into a build, and per-copy data stays per copy.
- **Namespaced attributes or elements** on any element, e.g. `dp:settings="..."` on `<texture2d>`.
  Allowed: consumers must ignore namespaces not listed in `requiredextensions`. Binds tightest to
  the image, but the fork would have to read and write unknown attributes on texture resources, a
  bigger and less generic change than metadata.
- **A package part** (`/Metadata/decal_press.json`) with its own relationship type. This is the
  slicers' precedent: PrusaSlicer writes `Metadata/Slic3r_PE.config` and `Slic3r_PE_model.config`,
  Orca/Bambu `Metadata/project_settings.config` and `model_settings.config` (per-object settings
  keyed by object id), plus `slic3rpe:` attributes on triangles and the model root. It works for a
  whole project file, but belongs to the package, not a part: two part files merged into one build
  collide on the path, and object ids change on every export.
- **PNG text chunks** inside the decal image itself. Survives anything that copies the texture
  bytes unchanged, but Blender doesn't write custom chunks, and any re-encoding loses it.

What the fork does now (2.7.7-fork.12 and later): object metadata becomes custom properties on the
Blender object (`{"value", "datatype", "preserve"}`), namespace URIs are recorded and written back,
and `io_mesh_3mf.api.metadata.set_metadata/get_metadata` reads and writes them from scripts.
Imported textures carry `3mf_path`; the importer already hashes texture bytes (SHA-256) to reuse
images. MustPreserve package parts are kept as text blocks and rewritten on export.

What other programs keep (fork's reader tests, 2026-11-21/26): no other program tested keeps
object metadata. Rhino and Orca keep model-level metadata with broken namespaces; Houdini, Netfabb
(Lua) and MiniMagics drop everything; MiniMagics writes no metadata at all on save. No mechanism
above survives MiniMagics, and package parts are least likely to (unknown parts are dropped first).

## Recommendation

1. **One `dp:decals` entry per part**, on the `<object>`, `xmlns:dp="urn:decal-press"`, `preserve="1"`:
   `{"version": 1, "decals": [{"image_sha256": "...", "image_name": "...", "settings": {...}}]}`.
   Settings are the PropertyGroup's values by name; unknown keys are ignored on read, so the format
   can grow (the 0.7 placement record replaces `fit_rect` later; `version` says which).
2. **Rebind by content hash** of the decoded RGBA pixels (stable through PNG re-encoding), falling
   back to `3mf_path` and then the image name. Then check the image is used by a layered material
   on that object and adopt it: restore `Image.decal_press`, set `uv_map` to the imported layer's
   UV map, set `BASE_KEY` from the Mix node's input, mark `_drawn` so nothing redraws until edited.
   An entry whose image isn't found is reported and left as metadata.
3. **Image decals' source:** write it as an extra texture only if small, otherwise rebind the decal
   as already keyed (source = the decal image, Remove Color off). Decide when building.
4. **Fork side, kept generic for upstream:** nothing is strictly needed, since Decal Press can
   write the entry with `set_metadata` before export and read it after import. To avoid stale
   entries and give add-ons the image-to-path map, add one small hook to the 3MF add-on:
   `api.register_object_data(namespace, prefix, export=fn(obj, ctx) -> dict | None,
   import_=fn(obj, value, ctx))`, called per object with the image/texture mapping in `ctx`. It says
   nothing about decals, so it can go upstream with the metadata work ("preserve namespaced add-on
   data"); Decal Press registers on enable and works without it (falls back to `set_metadata`).
5. **Strip Names & Metadata** removes `dp:decals` like any custom entry (text can identify a
   person or part). Flatten (0.6) writes no entry: the decal is gone by design.
6. **Fallback for files from other programs:** "Adopt decal" (VISION 0.9) turns a layered texture
   layer into an image decal, movable and removable but not re-typeable. Worth doing anyway.

## Tradeoffs

| | Object metadata (recommended) | Attribute on `<texture2d>` | `/Metadata/*.json` part |
|---|---|---|---|
| Fork changes | none (or the small hook) | read/write unknown attributes | already kept as text; needs a part-to-object map |
| Survives merging parts into a build | yes | yes | collides |
| Survives other programs | no (none keep object metadata) | unknown, likely no | no |
| Binding | object + hash | direct | object ids, fragile |
| Spec standing | core metadata | allowed extension namespace | OPC, slicer precedent |

**Open questions for the owner:** (a) is losing editability after MiniMagics or Netfabb acceptable,
given the decal still prints? (b) should a test cover a part file merged into a build file by
Bucket Builder? (c) worth testing whether PNG text chunks survive MiniMagics, as a second carrier?

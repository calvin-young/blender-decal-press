# Proposal: QR codes and a different label on every copy

Status: **proposal** (2026-12-03). Nothing here is decided or built. Tracked in
[#24](https://github.com/calvin-young/blender-decal-press/issues/24). Related issues:
[#13](https://github.com/calvin-young/blender-decal-press/issues/13) (API for Bucket Builder's
labeled copies), [#16](https://github.com/calvin-young/blender-decal-press/issues/16) (linked
duplicates share decals), Bucket Builder #39 (numbered copies).

**Request (owner, 2026-12-03):** "add a QR code generator and placer ... put it above the SN-001
... each instance of the part has a different SN-00X and QR code. Let's start to build out that
functionality for instancing the labels and QR codes along with parts. Please propose an
architecture."

**Short answer:**
- A **QR decal kind** with an optional caption line, so "QR above SN-001" is one decal, one image
  and one UV map. QR from a bundled pure-Python library (segno, BSD-3).
- **Tokens** in the text and the QR data: `{n}` (alias `{serial}`), `{name}`, with Python format
  specs: `SN-{n:03}` gives SN-001.
- **Copies stay linked duplicates.** The mesh, its UVs and the label's position are shared; only
  the label's *image* differs per copy, through **object-linked material slots** (a Blender
  feature: a slot can belong to the object instead of the mesh). The 3MF fork already writes such
  copies as separate meshes with their own textures, so nothing has to be made real at export.
- **First slice:** QR kind + caption + tokens + *Number Copies* on selected linked duplicates.

## Existing solutions looked at

| What | Link | Maintained | License, price | How close | Missing |
|---|---|---|---|---|---|
| Physical QR Code Generator | [Superhive](https://superhivemarket.com/products/physical-qr-code-generator) | lists Blender 4.0 to 4.5 | GPL, paid | QR as mesh from an N-panel | Geometry, not a printed texture; no serials |
| Label & QR Plate Maker | [Superhive](https://superhivemarket.com/products/label-qr-maker) | new (late Nov 2026), Blender 4.2 to 5.2 | GPL, $12 | Label plates with text + QR, batch from a list, STL per part | Separate plate meshes, not decals on the part; no linked copies |
| Local QR Code / Local Barcodes | [BlenderArtists](https://blenderartists.org/t/local-barcode-for-blender/1172794) | old (2.65+ era) | MIT, free | Adds a QR mesh | Mesh, unmaintained |
| NFC Card and Keychain Generator | [extensions.blender.org](https://extensions.blender.org/add-ons/nfc-card-keychain-generator/) | Blender 4.5+ | free (license not checked: page refused the fetch) | Puts a QR on a 3D-print surface | A card generator, not a general labeler |
| Bucket Builder's numbered copies (planned) | Bucket Builder `docs/SPEC_PACK.md` 5.4 | proposal | ours | Patterns like `SN{n:03}`, a Label Spot, raised/engraved labels; "Printed: handed to Decal Press" | Waits on this |

None puts a code on the part as a printable texture, or numbers linked copies. Building it in
Decal Press fits its job and the Bucket Builder hand-off.

**QR libraries** (pure Python, so they run in Blender's bundled Python):

| Library | License | State | Notes |
|---|---|---|---|
| [segno](https://github.com/heuer/segno) | BSD-3-Clause | 1.6.6 (2025), packaged by Debian and Arch | No dependencies; QR and Micro QR; exact version, error level and mask control; gives the module matrix. **Proposed**, bundled as a wheel through the manifest's `wheels` (Blender's extension mechanism) |
| [Nayuki qrcodegen](https://github.com/nayuki/QR-Code-generator) | MIT | stable, one ~900-line file | QR only; fallback if wheels cause trouble: vendor the one file |
| python-qrcode | BSD | maintained | Image output wants Pillow, which Blender lacks; the matrix alone works |
| [ppf-datamatrix](https://github.com/adrianschlatter/ppf.datamatrix) | MIT on PyPI, "other" on GitHub: check | 0.2 | For Data Matrix later; licence to confirm first |

All are GPL-compatible, as the extensions platform requires.

## The QR decal kind

```
+-----------------+    one decal = one image, one UV map
|  quiet zone     |    QR modules drawn as exact pixel blocks (no smoothing)
|   ##  # ###     |    background opaque white (the quiet zone must be light)
|   # ## #  #     |
|   ###  ## #     |
+-----------------+
     SN-001            caption: same font and Letter Height rules as text decals
```

- **Settings:** Data (with tokens), Module Size (mm), Error Correction (L/M/Q/H, default M),
  Caption (none / below / above, its own text with tokens). Quiet zone fixed at 4 modules (the QR
  standard).
- **Pixels:** 48 px/mm (D-009) and a module size that is a multiple of 1/48 mm, so every module is
  a whole number of pixels: 0.5 mm = 24 px. Edges stay exact.
- **Contrast:** dark modules on a light ground only; many readers refuse inverted codes. For Dual
  Tone (binary black dots on the part's white) that's black on white. The backing is always opaque
  white, so a code also reads on a dark or patterned base (camo).
- **Size** (code plus 4-module quiet zone on each side):

| Content | Version (modules) | Capacity at M | 0.4 mm modules | 0.5 mm | 0.75 mm |
|---|---|---|---|---|---|
| `SN-001` (uppercase alphanumeric) | 1 (21) | 20 alphanumeric | 11.6 mm | 14.5 mm | 21.8 mm |
| short URL, ~25 bytes | 2 (25) | 26 bytes | 13.2 mm | 16.5 mm | 24.8 mm |
| URL, ~40 bytes | 3 (29) | 42 bytes | 14.8 mm | 18.5 mm | 27.8 mm |

- **Smallest module:** unknown until printed (VISION: thresholds come from prints). The head is 600
  dpi (0.042 mm) with bleed to about 0.06 mm, so a module is about 10 dots at 0.4 mm. Proposed
  default 0.5 mm, and a test sheet of 0.3 to 1.0 mm at levels M and Q, scanned with a phone.
- **Error correction:** higher levels need more modules for the same data, so a bigger code at the
  same module size. Bleed blurs all edges evenly rather than damaging one spot, so M is the
  proposed default; H only if something covers part of the code.
- **Micro QR and Data Matrix** are smaller (Micro QR M2: 17 modules with its quiet zone, 8.5 mm at
  0.5 mm, and holds exactly six alphanumerics at level L) but phone camera apps generally don't
  read Micro QR (not tested here). Later, behind a Symbology choice.

## Tokens and numbering

- `{n}` (alias `{serial}`): the copy's number; `{name}`: the object's name. Python format specs:
  `{n:03}` and `{n:03d}` both give `001`, which matches Bucket Builder's `SN{n:03}`. A restricted
  formatter: only these fields, no attribute access.
- Each object stores its number as a custom property (`dp:n`), so it survives copying and travels
  in the 3MF object metadata.
- **Number Copies** (panel button and API): on the selected objects, start and step, ordered by
  name (natural sort) or by position (rows along X, then Y). Re-running renumbers.

## How copies get different labels

| Kind of copy | Mesh | What we do |
|---|---|---|
| **Linked duplicates** (Alt+D, Bucket Builder copies) | shared | Recommended path: the decal's material slots become **object-linked** on each copy, each copy gets its own material copy and image. UVs, faces and layout are shared, so the label sits in the same place on every copy |
| Separate copies (Shift+D) | own | Works today: each has its own decal; Number Copies just sets the text on each |
| Geometry Nodes instances | one evaluated mesh | Not supported: instances can't carry a different texture through to 3MF. The panel says "realize as objects first" |

**A fixed layout** keeps the shared UVs valid: the label's box and the QR version are chosen once
for the whole set (from the widest value: "SN-888", the longest data), so every copy's image has
the same size and only its pixels differ. Changing the template refits once and redraws all.

This also answers #16 for labels: copies stay linked, which Bucket Builder relies on (grouping by
mesh, Replace Part, lattice packing). *Make Single User* stays available for a copy whose label
should sit somewhere else.

This is the per-instance case of the design/placement split in
[shared-decals.md](shared-decals.md): one design (template), one image per copy.

## At export

- **3MF (fork):** objects with object-linked slots are already left out of component groups and
  written as full meshes (`export_3mf/components.py`, `_looks_different_from_mesh`), so each copy
  carries its own texture with *Keep Layers* and with *Flatten* (the flatten swap already restores
  object-linked slots). Cost: N copies of the mesh in the file instead of one plus transforms.
- **`dp:decals`** is per object already; each copy's entry carries the template and its `n`. After
  re-import the copies are separate meshes (no longer linked), labels still editable.
- **Export OBJ** flattens per object on copies; should work, needs a test.
- **Flatten Decals (the button) on one linked copy** would rewrite the *shared* mesh's UVs and
  break the others: refuse or make it single-user first.

## Costs and risks

- **Memory:** one image per copy. A 15 x 20 mm label at 48 px/mm is 0.7 MP, about 3 MB in memory;
  100 copies about 300 MB. Larger if the decal's faces are large (D-014: the image covers its
  faces), so placed labels (faces picked under the box) are the cheap case. Packed PNGs of QR and
  text compress well on disk.
- **UV maps:** the label uses one map, shared by all copies: no worse than one decal
  ([uv-map-limit.md](uv-map-limit.md)).
- **Bucket Builder:** `label_objects(objects, template, start=1, step=1, order=...)` and
  `decals_on` returning the resolved text close #13; BB's "Printed" option calls it.

## Recommendation (proposed)

Architecture as above: QR kind with caption → tokens → per-copy images on linked duplicates via
object-linked slots → the same API for Bucket Builder.

**First slice:**
1. QR kind: data, module size, error level, caption below or above, opaque white backing; segno
   bundled as a wheel.
2. `{n}`/`{serial}` and `{name}` tokens in text, caption and QR data; `dp:n` on objects.
3. *Number Copies* on selected objects, including linked duplicates (object-linked slots, fixed
   layout).
4. Tests: three linked copies numbered 1 to 3; export with Keep Layers and Flatten; read each
   copy's texture back and compare its module grid with segno's matrix for its serial; round trip.
5. A printed test sheet (owner) for the smallest module, before any check warns about size.

## Tally

**Requested:** a QR generator and placer; the QR above the serial text; a different SN-00X and QR
on each copy; an architecture for instancing labels and codes with parts; covering QR generation
(libraries, licenses, error level vs. module size at 600 dpi, ~2 mm text, quiet zone, Dual Tone
contrast), a QR decal kind, templates and tokens, linked duplicates (#16), Bucket Builder's copies
(#13, `decals_on`), Geometry Nodes instances, 3MF export; a recommended architecture and first
slice.

**Assumed:**
- segno over Nayuki's single file (either works); M as the default error level; 0.5 mm as the
  default module until a print says otherwise.
- QR and caption as one decal rather than two (fewer UV maps, one placement).
- Object-linked slots over making copies single-user, to keep Bucket Builder's linked copies.
- Geometry Nodes instances out of scope.
- `{n}` as the main token name, `{serial}` as an alias, to match Bucket Builder.
- What goes in the code is the user's text (e.g. `SN-001` or a URL); no URL service.

**Questions not asked:**
- What should the QR hold on real parts: the serial alone, or a URL with it?
- Smallest QR the owner wants on parts (sets the module size more than anything)?
- Number order for copies: by name, by position in the bucket, or Bucket Builder's kit order?
- Data Matrix wanted (industrial scanners) or QR only (phones)?
- Is N meshes in the 3MF (instead of one shared mesh) acceptable for large copy counts?

**Follow-ups:**
- A printed module-size test sheet (owner).
- Flatten Decals on a linked copy: refuse or make single-user.
- Re-linking copies after a 3MF round trip.
- Data Matrix and Micro QR behind a Symbology choice.
- Memory with hundreds of copies; a lower resolution for code-only images if needed.

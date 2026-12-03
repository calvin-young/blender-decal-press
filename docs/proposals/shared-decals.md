# Proposal: one decal on several parts, edited once

Status: **proposal** (2026-12-03). Nothing here is decided or built.
Tracked in [#25](https://github.com/calvin-young/blender-decal-press/issues/25).

**Question (owner, 2026-12-03):** "3 different brackets, different shapes, same decal applied to
each ... edit them on all three at once?"

**Short answer:** split a decal into what it **says** (text, font, colors, image, QR data: the
*design*) and where it **sits** on each part (faces, frame, size, UV map, its own pixels: the
*placement*). Several placements point at one design. Editing the design redraws every
placement; moving one placement moves only that one. In the panel this looks like Blender's own
shared datablocks: the decal's name field shows a user count ("3"), and clicking the count makes
this one a separate copy. The same split is what per-instance labels need
([qr-and-instanced-labels.md](qr-and-instanced-labels.md)), so building it once serves both.

## Existing solutions looked at

| What | Link | How close | Missing |
|---|---|---|---|
| Blender's own data sharing (one Image or Material used by many objects, the user count on the ID field, *Make Single User*) | built in | The UI model to copy: users already know the count button | Sharing a decal's Image today shares its *pixels*, which can't work across shapes (below) |
| DECALmachine (paid, Superhive) | [superhivemarket.com/products/decalmachine](https://superhivemarket.com/products/decalmachine) | Decals are separate projected mesh objects; the same decal asset can be put on many objects | Game-art workflow: decal geometry floats over the part, which the 3MF/print path can't use (VISION: "not a game-art decal tool") |
| Alt-click / Alt+Enter (apply a property change to all selected) | built in | Familiar multi-edit gesture | Works on *object* properties; decal settings live on Images, so it doesn't reach them |

No add-on found that shares a print decal's settings across parts. Building it in Decal Press is
the only route that keeps the 3MF layers and the round trip.

## Why sharing the Image doesn't work today

- A decal is one Image with its settings on it (`Image.decal_press`, D-003). `decal_objects(img)`
  already finds every object showing it, and `refit` loops over them.
- But the image also holds per-part results: `fit_rect`, `canvas` (the image covers the faces'
  extent, D-014), `width_mm`, `height_mm`, `placed` and `place_*`, `uv_map`. On three brackets of
  different shapes, the canvas and fit differ per part, so the pixels differ too. Today the last
  part fitted wins (Q-003) and the others show a stretched or cropped decal.

## Options

| Option | What | Edit all at once | Per-part placement | Round trip | Cost |
|---|---|---|---|---|---|
| **A. Design + placements (recommended)** | Design = content settings (on a hidden "design" Image, so it travels packed as today). Each placement = its own Image (pixels, canvas, frame, UV map, offset, size) with a pointer to the design | Yes: content edits redraw every placement | Yes, independent | `dp:decals` entries gain a `design` id plus the design's settings; on import, entries with the same id rejoin one design | Medium: settings split into two groups; the panel shows design fields and placement fields |
| **B. Link id + sync on edit** | Each decal keeps all its settings; a shared `link_id` makes an edit copy the content fields to the others | Yes | Yes | Easy (each entry is complete) | Low first, but two copies of every setting drift apart (undo, a failed redraw, an edit outside the panel); "which one is the truth" bugs |
| **C. Multi-object editing in the panel** | Panel edits apply to the same-named decal on all selected objects | Only while all are selected | Yes | Unchanged | Low; but nothing remembers they belong together, and it's easy to edit one by accident |

## What happens per part

- **Size:** a shared design should default to *Letter Height* (the same physical letters on every
  bracket) rather than *Fill*, which would size the text to each part's faces. Fill stays a
  per-placement choice.
- **Placement:** each bracket gets its own Place Decal click or Edit Mode faces; Offset, Rotation,
  Scale and Refit stay per placement.
- **Add a placement of an existing design:** the Add/Place header gets a design picker (the
  dropdown of designs in the file, like picking an existing material), defaulting to "new".
- **Linked duplicates** share mesh and materials, so they share placements too (#16). With
  object-linked material slots each copy can show its own placement Image while still sharing the
  mesh (see the labels proposal); the 3MF fork already writes such copies as separate meshes
  (`export_3mf/components.py`, `_looks_different_from_mesh`).
- **Remove:** removes the placement; the design goes when its last placement does.

## The UI (proposed, simplest)

```
Decals on Bracket-B
  [Label "PN-104"      ][3]  [x]      <- design name field, user count, remove placement
  Text   [PN-104        ]             <- design: changes all 3
  Font, Color, ...                    <- design
  ---- On this part ----
  Letter Height 4 mm  Offset  Rotation  Refit  Select Faces   <- placement only
```

Clicking **[3]** makes this placement's design a copy ("Make Single User"), exactly as Blender
does for materials. No new concepts beyond what Blender users know.

## Recommendation (proposed)

Option A, built as part of VISION 0.7 "Placement", which already plans to move placement from the
image to the mesh. Order: split the settings (no UI change, all tests still pass) → design picker
on Add/Place → user count + make single user → `dp:decals` design ids. Option C can be a later
convenience on top.

## Tally

**Requested:** options for one decal on three differently shaped parts, edited once: a shared
Image, a decal group / link id with sync, multi-object editing, the effect on placement per object,
the round trip, linked duplicates; a recommendation for the simplest UI.

**Assumed:**
- That shared decals should keep the same physical letter size on every part (Letter Height
  default for shared designs).
- That Blender's user-count button is the right UI model.
- Storing the design on a hidden Image (so it packs and travels like today) rather than on the
  scene or a Text datablock.
- That this belongs in VISION 0.7 rather than before it.

**Questions not asked:**
- Should an edit of *size* (letter height) also apply to all parts, or only content and looks?
- Are shared designs ever wanted across files (a company label as an asset: VISION 0.9 "saved
  styles")? That would favor a datablock that can be appended or put in the Asset Browser.
- Should Place Decal default to reusing the last design, or always make a new one?

**Follow-ups:**
- Bucket Builder's copies and the labels proposal reuse the same design/placement split.
- `decals_on(obj)` should report the design name and whether it's shared.
- Q-003 in DECISIONS closes once placements are per object.

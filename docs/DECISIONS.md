# Decisions and lessons

Why Decal Press is built the way it is, what didn't work, and what is still unconfirmed.
Newest first within each section.

## Requirements from the maintainer

| ID | Requirement (date) | Status |
| --- | --- | --- |
| R-015 | "Two flatten buttons": Flatten for 3MF (older software) and flatten for OBJ, ideally doing the unpack and Path Mode itself, else a popup with instructions; make clear flattening is only for compatibility or OBJ, not for Blender or the printer API / Magics; a help button to the docs; unsure whether to name programs in the UI (2026-12-01) | 0.9.0: D-019 |
| R-014 | "Flatten by default is OK, as long as you can set your own local default in the preferences"; "the reminder text should emphasize it's for compatibility with other programs"; "some folks will export as OBJ, and since we can't alter that exporter, we need to characterize it and recommend flattening before exporting OBJ too" (2026-12-01) | 0.8.0: blender-3mf-io fork.21 (preference), reworded notes, D-018; 0.9.0 Export OBJ (D-019) |
| R-013 | "Build the Object Mode placer. Try a variety of scenarios and build the most intuitive interface you can"; draw a box, like Alt+B, for the label's rough bounds (2026-12-01) | Unreleased: D-017, #21 |
| R-012 | "Flatten should be done primarily in the exporter, but can also be an option in Decal Press"; can decals be applied without Edit Mode? (2026-12-01) | 0.7.0 with blender-3mf-io fork.20: D-016; Object Mode placement: #21 |
| R-011 | Notes in the docs and UI that decals need flattening to show and print properly in programs like Netfabb, with recommendations from the compatibility results (2026-11-30) | 0.7.0: docs/COMPATIBILITY.md, README, panel and export-dialog notes |
| R-010 | Answers on the vision (2026-11-23): the order of Flatten and Placement is ours to choose; sharp text always comes first; Dual Tone is a real target (5600 now, 1200 in about a year); the 580 and Dual Tone resolve the same, from a 600 dpi printhead with bleed to about the PA 12 grain; smallest text about 2 mm; build orientation doesn't change color | 0.5.0: D-009 |
| R-009 | "Not in a usable state": decals project through the part and show inverted on the back, mostly with text; test many parts at different scales, scale applied and not (2026-11-23) | 0.5.0: D-010, fixed |
| R-008 | A Flatten button that bakes the layers into one texture per part, also as a 3MF export option; both placement modes (on the surface, or exact faces) with a switch (2026-11-12) | Planned: VISION.md 0.6 and 0.7 |
| R-007 | Decals visible in Solid shading; no Resolution setting, the same look at any size; Subdivision distortion fixed or documented; a panel location preference shared with the other add-ons (2026-11-11) | 0.5.0: D-009, D-011, D-012, D-013 |
| R-006 | Weird results on real parts that aren't planar or rectangular; test on Suzanne and the like; rotate, translate and scale after placement (2026-11-10) | 0.4.0: D-007, D-008 |
| R-005 | Name with "decal" in it: Decal Press. Panel in the Material tab. ExtraBold weight (2026-11-10) | 0.4.0 |
| R-004 | Test on Blender 5.2 only; adjust compatibility claims or open issues rather than testing old versions (2026-11-09) | Manifest says 4.5+, untested; issue |
| R-003 | Replace Material's background defaults to the existing material's color; bundle the bolder of the free fonts; a failsafe when a font won't load (2026-11-09) | 0.3.0 |
| R-002 | Layer the decal over the existing material by default (black text, transparent background), Replace as an advanced option; image decals from a file or loaded images with a key color and fuzziness; default color pure black (2026-11-09) | 0.2.0 |
| R-001 | Select faces in Edit Mode, type text, get an image sized to the face height (width when too long) that redraws as the text changes and survives saves and 3MF export (2026-11-09) | 0.1.0 |

## Decisions

### D-023: At the UV map limit, offer Flatten Decals (Unreleased, #23)
Blender's `uv_layers.new()` returns None for a 9th map without an error, which is how decals
failed silently ("UVMap Layer N not found"). The "now" step of
[docs/proposals/uv-map-limit.md](proposals/uv-map-limit.md), asked for by the owner: count UV
maps (the part's own included; `uv_maps_left`), note in the panel when one decal is left, and at
the limit stop Add/Place with a popup whose Flatten Decals button flattens only that part
(`only`). Flatten is the offer because it exists and keeps the look; it costs editability, which
undo restores. Refit never creates a map past the limit (Edit Mode's bmesh would allow it) and
reports instead. Sharing maps between decals on disjoint faces (option C) is #29.

### D-021: Replace Material removed; old Replace decals become layered decals (Unreleased)
The owner approved removing *Advanced → Replace Material* (2026-12-02): Flatten Decals (and the
3MF exporter's Flatten) now gives every reader a plain texture, which was Replace's only reason
to exist (D-004), without its costs: Replace overwrote the faces' active UV map (#15), hid the
material and texture under an opaque box, and needed its own code paths everywhere (drawing,
naming, Remove, the round trip, Flatten, OBJ). The mode, its *Background* color and the
*Advanced* panel section are gone; `decals_on()` no longer reports a `mode`.
Files from 0.9.0 and earlier: a Replace decal is converted when the file is opened (load_post,
again after undo in case undo went back past it, and once when the add-on is enabled), and when
a 3MF whose `dp:decals` metadata says `REPLACE` is imported. Its faces get a layered copy of the
material they had before (`decal_press_base`, or White where they had none, D-020), the decal
gets its own `UVMap Layer N` copied from the UV map it was fitted to (the old one if the mesh is
at Blender's 8-map limit), and it is redrawn without its background. Options weighed: keeping the
old mode hidden but working (rejected: all the code stays, and #15 with it); freezing old decals
as plain image textures that Decal Press no longer edits (rejected: the decal stops being
editable and Remove can't give the faces back). Cost: the background color is gone, so where it
differed from the material, the decal now shows over the material instead of on a colored box;
where the material had a texture, that texture shows through around the decal, read through the
UV map Replace overwrote (#15's damage is already in such files). `check_legacy.py` opens a file
made by 0.9.0 (`tests/blender/fixtures/`, synthetic) and imports its 3MF.

### D-020: A part without a material turns white when it gets a decal (Unreleased)
The owner's decision (2026-12-02): on faces with no material, the color around and under a decal
is pure white (1, 1, 1), not Blender's viewport gray (0.8), on every face of the part, layered
and flattened. `_prepare_slots` puts a shared *White* material (`decal_press_white`) in the
part's empty slots before the decal is added; the decal is layered over it like over any other
material, so the 3MF writes White (`basematerials` `#FFFFFF`) for the other faces and a white
colorgroup under the decal, and Flatten bakes white. Flatten's own fallback for faces without a
material (`NO_MATERIAL` in `flatten.py`, also in blender-3mf-io) is white too. Remove gives the
empty slots back once the part has no decal left, so the user's file ends as it started. Parts
with no decal are untouched: the exporter writes no color property for them (checked on
blender-3mf-io's Standard writer, 2026-12-02), so each program applies its own default.
Why it mattered (Windows VM, 2026-12-02, synthetic cubes): HP SmartStream 3D Build Manager 2.0
shows only textures, so faces with no property and faces with a base material (any color) look
the same, its default gray; layered parts are gray all over; flattened parts show their texture,
so a flattened part without a material now shows white. Per the 3MF Core spec a triangle without
a property has no color of its own (it takes the object's default property if there is one), so
what it prints as is up to the consumer.

### D-019: Export OBJ… instead of a second flatten button; one section, a help link (0.9.0)
The owner asked for two flatten buttons, one for 3MF and one for OBJ that would also unpack the
image and set Path Mode, and asked for the best UX (R-015). Options tried or weighed:
- **A. "Flatten for OBJ" in the scene, writing the image to a file** (next to the .blend, or a
  folder the user picks). Prototyped the core: a flattened image saved to disk and unpacked gets a
  `map_Kd`, even with the default *Path Mode: Auto*. Rejected: still three steps (flatten, export,
  undo), the scene is changed until undone, a file never saved has no folder to write to (a
  folder prompt adds a step), the PNG stays on disk after undo, and Auto writes a path to that
  PNG rather than copying it next to the .obj.
- **B. A popup with the manual steps** (Flatten, Unpack Resources, Path Mode: Copy). Rejected:
  the fewest changes, but the user still does three steps and can get one wrong; Unpack
  Resources also writes every packed image of the file into a `textures` folder.
- **C. Prepare the scene, then open Blender's own OBJ dialog** (`wm.obj_export('INVOKE_DEFAULT',
  path_mode='COPY')`) and restore when it closes. Not built: the dialog returns at once, so the
  scene would stay flattened while the dialog is open, restoring needs a modal operator watching
  for the dialog to close (cancel included), an autosave in between would save the flattened
  scene, and the user could switch Path Mode back to Auto and get paths into a temporary folder.
- **D. Export OBJ… (chosen):** Decal Press's own export operator (`ExportHelper`, `.obj`). On
  Export it swaps each part with decals for a flattened copy of its mesh (the same swap as
  blender-3mf-io's 3MF Flatten), saves each image as `<part>.png` in a temporary folder, runs
  `wm.obj_export` with *Path Mode: Copy* (so the PNGs land next to the .obj) and materials, UVs
  and normals on, then puts the meshes, names and object-linked slots back and removes the
  copies. One step, no surprises, the scene untouched, works in unsaved files, nothing to undo
  (it pushes no undo step; `check_undo.py` checks undo after it is clean). Replace decals are
  baked too (they're packed images, which OBJ also drops). Cost: its dialog shows only the OBJ
  options people change for print parts (Selected Only, Scale, axes, Apply Modifiers,
  Triangulated Mesh), with the OBJ exporter's names and defaults; the rest stay at their
  defaults. Mirroring all 30 of them was judged not worth it; easy to add one if asked.
- **Layout:** the owner's "two clear paths" kept as one section, *Older Programs and OBJ*, with
  *Flatten Decals* and *Export OBJ…* side by side. *Flatten Decals* keeps its name rather than
  "Flatten for 3MF": the 3MF exporter already flattens by default, so a "for 3MF" button suggests
  a step 3MF export doesn't need; its tooltip says when to use it (another exporter, or to look).
  The section only shows when the object has decals.
- **Wording:** "Not needed to keep working in Blender, or for programs that read layered 3MF".
  The add-on's UI names no other program (also changed in the 3MF dialog's note, which said
  Magics): names date and differ between users' setups, and the docs can say who was tested
  when. The README's *When to flatten* table names them.
- **Help:** a `HELP` icon in the section header (Blender's own style for help links), an operator
  with its own tooltip that calls `wm.url_open` on the README's *When to flatten* section.
- **Not done:** an entry in *File → Export* (the panel button and the OBJ dialog's note point to
  it; an export menu entry is an open question for the owner).

### D-018: OBJ and STL get notes, not a workaround (0.8.0)
Blender's OBJ and STL exporters are built in and can't be changed (owner, 2026-12-01: "we can't
alter that exporter, we need to characterize it and recommend flattening"). Tests on 5.2.3
([COMPATIBILITY.md](COMPATIBILITY.md#obj-and-stl)): OBJ writes a `map_Kd` only for an image linked
straight into Base Color that is a file on disk, and only the active UV map, so layered decals are
lost and Decal Press's packed images never reach the .mtl; STL has no color. The recommendation is
Flatten Decals, then Unpack Resources, then export.

The OBJ and STL dialogs get a note through the same panel as the 3MF dialog: a `FILE_BROWSER` /
`TOOL_PROPS` panel that polls the file browser's `active_operator` (`WM_OT_obj_export`,
`WM_OT_stl_export`). Those exporters are C++ operators whose `draw` can't be appended to from
Python, but a panel in the dialog's sidebar shows under their options all the same, and nothing of
theirs is touched. Flatten Decals doesn't unpack the image by itself: that writes files next to the
.blend, which the user should choose. Considered and left for later: a one-click "flatten and unpack"
for OBJ. (Done in 0.9.0 as Export OBJ: D-019.)

### D-017: Place Decal: click, or drag a box, in Object Mode (Unreleased)
The owner asked for placement without Edit Mode and suggested dragging a box like Alt+B (#21).
- **The interaction:** a modal operator. A click places a label at *Letter Height* (images 20 mm
  on the long side); a drag sets the label's box (text fills it, as *Fill* does). Hovering shows
  the label's outline at the cursor, dragging shows the dashed screen box and the label's outline
  laid on the surface (each outline point cast back onto the part along the normal), with a tick
  on its top edge. R / Shift+R turn by 15°, the wheel turns while dragging, Ctrl+Wheel or +/-
  change the letter height, Enter places, Esc or right-click cancels, the plain wheel and middle
  mouse still navigate. Header and status bar say what each key does, as Blender's own modal tools
  do. One placement per run, so one undo step; the toolbar tool runs it on every click.
- **Reachable two ways:** **Place Decal** in the panel (waits for a click in any 3D Viewport,
  like an eyedropper; a click elsewhere ends it) and a **Place Decal** tool in the Object Mode
  toolbar (icon: Grease Pencil's box), whose header shows the text and letter height. F3 finds
  the operator. No menu entry: neither the Object nor the Add menu is about materials.
- **The surface:** 1 ray for a click, the centre plus 7 x 7 for a box (`scene.ray_cast`, so
  modifiers and occluding objects count). The object is the one under the hit nearest the box's
  centre. Its hits are grouped by normal (within 60° of the normal most hits share, preferring
  the centre): a box over an edge takes the side it covers most, and the mean of the group is the
  decal's normal. 45° as the grouping angle was tried first: a cylinder's outermost ray column sat
  at 43°, so the group lost one side and the normal tipped 7°.
- **The frame:** u is the view's right laid on the surface, so the label reads left to right and
  upright as the user sees it; it snaps to the world-aligned axis or one of the object's axes
  within 10°, so a slightly turned view still gives a straight label. The alternative, the faces'
  own frame (D-007), puts the label at angles the user didn't draw.
- **The box's size:** the screen box's edge midpoints cast onto the surface's plane, measured
  along u and v, so slanted and perspective views give what the user sees in the middle of the box.
- **The faces:** the object's own faces (not the evaluated ones; the hit face maps through when
  modifiers keep the face count, else the nearest face) that overlap the box projected along the
  normal, face within 45° of it, and connect through such faces to the face under the cursor
  (numpy, connected components by label propagation). So never the far side of the part, the
  other side of a sharp edge, or a separate shell behind. The box is the cap; Scale beyond it is
  cut off at the faces, as an Edit Mode decal is.
- **Storage:** the same decal as Edit Mode makes (material copies, UV map, settings on the
  image), plus `placed`, centre, normal and u in the object's own space and the box in mm. The fit
  uses them instead of the faces' frame and clear area, so Offset, Rotation, Scale, Other Side and
  Refit keep working, and moving, turning or scaling the object carries the decal along. They
  travel in `dp:decals` through the 3MF round trip. **Fit to Faces** clears `placed`. This is the
  first slice of #12's "On Surface" mode: faces are picked once, at placement, not re-picked when
  the decal moves.
- **Notes, one line:** nothing under the cursor (the operator keeps waiting), not a mesh, linked
  from a library, the UV map limit, part of the box off the part or over a hole (over 20% of rays
  missed), the label reaching past its faces (a bend over 45°, an edge), a shared mesh.
- **Speed** (workstation; the owner's laptop is about 3x slower), 1M-triangle flat grid: the
  first ray cast builds Blender's BVH, about 0.3 s; after that the hover and drag previews take
  about 1 ms per mouse move. Picking faces about 0.3 s, a whole placement about 0.7 s.
- **Not done yet:** a hover preview for the toolbar tool before the press (it needs a gizmo
  group or a draw handler that watches the active tool; the panel button's run has one).
- **Not chosen:** placing a
  decal in Edit Mode with the placer (Edit Mode keeps its exact face selection); re-picking
  faces when Offset or Scale moves a placed decal (#12).
- **Found on the way:** undoing the creation of a decal and redoing it re-reads the image from
  the undo file with blank pixels and the same settings, so it showed solid black. `undo_post` now
  also redraws a decal whose image address changed.

### D-016: Flatten in the 3MF exporter by default, and as a button (0.7.0)
Most programs show one layer of a layered 3MF: SmartStream (decal faces gray), Netfabb and Rhino;
only MiniMagics and 3D Builder blend them ([COMPATIBILITY.md](COMPATIBILITY.md)). So flattening is
done where the file is written: blender-3mf-io 2.7.7-fork.20 has *Layered Textures: Flatten / Keep
Layers*, **Flatten by default**, the owner's direction (2026-12-01) after his "probably right".
Why Flatten as the default: every reader we tried that shows textures shows a plain texture, while
a layered file looks wrong in HP's own build manager and in Netfabb. What it costs: decals are no
longer editable after re-importing the file (D-015 needs Keep Layers), the file has one larger
image per part, and a Magics workflow that swaps label layers later needs Keep Layers. Both are
said in the dialog and the docs. The **Flatten Decals** button stays for other formats and for
looking at the result.
- **One file, two copies:** `decal_press/flatten.py` is copied unchanged into the fork
  (`io_mesh_3mf/export_3mf/flatten.py`); it imports only bpy and numpy, and is GPL-2.0-or-later
  so it fits both the fork (GPL-2+) and Decal Press (GPL-3+). Change both together.
- **On a copy:** the exporter swaps each layered object's mesh for a flattened copy while it
  writes, then restores the mesh, its name and object-linked slots, and removes the copies.
- **The image:** one atlas per part. Faces with textures get an island in the UV layout of their
  sharpest texture (pixels per mm), at that texture's resolution, so decal pixels are copied one
  to one; overlapping decals are sampled from the sharper one's layout. A texture alone (a part's
  own texture, no decal) is copied texel for texel, neighbours included. Plain-colored faces share
  a 4 px swatch. Islands are padded 4 px. Above 16384 px a side or 64 MP, everything is scaled
  down with a warning.
- **Matching Blender:** each texel is evaluated like the nodes: 8-bit sRGB images are interpolated
  as stored and converted to linear afterwards, with straight alpha (found by comparing renders:
  converting first, or premultiplying, left visible bands at texture edges). Cycles renders (no
  mipmaps) of layered and flattened parts match to under 1/255 on average; the remaining
  difference is a one-texel fringe at soft edges of low-resolution image decals.
- **Reads:** Mix (Mix and Multiply) chains, Image Textures through a UV Map node, a Texture
  Coordinate node's UV, or the render UV map, colors, and materials without nodes. Anything else
  (procedural textures, color attributes) refuses with a message and changes nothing; the exporter
  then keeps that part's layers and warns.
- **The flattened material has no UV Map node:** it reads the render UV map (the flattened one), so
  a 3MF importer that reuses the material for a re-imported copy, whose only UV map is `UVMap`,
  still shows it. Found in testing: with a UV Map node the re-imported copy rendered one color.
- **UV maps:** maps only decal layers read are removed; the part's own maps stay.
- **Metadata:** a flattened part has no decals, so it writes no `dp:decals` entry (button) or an
  entry that matches nothing (exporter, which knows nothing of Decal Press). On import, an entry
  that matches nothing on a part with no layers is dropped quietly and the panel says the decals
  were flattened when the file was exported.
- **Notes in the UI:** the panel says "3MF export flattens decals for other programs" when an
  object has decal layers; blender-3mf-io's export dialog shows a note (a `FILE_BROWSER` panel
  registered by Decal Press, polling the 3MF operator, so the fork knows nothing of Decal Press)
  saying what will happen to them. An export-time report after the export was not possible
  without changing the fork (Blender has no export handler).
- *Replace Material* stays for now; VISION planned to remove it once Flatten exists (open question).

### D-015: Decal settings travel in each part's 3MF object metadata (0.6.0)
The owner asked for decals that stay editable after a 3MF export and import with our 3MF add-on,
without a hack, and accepted the recommendation in
[proposals/3mf-roundtrip.md](proposals/3mf-roundtrip.md) (2026-11-30), including that other
programs drop it. Each object holds one custom property `dp:decals` in blender-3mf-io's metadata
format (`{"value", "datatype", "preserve"}`, namespace `urn:decal-press` recorded on the scene),
so the 3MF add-on writes it into the `<object>`'s `<metadatagroup>` and reads it back with no
change on its side. The value is JSON: `version`, and per decal its pixel hash, image name,
settings by name (unknown keys ignored on read; the font as a file name, never a local path), the
base materials' names and an image decal's picture name.
- **Kept up to date on every change** (redraw, placement, Remove), because there is no export hook;
  the hash is cached per drawing (about 20 ms for a typical text decal, 0.5 s at the 16 MP limit).
  The proposal's optional hook in the 3MF add-on wasn't needed. Known gap: an entry goes stale only
  if decals change without a Decal Press operation (e.g. joining objects, reassigning materials by
  hand); the decal then imports as a plain texture.
- **Matching:** SHA-256 of the image's size and 8-bit RGBA pixels (PNG keeps them exactly, unlike
  file bytes), then the texture's `3mf_path`, then the image name. Runs from a depsgraph handler
  after any import (deferred to a timer) and through `adopt_imported()`. Entries whose image isn't
  found are listed in the panel. An image that is already a decal (reused by the importer) is left
  as it is.
- **Base material:** the layered material's base layer comes back as a color, so the base is the
  object's plain material named in the entry (the closest in color when several), or a new one of
  that color, so Remove gives the faces a real material. Existing materials outside the imported
  object are never touched.
- **Image decals:** instead of writing the source picture as a second texture (proposal item 3),
  the picture is cut back out of the decal image (inside the margin), already keyed, so Remove
  Color is turned off. Same resolution unless the canvas limit had thinned it. A Replace image
  decal's cut-out has the background baked in.
- **Several parts in one build:** each object carries its own entry; linked copies share it with
  their mesh's decals. Tested with two parts and a linked copy in one file.
- **Strip Names & Metadata** already removes every custom metadata entry. Flatten (planned) will
  remove a decal, and with it its entry.

### D-014: The image covers every face the decal is on (0.5.2)
3MF lets a texture say what happens outside its image (`tilestyle` none or clamp), but MiniMagics
23.5 and SmartStream 2.0 repeat the texture anyway (tested in the Windows VM, 2026-11-26). Any
decal smaller than its faces printed several times. So the image now spans the faces' extent
along the decal's own axes (`canvas`), with the decal pasted where it belongs and transparent
elsewhere; every UV lies in [0, 1] and nothing depends on the tile style. The cost is image size
when a small decal sits on large faces: text keeps print resolution up to the size limits (8192 px
a side, 16 MP), and the panel warns when it drops below 12 px/mm. Cutting the faces along the
decal's edge would avoid that, but the part's mesh is never changed.
Readers seen with decal files: MiniMagics blends layered decals correctly; SmartStream shows a
layered decal's face gray (it shows one layer, the owner reports layered files print through the
printer's API) and Replace decals correctly.

### D-013: Panel under the material slots, or in the sidebar (0.5.0)
0.4.0's panel sat below every built-in Material panel, off screen, and was easy to miss entirely.
It is now a sub-panel of the material slot list (one class for EEVEE/Workbench's slot panel, one
for Cycles'), so it comes right after the slots. The preference *Panel* (Material Properties or
Sidebar) and *Sidebar Tab* (default "Decal"; give several add-ons the same name to share a tab)
follow the portfolio review's D3. D3's advice stands: try both for a while, then keep one.

### D-012: Decals drawn in Solid shading (0.5.0)
A draw handler draws each decal's faces from the evaluated mesh with the decal image, clipped like
the print (CLIP), pulled slightly toward the viewer so it doesn't flicker against its face.
Batches are cached per object and rebuilt on depsgraph updates. Overlays > Objects > *Decals*
turns it off. An outline or a badge was the feedback's sketch; the real image shows what will
print and which way up, which is the point. The panel also lists every decal on the object (not
only the active face's), with a Select Faces button.

### D-011: Subdivision and other shape modifiers (0.5.0)
Most of the "odd distortion" was D-010 (Suzanne has no material). What is left is small: the
decal's UVs are subdivided by different rules from the surface, about 0.1 mm on average on a 20 mm
decal at level 2 (AUDIT.md). The panel says so when a shape-changing modifier is on, and suggests
applying it. An exact fix (a Geometry Nodes modifier writing the UVs from the final surface) isn't
worth its cost until a real part needs it.

### D-010: Every face gets a real material slot before a decal is added (0.5.0)
On an object with no material slot, every face has material index 0 and shows the last slot. The
decal's slot became that last slot, so the decal showed on every face, mirrored and upside down on
the back of the part. The same happened to faces whose index pointed past the last slot. Add now
creates an empty slot first and clamps indices, checks the selection before changing anything, and
gives each decal a UV map no other material on the object reads (an overlapping decal used to move
the first one). Remove works on every object, returns faces to their own slot and removes the
emptied slots, materials and UV map. `tests/blender/check_decals.py` covers all of it.

### D-009: Text resolution from the printer, not a setting (0.5.0)
The full-color 580 and Dual Tone print color from a 600 dpi printhead (0.042 mm dots), and ink bleed
blurs detail to about one powder grain: HP lists 60 um for PA 12 and 58 um for CB PA 12 (the 580's
powder). So no print shows detail finer than about 0.05 mm. Text images use two texels per printhead
dot, 48 px/mm (about 1200 dpi), the most a decal ever needs, favouring sharpness as asked. Small
decals get at least 256 px on their short side so they stay sharp on screen; large ones are capped
at 8192 px a side and 16 megapixels (above that, letters are tens of mm tall and still far finer
than the printer). The owner's smallest text is about 2 mm, so the panel warns below 2 mm.
The image's aspect ratio is kept exact, so text never stretches.

### D-008: Placement on top of the fit (0.4.0)
Offset (mm, along the decal's fitted axes), Rotation (any angle) and Scale (of the fitted size) only
rewrite UVs; Scale also redraws the image at the new size so the resolution holds. The fit rectangle
is stored on the image (`fit_rect`), so moving a slider doesn't search again. *Rotate 90°* stays:
it fits the decal along the other side of the faces, which re-sizes it, unlike Rotation. Layer
decals clip (CLIP) outside the image; Replace textures extend (EXTEND), so their edge pixels are
always the background color, or a moved decal would smear.

### D-007: Fit into the largest clear area, oriented by straight sides (0.4.0)
0.3.0 stretched the decal over the selection's bounding rectangle, aligned to its longest edge.
On real parts that put text off the face (L shapes, triangles, holes) and at random angles on round
or organic faces, where the longest edge is arbitrary. Now:
- Orientation: the smallest rectangle around the faces' convex hull, but only when hull edges
  along or across it make up 30% of the perimeter and it's at least 2% smaller than the
  world-aligned rectangle. Otherwise world-aligned (horizontal on walls, +X on flat faces). The
  long side carries the text unless it's nearly square (<1.25:1), then the more horizontal side.
- *Clear Area* (default) rasterizes the faces (about 96 cells on the long side, at most ~20k
  cells) and picks the covered rectangle where the content comes out biggest, then the biggest of
  those. Cell centres count, so the edges are shrunk half a cell; a fully covered grid uses the
  exact rectangle. Small triangles are rasterized in one numpy pass (6000 faces: about 0.8 s).
  *Whole Selection* keeps the old bounding rectangle.
- Still a flat projection: strongly curved selections stretch. Unwrapping (conformal) would follow
  the surface but loses the straight, measurable layout; left as an issue.

### D-006: Panel in the Material tab (0.4.0)
The 3D Viewport sidebar is crowded with the maintainer's other add-ons. The Material tab fits
because a decal is a material layer. Add-ons can't create new Properties tabs or slot a panel
between built-in ones, so it sits after the built-in panels (`bl_order` 1); users can drag it up.

### D-005: Bundled Nunito ExtraBold, with fallbacks (0.3.0, weight changed in 0.4.0)
Arial Rounded MT Bold (the maintainer's font) isn't redistributable. Nunito (OFL, no reserved font
names) is close in feel; the static ExtraBold (800) instance was made from the variable font with
fontTools, since none is published. A font that fails to load or draw falls back to the bundled one,
then bold system fonts, then Blender's UI font, with a warning on the decal.

### D-004: Layer over the material by default (0.2.0)
The decal is a texture layer in a copy of the face's material (Mix node, factor = alpha), the
pattern blender-3mf-io exports as `multiproperties`. Netfabb can't read layered textures, hence
*Replace Material* (removed after 0.9.0, D-021, now that Flatten exists).

### D-003: Settings on the image (0.1.0)
Each decal is a packed Image with its settings in a PropertyGroup on it, so a .blend carries
everything and the decal can be found from any material that shows it.

### D-002: Text drawn with blf, not PIL (0.1.0)
`blf.bind_imbuf` draws text into an image buffer inside Blender (4.5+), so no third-party module is
needed. ImBuf has no Python pixel access, so pixels go through a temporary PNG.

### D-001: Name (0.4.0)
"Decal" was wanted in the name. Inkstamp was too close to Inkscape; Overprint was liked; Decal
Press chosen (2026-11-10).

### D-022: Labels kept up to date by other add-ons (2026-12-09)

The owner wants Bucket Builder's location and rotation labels to show up and be made in Decal Press's
panel too. Decal Press imports nothing from Bucket Builder: a provider registers in
`bpy.app.driver_namespace["decal_press_label_providers"]` (the way Crosscut's interface is found), with
`API_VERSION` 1, `kinds`, `sample_text`, `attach`, `describe` and `remove`. Decal Press places the decal
as usual and hands it to the provider; the provider's per-copy images aren't Decal Press decals (they
are drawn and redrawn by the provider), so they are listed in their own box, not as decals. The kinds
Bucket Builder makes are listed even without it, so choosing one can offer to get it.

## Open questions and assumptions

| ID | Assumption or question | Status |
| --- | --- | --- |
| Q-001 | Thresholds in D-007 (30% straight perimeter, 2%, 1.25:1) are guesses from synthetic shapes | Waiting on real parts |
| Q-002 | Offset is along the decal's own axes, not the turned decal's | Assumed |
| Q-003 | A decal used on two objects with different faces takes its size from the last one fitted | Known limitation |
| Q-004 | Layered decal 3MFs from blender-3mf-io open and print correctly in Magics/SmartStream on a 580 | Untested |
| Q-005 | 48 px/mm is enough for Dual Tone's halftoning as well as the 580's color | Assumed from the owner's "same resolution" |
| Q-006 | Replace Material decals write into the part's active UV map (the exporter reads plain textures from it), so Remove can't bring back those faces' original UVs | Known limitation; Flatten (VISION 0.6) replaces Replace |
| Q-007 | Linked duplicates share a mesh, so a decal shows on all of them | By design in Blender; the panel says so |

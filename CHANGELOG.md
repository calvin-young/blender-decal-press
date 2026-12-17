# Changelog

Version history of Decal Press. Builds are GitHub pre-releases until the owner signals a full
release.

## 0.12.0 (2026-12-17)

- **Blender's limit of 8 UV maps** (#23): each decal needs a UV map of its own and the part's own
  maps count too, so a typical part holds 7 decals. The panel now says when one decal is left; at
  the limit, Add Decal and Place Decal stop with a message offering **Flatten Decals** (a popup
  with the button, for that part only) instead of a dead end. Fixed: a decal whose UV map had gone
  missing at the limit failed with "UVMap Layer N not found" or drew through another decal's map;
  Refit now reports it. A decal UV map nothing reads any more is reused at the limit. README:
  *Blender's limit of 8 UV maps*. Sharing UV maps between decals on different faces is #29.

## 0.11.0 (2026-12-10)

- **Labels other add-ons keep up to date** (with Bucket Builder 1.9.3 or later): New Decal > Text has a
  *Label* choice: Plain Text, Location, Rotation or Location + Rotation. Place Decal then puts that label
  on the part, and every linked copy shows its own code (where it sits in its bucket, how it is turned).
  These labels are listed with the part's decals, with a button to remove them. Without Bucket Builder
  the choice offers *Get Bucket Builder* (its releases page). Decal Press doesn't need Bucket Builder:
  the add-ons meet through a small registry (`bpy.app.driver_namespace["decal_press_label_providers"]`).

## 0.10.0 (2026-12-04)

- A part without a material now turns **white** on every face when it gets a decal (a shared
  *White* material in its empty slots), in Blender, in layered 3MF and when flattened; Remove gives
  the empty slots back once the last decal is gone. Before, those faces were Blender's viewport
  gray (0.8). Flatten's fallback for faces without a material is white too (Calvin, 2026-12-02).
- Removed **Replace Material** (*Advanced* in the panel): Flatten Decals does that job better.
  Replace decals in files from 0.9.0 and earlier, and in 3MF files they exported, become layered
  decals over the material their faces had, on a UV map of their own; their background color is
  dropped. Fixes #15 (Replace overwrote the active UV map). (Calvin, 2026-12-02)
- Fixed: **Flatten Decals** on a part that was flattened before could turn faces black (#27):
  faces that were a single color in the earlier flattened image are now flattened correctly. The
  flattened image fills its unused space with the part's average color instead of black, packs
  each UV island on its own (so it no longer grows with every flatten), and blends decal edges
  with premultiplied alpha as Blender does (no dark rim on magnified decals).

## 0.9.0 (2026-12-01)

- **Export OBJ…** in the panel: exports Wavefront OBJ with each part's decals baked into a PNG
  next to the file, in one step. Blender's own OBJ export leaves decals out (it writes only image
  files linked straight into Base Color). It flattens copies, so the scene, its decals and the
  undo history are left as they were, and it works in files that were never saved. The dialog has
  the OBJ exporter's usual Selected Only, Scale, axes, Apply Modifiers and Triangulated Mesh;
  materials, UVs and normals are always written, with *Path Mode: Copy*.
- The panel's flatten controls are now a section, **Older Programs and OBJ**, with *Flatten
  Decals* and *Export OBJ…* side by side, a line saying flattening isn't needed to keep working in
  Blender or for programs that read layered 3MF, and a **?** button that opens the README's new
  [When to flatten](README.md#when-to-flatten) guide.
- Blender's OBJ export dialog now points to Export OBJ. The notes in the add-on no longer name
  other programs (the docs do).

## 0.8.0 (2026-12-01)

- **Place Decal in Object Mode** (#21). Click on a part to place a label at its letter height, or
  drag a box over the part for its size, like Alt+B's clipping box. Rays through the box find the
  surface; the label faces the surface under the box, reads upright as seen (snapped to the part's
  straight sides) and goes on the faces under it that face the same way and connect to the one
  under the cursor, so never on the far side of the part. A live outline laid on the surface shows
  where it lands. R / Shift+R turn it, the wheel turns it while dragging, Ctrl+Wheel or +/- change
  the letter height, Enter places, Esc cancels; one undo step. From the panel's **Place Decal**
  button or the **Place Decal** tool in the Object Mode toolbar. Works on several objects (a click
  on an unselected one selects it), unapplied scale, rotation and mirroring, linked duplicates,
  boxes over edges, holes or partly off the part (with a one-line note when the label is cut off).
  A placed decal keeps its place in the object's own space, so moving the object, Offset, Rotation
  and Scale work as before; **Fit to Faces** turns it into an ordinary fitted decal.
- The panel shows *New Decal* in Object Mode too, with *Letter Height* for clicks.
- Fixed: after undoing the creation of a decal and redoing it, the decal showed as a solid black
  image until edited.
- Notes say first what Flatten is for: compatibility with other programs. The panel: "For other
  programs, 3MF export flattens decals" and "OBJ: Flatten Decals and unpack images first". The 3MF
  export dialog's note is shorter, fits the sidebar, and says Keep Layers is for editing in
  Blender again and for Magics.
- The OBJ and STL export dialogs get a note too: OBJ loses decals unless they're flattened and
  the image unpacked to a file; STL has no color.
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md#obj-and-stl) and the README: what Blender 5.2's
  OBJ and STL exporters write for decals (OBJ needs Flatten Decals and an unpacked image; STL
  carries no color).

## 0.7.0 (2026-12-01)

- **Flatten for other programs** (#11). blender-3mf-io 2.7.7-fork.20 bakes each part's decals into
  one ordinary texture when it exports (*Layered Textures: Flatten*, its default), so SmartStream,
  Netfabb and Rhino, which show one layer of a layered 3MF, show the decals; the scene keeps its
  layers. The baking code is shared: `decal_press/flatten.py` is the same file in both add-ons.
- **Flatten Decals** button in the panel: does the same in the scene (one image, one UV map, one
  material per part), for other formats or to look at the result. Undo brings the decals back.
  Works on any base (color, texture, several materials) and any number of decals, overlapping
  included; text keeps its print resolution.
- Notes: the panel says when 3MF export will flatten an object's decals; the 3MF export dialog
  says what happens to them (flattened, or kept as layers that Netfabb and SmartStream show as one
  layer).
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) and a README section: what each program we tested
  shows, and when to keep layers.
- A file exported with Flatten and imported again no longer reports its decals as "not found":
  the panel says they were flattened on export.

## 0.6.0 (2026-11-30)

- **Decals stay editable through a 3MF round trip** (#20). Each object keeps its decals' settings
  in one 3MF metadata entry, `dp:decals`, which blender-3mf-io (2.7.7-fork.12 or later) exports
  on the part's `<object>` and imports again. After an import, each decal's image is found among
  the imported textures (by pixel hash, then texture path, then name) and becomes an editable
  decal with its settings, UV map and base material; nothing is redrawn until it's edited. Image
  decals get their picture back, cut out of the decal image (already keyed). Works for several
  parts in one build file. Strip Names & Metadata leaves the entry out; files from programs that
  drop object metadata (all tested so far) import as a plain texture layer.
- `adopt_imported()` for scripts: adopts decals from imported objects' metadata (it also runs by
  itself after an import).

## 0.5.2 (2026-11-26)

- **Decals repeated in MiniMagics and SmartStream.** Both readers repeat a texture outside its
  image whatever the 3MF tile style says, so a decal smaller than its faces (on a round face,
  scaled down, moved, or fitted around its text in 0.5.1) printed several times across the
  face. The decal's image now covers every face it's on, transparent around the decal
  (background-colored for Replace Material), so no UV falls outside it. Checked in MiniMagics
  23.5 and SmartStream 2.0 in the Windows VM.
- A warning when a text decal's faces are so large that the image drops below 12 px per mm.
- `decals_on(obj)` for other add-ons: an object's decals with their text, size and problems.

## 0.5.1 (2026-11-26)

Fixes:
- After opening another .blend, editing any text decal failed ("unknown fontid"): opening a file
  frees the fonts the add-on had loaded.
- With several objects in Edit Mode, only the active one got the decal; each now gets its own.
- An image painted in Blender wasn't packed, so its decal couldn't be redrawn after reloading.

Changes:
- Decals fit tightly around their text or image instead of filling the faces' clear area with
  transparent pixels, so the image's resolution goes to the content (sharper long text; logos
  no longer padded).
- Warnings when a decal is moved off its faces, and when an image decal has under 12 px per mm.
- Faster on dense meshes: moving a decal on a 1.3 million-face part went from 1.6 s to 0.19 s
  per step in Object Mode (2.0 s to 1.4 s in Edit Mode, which has to sync the mesh first). The
  mesh is read with numpy, through Blender's attribute API in Object Mode, and only the decal's
  own loops are written.
- tests/blender/check_export.py checks what blender-3mf-io writes for layered, overlapping and
  Replace decals.
- The manifest's website points to the renamed repo, blender-decal-press.

## 0.5.0 (2026-11-24)

Fixes, from a bug hunt over 8 shapes, 4 sizes (2 to 2000 mm) and 6 transforms (scale applied and
not, non-uniform, rotated, mirrored):
- Decals showed on every face of an object without a material slot (a fresh primitive, many
  imported parts), mirrored and upside down on the back. Faces with a material index past the
  last slot did the same. On a cube it didn't add at all.
- A decal added over part of another one moved the first one's UVs.
- A failed Add left a half-made decal and the faces reassigned.
- Remove left an extra slot, the emptied material and the UV map behind, and worked on the active
  object only.
- Undo brought back a decal's text but not its image.
- Small decals were blurry (a 2 mm face got a 40 px image) and the image could be slightly stretched.

Changes:
- No Resolution setting: text is drawn at 48 px/mm (two texels per 600 dpi printhead dot), at
  least 256 px on the short side, so it looks the same on a 2 mm face and a 200 mm one.
- Size: *Fill* (with Scale) or *Letter Height* in mm. The panel shows the letter height and warns
  under 2 mm.
- Decals are drawn in Solid shading (Overlays > Objects > Decals turns it off).
- The panel sits right under the material slots, lists every decal on the object, and has a
  Select Faces button per decal. Preferences: *Panel* (Material Properties or Sidebar) and
  *Sidebar Tab*.
- Notes in the panel when the mesh is shared by several objects, and when a modifier moves the
  surface under the decals.
- *Rotate 90°* is now *Other Side*.
- Faster: text is measured once and redrawn only when it changes (a color change on a 20 mm label
  went from 109 ms to 4 ms); images are packed when the file is saved.

## 0.4.0 (2026-11-10)

Renamed Decal Press; panel in the Material tab; Nunito ExtraBold; fit into the largest clear area,
oriented by the faces' straight sides; Offset, Rotation and Scale.

## 0.1.0 to 0.3.0 (2026-11-09)

Text decals on selected faces (0.1.0, as Face Label), layered and image decals (0.2.0, as Print
Decals), bundled font with fallbacks and Replace Material's background (0.3.0).

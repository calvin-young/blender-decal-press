# Decal Press

A Blender add-on that puts text or an image on selected faces as a texture, for full-color 3D
printing (e.g. HP MJF 580): legible labels and logos with no embossing or engraving.

![Decal Press under the material slots, with text decals drawn in Solid shading](docs/images/material-tab.png)

## Features

- **Place in Object Mode:** click on a part to put a label there at its letter height, or drag a
  box over the part for its size, with a live outline on the surface. No face selection needed;
  the faces under the label are picked for you. Selecting faces in Edit Mode still works.
- **Text decals** that redraw as you type, sized to fill the faces or to a **letter height** in
  mm. Always sharp at print resolution, on a 2 mm face or a 200 mm one, with a warning for letters
  under 2 mm. Bundled Nunito ExtraBold font, or any TTF/OTF.
- **Image decals** from a file or a loaded image, with one color made transparent (tolerance and
  softness), e.g. to drop a white background.
- **Layered over the material** by default: the faces keep their own color or texture and the decal
  sits on top, so it stays editable.
- **Flattened for older programs:** [blender-3mf-io](https://github.com/calvin-young/blender-3mf-io)
  (2.7.7-fork.20 or later) bakes each part's decals into one ordinary texture when it exports
  (*Layered Textures: Flatten*, its default), which every program we tried shows; the scene keeps
  its layers. **Flatten Decals** in the panel does the same in the scene.
- **Export OBJ** with the decals baked into a texture next to the file, in one step. Blender's
  own OBJ export leaves decals out. The scene isn't changed.
- **Fits awkward faces:** the decal goes in the largest clear area inside the selection (round,
  triangular, L-shaped, curved), lined up with the faces' straight sides. **Offset**, **Rotation**
  and **Scale** adjust it afterwards.
- **Visible in every shading mode,** including Solid, so no part gets printed with a decal nobody
  saw. The panel lists every decal on the object.
- Everything is packed into the .blend and survives saving and undo.
- **Still editable after a 3MF round trip** with blender-3mf-io, when exported with *Layered
  Textures: Keep Layers*: the settings travel in each part's 3MF metadata, so an exported part
  imported again has its decals back, ready to edit. Files saved by programs that drop the metadata
  still import with the decal as a printable texture layer, just not editable.

![Decals on a cylinder cap, an L-shaped plate, a triangle, Suzanne, a sphere and a turned, scaled one](docs/images/shapes.png)

## Install

Download the zip from [Releases](https://github.com/calvin-young/blender-decal-press/releases), then in
Blender: *Edit → Preferences → Get Extensions → ⌄ → Install from Disk*.

## Use

1. *Properties → Material* tab → **Decal Press** panel (right under the material slots) → *New
   Decal*: pick **Text** and type, or **Image** and pick or open one.
2. Put it on the part, in either mode:
   - **Object Mode:** **Place Decal** (or the *Place Decal* tool in the 3D Viewport's toolbar),
     then click on the part for a label at *Letter Height*, or drag a box over the part for the
     label's size. An orange outline shows where it lands; a tick marks its top. **R** turns it
     by 15° (Shift+R back), the wheel turns it while dragging, Ctrl+Wheel changes the letter
     height, Enter places it at the cursor, Esc or right-click cancels. The label reads upright as
     you see it, snapped to the part's straight sides; it goes on the faces under it that face the
     same way (up to 45°), and stops at sharper edges, holes and the part's border. One undo step.
   - **Edit Mode:** select the faces, then **Add Decal**. The decal fits into them.
3. The panel lists the object's decals: edit text, color, font and margin; for images, **Remove
   Color**. Changes redraw in place. The arrow button selects a decal's faces.
4. Place it: **Fit** (*Clear Area*, or *Whole Selection* to fill the rectangle around the faces),
   **Other Side** to run it along the faces' other side, **Size** (*Fill* with a Scale, or *Letter
   Height* in mm), then **Offset** (mm) and **Rotation**. **Refit** after editing the geometry;
   **×** removes the decal. A placed decal keeps its spot and has **Fit to Faces** instead of
   *Fit*, to fit it into its faces like an Edit Mode decal.

Export with *File → Export → 3D Manufacturing Format (.3mf)* from blender-3mf-io. Leave
*Layered Textures* on *Flatten* unless the file goes back into Blender for editing, or to a
program that blends layers (see below). For OBJ, use **Export OBJ…** in the panel's *Older
Programs and OBJ* section.

Preferences can move the panel to a tab in the 3D Viewport's sidebar instead. *Overlays → Decals*
hides them in Solid shading.

## Opening in other programs

Many programs show only one layer of a layered 3MF, so a layered decal can look gray or missing.
Flattened, it's an ordinary texture. Results from our tests (details and dates in
[docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)):

| Program | Layered decals (*Keep Layers*) | Flattened (*Flatten*, the default) |
|---|---|---|
| HP SmartStream 3D Build Manager 2.0 | decal faces gray (one layer) | plain textures shown; flattened file not yet opened |
| Autodesk Netfabb 2021.1 | one layer, no blend | plain textures shown; flattened file not yet opened |
| Materialise MiniMagics 23.5 | shown correctly | plain textures shown |
| Microsoft 3D Builder | blended (synthetic file) | plain textures shown |
| Rhino 8 | one layer | plain textures shown |
| OrcaSlicer, PrusaSlicer | untested | untested |

Blender's own OBJ and STL exporters (Blender 5.2, tested by re-importing into Blender):

| Format | Decals as they are | After *Flatten Decals* |
|---|---|---|
| OBJ | lost: decal faces get the plain base color | shown with Decal Press's **Export OBJ…** |
| STL | no color at all | no color at all |

For OBJ, use **Export OBJ…** in the Decal Press panel: it bakes each part's decals into a PNG
next to the .obj and leaves the scene as it was. Blender's own OBJ export writes only images that
are files, linked straight into Base Color, so it leaves decals out (its dialog says so).

Use *Keep Layers* only to edit the decals again after importing the file into Blender, or for
files whose label layers are swapped later in Magics. Nothing exported by Decal Press has been
printed yet; layered files print on the Jet Fusion 580 when sent through the printer's API (a
user's report).

## When to flatten

Flattening bakes a part's decal layers into one ordinary texture. You only need it for programs
that can't show layers, and for OBJ:

| You're... | Flatten? |
|---|---|
| Still working in Blender, or saving the .blend | No: decals stay editable layers |
| Exporting 3MF for an older program that shows one layer (SmartStream, Netfabb, Rhino, any program not tested) | Nothing to do: the 3MF export flattens by default |
| Exporting 3MF to come back into Blender, for a Magics workflow that swaps label layers, or sending a layered 3MF to the printer through its API | No: export with *Keep Layers* |
| Exporting OBJ | Use **Export OBJ…** in the panel (it flattens a copy) |
| Exporting STL | STL has no color: use 3MF or OBJ |
| Using another exporter, or checking what the flattened texture looks like | **Flatten Decals** in the panel; undo brings the decals back |

The panel's *Older Programs and OBJ* section has both buttons, and its **?** opens this section.
The add-on's interface doesn't name other programs; the tests behind this table are in
[docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Blender's limit of 8 UV maps

Blender allows at most 8 UV maps on a mesh, and each decal needs one of its own. The part's own
UV maps count too, so a part with one UV map (most parts) holds **7 decals**. Decals on another
part don't count.

- With one decal left, the panel says so above *Add Decal* / *Place Decal*.
- At the limit, *Add Decal* and *Place Decal* stop with a message and offer **Flatten Decals**,
  which bakes the part's decals into one texture and frees their UV maps. New decals then layer
  over that texture as usual. Flattened decals are no longer editable (undo brings them back),
  so flatten when the decals you have are final.
- Other ways to make room: remove a decal, or a UV map the part doesn't need (Object Data
  properties > UV Maps).

Planned: decals on different faces sharing a UV map, so the limit would only apply to decals
stacked on the same faces ([#29](https://github.com/calvin-young/blender-decal-press/issues/29)).

## How it works

Each decal is its own image (`Decal_<text>`, the name the 3MF texture gets), packed into the .blend
with its settings. By default the selected faces get a copy of their material in which a Mix node
(factor = the decal's alpha) blends the decal over the Base Color, read through its own UV map
(`UVMap Layer 1`, ...). [blender-3mf-io](https://github.com/calvin-young/blender-3mf-io)
exports that as a layered 3MF (`multiproperties`) with *Keep Layers*, or flattens it. Faces that
had no material get a white one first, so a part without a material prints white around its
decals. Decals made with *Replace Material* in 0.9.0 and earlier become layered decals when the
file is opened.

Flattening (`decal_press/flatten.py`, an identical copy of which is in blender-3mf-io) gives every
face an island in one new image: decal faces at their decal's own resolution, so the pixels are
copied one to one, textured faces at their texture's, and plain-colored faces a small swatch. Each
texel is sampled and blended as Blender's nodes do, so the result renders like the layers. No
render engine is involved, so it's quick and works headless.

Each object also keeps its decals' settings as one 3MF metadata entry (`dp:decals`, namespace
`urn:decal-press`), which blender-3mf-io writes on the part's `<object>`. After an import, Decal
Press finds each decal's image among the imported textures (by its pixels, then by name) and makes
it a decal again. *Strip Names & Metadata* leaves the entry out.

The UVs are a flat projection along the selection's average normal, so a strongly curved selection
stretches the decal where the surface turns away. See [docs/DECISIONS.md](docs/DECISIONS.md) for
how the fit works and why. Text is drawn with Blender's own `blf` module. 1 Blender unit = 1 mm.

## Status

0.11.0, in development. Tested on Blender 5.2.3 only; declared for 4.5 and newer (`blf.bind_imbuf`
first appears in the 4.5 release notes), but 4.5 is untested
([issue](https://github.com/calvin-young/blender-decal-press/issues)). Not yet printed from a file
exported by this add-on. Version history: [CHANGELOG.md](CHANGELOG.md).

Written almost entirely by Claude (Anthropic) in Claude Code; Calvin Young sets the direction,
tests it and polices the interface. See [docs/PROMPT_STATS.md](docs/PROMPT_STATS.md).

## Roadmap

Planned and open work is in the [open enhancement issues](https://github.com/calvin-young/blender-decal-press/issues?q=is%3Aopen+label%3Aenhancement). Longer design notes are in [docs/proposals/](docs/proposals/) and [docs/VISION.md](docs/VISION.md). Why things are built the way they are, and what was tried and dropped: [docs/DECISIONS.md](docs/DECISIONS.md).

## Contributing

Issues and finished, tested pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
AI agents: start with [AGENTS.md](AGENTS.md).

## License

GPL-3.0-or-later. The bundled Nunito font is under the SIL Open Font License
(`decal_press/fonts/OFL.txt`).

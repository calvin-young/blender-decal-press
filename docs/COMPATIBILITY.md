# Opening decal files in other programs

What other programs show of a part with Decal Press decals, exported as a 3MF with
[blender-3mf-io](https://github.com/calvin-young/blender-3mf-io), and what Blender's own OBJ and
STL exporters write ([below](#obj-and-stl)). The short version is in the
[README](../README.md#opening-in-other-programs). Everything here is what a program shows on
screen; nothing exported by Decal Press has been printed yet (issue #10).

## Two ways a decal can be written

- **Layered** (*Layered Textures: Keep Layers* in the 3MF export dialog): the decal is a texture
  layer over the faces' own color or texture (`multiproperties`, blended with `mix`). This is how
  Decal Press keeps decals in Blender, and the only form that stays editable after importing the
  file into Blender again ([DECISIONS D-015](DECISIONS.md)).
- **Flattened** (*Layered Textures: Flatten*, the exporter's default since 2.7.7-fork.20, or the
  **Flatten Decals** button): each part gets one ordinary texture, one UV map and one material
  with the decals baked in. Every reader that shows textures shows it.
- *Replace Material* decals (Advanced) are already plain textures on their faces.

## What each program shows

| Program (version) | Layered decal | Plain texture (flattened, Replace) | Source |
|---|---|---|---|
| HP SmartStream 3D Build Manager 2.0 | **Decal faces gray**: it shows one layer, without blending | Shown, including Replace decals | Decal Press files, Windows VM, 2026-11-26; blender-3mf-io reader table, 2026-11-04 |
| Autodesk Netfabb 2021.1 | **One layer, no blend**. Re-exporting a layered part from Netfabb writes `multiply`, so a transparent label turns black | Shown | blender-3mf-io reader and writer tables, 2026-11-04 (synthetic files); the owner confirmed Netfabb can't handle transparent labels (2026-11-05) |
| Materialise MiniMagics 23.5 | Shown correctly: layered, overlapping and no-material decals | Shown, including Replace decals | Decal Press files, Windows VM, 2026-11-26 |
| Microsoft 3D Builder | Blended | Shown | blender-3mf-io reader table, synthetic files, 2026-11-04; no Decal Press file opened |
| Rhino 8 | One layer only | Shown | blender-3mf-io reader table, synthetic files, 2026-11-04 |
| Open CASCADE CAD Assistant | File refused | File refused | blender-3mf-io reader table, 2026-11-04 (refuses many files; cause unknown) |
| OrcaSlicer, PrusaSlicer | Untested | Untested | |
| HP Jet Fusion 580 (printing) | Layered files print when sent through the printer's API (the owner's report, not a Decal Press file) | Untested | Owner, 2026-11-09 |

A flattened Decal Press file hasn't been opened in SmartStream, Netfabb, MiniMagics or 3D Builder
yet. It is an ordinary texture, the kind every row above except CAD Assistant shows, so it is
expected to work; opening one in the Windows VM is a follow-up.

Both MiniMagics and SmartStream repeat a texture outside its image whatever the file's tile style
says. Decal Press keeps every texture coordinate inside its image (0.5.2, DECISIONS D-014), and a
flattened image's coordinates are inside it too.

## OBJ and STL

Blender 5.2.3's built-in exporters (*File → Export → Wavefront (.obj)* and *STL*), which Decal
Press can't change. Tested on 2026-12-01 with synthetic parts (a text, an image and a Replace
decal on a colored cube; a text decal over a texture; a Replace decal alone), each exported as it
is and after **Flatten Decals**, with every *Path Mode*; the .mtl read by hand and the files
imported back into Blender. No other program has opened these files yet.

**OBJ** writes one texture (`map_Kd`) per material, and only when two things hold:

- an Image Texture node is linked **straight** into the Principled BSDF's Base Color. A layered
  decal's material blends through a Mix node, so it gets no texture at all: its faces come out
  in the plain base color (`Kd`), and on a textured part they lose the base texture too;
- the image is a **file on disk**. Decal Press's images (decals and flattened images alike) live
  only in the .blend, packed or never saved, so the .mtl gets no `map_Kd` for them in any Path
  Mode (Auto, Copy, Absolute), not even for a Replace decal, and the exporter doesn't warn.

It also writes only the active UV map, so each decal's own UV map (`UVMap Layer 1`, ...) is
dropped. Flatten Decals makes its `Flattened` UV map the active one, which is what OBJ needs.

What works: Decal Press's **Export OBJ…** (0.9.0, in the panel's *Older Programs and OBJ*
section). It flattens a copy of each part with decals, saves the image as a PNG, and runs
Blender's OBJ exporter with *Path Mode: Copy*, so `<part>.png` lands next to the .obj (letters,
digits, `-` and `_` only: some OBJ readers stop at a space); then the scene is put back as it
was. The re-imported OBJ renders like the decal layers in Blender (Cycles, mean difference under
1/255, front, top and side; `tests/blender/check_obj.py`). By hand, the same result comes from
**Flatten Decals**, *File → External Data → Unpack Resources*, then export with *Path Mode: Copy*.

| Exported as OBJ | Decal faces after re-import into Blender |
|---|---|
| Layered decals, as they are | plain base color, no texture |
| Replace decal, as it is | plain gray: no texture written |
| Flatten Decals, image still packed | the whole part plain gray: no texture written |
| Flatten Decals, then Unpack Resources | the flattened texture, renders like the layers |
| Decal Press's Export OBJ… | the flattened texture, renders like the layers; scene unchanged |

**STL** has no color at all: Blender's binary STL leaves every triangle's attribute bytes at 0,
there's no color option, and a re-import brings back geometry only (no material, UV map or color
attribute). Decals, layered or flattened, are lost.

## Recommendations

- **Default: Flatten** (leave the export dialog as it is). Right for SmartStream, Netfabb, Rhino,
  and any program not listed.
- **Keep Layers** when the file comes back into Blender and the decals should still be editable,
  or for a Magics workflow that swaps label layers later (placeholder textures). MiniMagics shows
  layered decals correctly.
- Don't pass a layered file through Netfabb on its way to the printer: its export turns
  transparent labels black.
- **OBJ:** use Decal Press's **Export OBJ…** (see [above](#obj-and-stl)); Blender's own OBJ
  export leaves the decals out.
- **STL** carries no color: use 3MF (or OBJ, as above) for anything with decals.
- **Flatten Decals** (the panel button) bakes the decals in the scene itself: for another
  exporter, or to look at the result. Undo brings the decals back.
- **No flattening** to keep working in Blender, or for programs and printers that read layered
  3MF (MiniMagics; the 580 through its API, by the owner's report).
- The Decal Press panel says when an object has decal layers. The 3MF, OBJ and STL export dialogs
  show a note from Decal Press with what will happen to them.

## How the flattened image is made

[DECISIONS D-016](DECISIONS.md). In short: one atlas per part; decal faces keep their decal's
resolution (pixels copied one to one), textured faces keep their texture's, plain colors get a
swatch; each texel is sampled and blended as Blender's Image Texture and Mix nodes do. The test
`tests/blender/check_flatten.py` renders parts before and after (Cycles) and requires the renders
to match.

# Opening decal files in other programs

What other programs show of a part with Decal Press decals, exported as a 3MF with
[blender-3mf-io](https://github.com/calvin-young/blender-3mf-io). The short version is in the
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

## Recommendations

- **Default: Flatten** (leave the export dialog as it is). Right for SmartStream, Netfabb, Rhino,
  and any program not listed.
- **Keep Layers** when the file comes back into Blender and the decals should still be editable,
  or for a Magics workflow that swaps label layers later (placeholder textures). MiniMagics shows
  layered decals correctly.
- Don't pass a layered file through Netfabb on its way to the printer: its export turns
  transparent labels black.
- **Flatten Decals** (the panel button) bakes the decals in the scene itself: for formats other
  than 3MF (OBJ, GLB), or to look at the result. Undo brings the decals back.
- The Decal Press panel says when an object has decal layers, and blender-3mf-io's export dialog
  shows a note from Decal Press with what will happen to them.

## How the flattened image is made

[DECISIONS D-016](DECISIONS.md). In short: one atlas per part; decal faces keep their decal's
resolution (pixels copied one to one), textured faces keep their texture's, plain colors get a
swatch; each texel is sampled and blended as Blender's Image Texture and Mix nodes do. The test
`tests/blender/check_flatten.py` renders parts before and after (Cycles) and requires the renders
to match.

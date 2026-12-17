# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository.
The human-facing overview is in [README.md](README.md).

## Project at a glance

- **What it is:** a Blender add-on that puts text or image decals on selected faces as textures,
  layered over the faces' material (layered 3MF, or flattened into one texture), for full-color
  printing.
- **Status:** in development (0.12.0, 2026-12-17). Tested on Blender 5.2.3 only.
- **Runs in:** Blender 4.5+ as an extension (`decal_press/blender_manifest.toml`).

## Setup, test, package

- **Install for development:** `ln -s "$PWD/decal_press" ~/.config/blender/<version>/extensions/user_default/decal_press`,
  then enable "Decal Press" in Preferences > Add-ons.
- **Checks (run before every build):** `blender -b --factory-startup --python tests/blender/check_decals.py`
  adds text decals on 8 shapes x 4 sizes x 6 transforms, with and without materials, and checks
  that only the selected faces show them, not mirrored or upside down, not stretched, with enough
  pixels; then sequences (overlap, remove, undo-free leftovers, letter height, save and reopen,
  panel location). About 75 s. Exit status 1 on any failure.
- **Place Decal:** `blender -b --factory-startup --python tests/blender/check_place.py`: the
  Object Mode placer's core with hand-built views (orthographic, perspective, slanted) on a cube,
  a 1M-triangle grid (prints timings), a cylinder, a sphere, edges and corners, a box off the part
  and over a hole, several objects, a text object, a linked duplicate, scaled, turned and mirrored
  objects, Fit to Faces and Remove. About 15 s.
- **UV map limit:** `blender -b --factory-startup --python tests/blender/check_uv_limit.py`: fills
  parts to Blender's 8 UV maps (#23): decals left, the panel note, Add and Place refused with a
  Flatten Decals message, the part's own maps counting, Flatten freeing maps, a leftover map
  reused, Refit of a decal whose map is gone. About 10 s.
- **Window checks:** `tests/blender/window.sh check_undo.py` (undo restores pixels; needs a real
  window) and `tests/blender/window.sh screenshots.py --out DIR` (front, back, Solid, the panel).
  `WINDOW_ARGS=--enable-event-simulate tests/blender/window.sh window_place.py --out DIR` drives
  Place Decal with simulated mouse and keys (button, drag, undo/redo, Esc, Enter, Ctrl+Wheel, the
  toolbar tool on a cylinder) and saves screenshots of the previews and results.
  Use `flock /tmp/dp-blender-gui.lock` around window runs when other sessions use the desktop.
  `window.sh` uses a throwaway user config so no splash covers the view.
- **Shape renders:** `blender -b --factory-startup --python tests/blender/shapes.py` renders decals on
  awkward synthetic shapes to `~/decal_press_tests/`. Look at the images; nothing judges them.
- **3MF export check:** `MF=<folder with io_mesh_3mf> blender -b --factory-startup --python
  tests/blender/check_export.py`, with the fork's layered-texture export (e.g. `git -C
  ~/dev/blender-3mf-io archive test-all-prs io_mesh_3mf | tar -x -C /tmp/mf`). Checks the XML.
- **3MF round trip:** `MF=<same folder> blender -b --factory-startup --python
  tests/blender/check_roundtrip.py`: text, image and placed decals exported and imported again
  come back editable (settings, pixels, nothing redrawn) and the same edit before and after gives
  the same pixels and UVs; several parts in one build; Strip Names & Metadata; a file whose
  metadata was dropped. About 15 s.
- **Flatten:** `[MF=<same folder>] blender -b --factory-startup --python tests/blender/check_flatten.py`:
  text and image decals, a textured base, overlapping decals; renders each part (Cycles)
  before and after Flatten Decals and requires them to match; one image, material and UV map left;
  with MF, exports (also an unflattened part through the exporter's Flatten), imports and compares
  again. About 30 s. `OUT=` keeps the renders. `check_export.py` and `check_roundtrip.py` export
  with *Keep Layers* (fork.20 flattens by default).
- **Export OBJ:** `blender -b --factory-startup --python tests/blender/check_obj.py`: parts with
  text and image decals, a textured base, a linked duplicate and a plain part, in a file
  never saved; checks the .mtl and PNGs, that the scene is unchanged, Selected Only from Edit Mode,
  and that the re-imported OBJ renders like the layers (Cycles). About 20 s. `OUT=` keeps the files.
  `window.sh check_undo.py` also checks undo after Export OBJ.
- **Old files:** `[MF=<same folder>] blender -b --factory-startup --python tests/blender/check_legacy.py`:
  opens `tests/blender/fixtures/replace-0.9.0.blend` (Replace Material decals made by 0.9.0;
  `make_replace_fixture.py` remakes it) and checks they became layered decals that edit, save,
  reopen and Remove cleanly; with MF also imports `replace-0.9.0.3mf`. About 5 s.
- **Build a zip:** `cd decal_press && zip -r ../decal_press-<version>.zip . -x "__pycache__/*"`.
  Bump `version` in the manifest first.

## Layout

```
decal_press/__init__.py   everything: drawing (blf), settings on the Image, materials, UV fit, operators, panel
decal_press/place.py      Place Decal's geometry: ray casts, the frame, the faces under a box
                          (bpy, mathutils, numpy; no Decal Press imports). The operator, tool
                          and drawing are in __init__.py
decal_press/flatten.py    Flatten (bpy and numpy only); an identical copy is in blender-3mf-io
                          (io_mesh_3mf/export_3mf/flatten.py): change both together
decal_press/fonts/        Nunito ExtraBold (static instance of the variable font, OFL)
tests/blender/            check_decals.py (asserts), check_place.py (placer core),
                          window_place.py (placer in a window, simulated input),
                          check_export.py (3MF XML, needs the 3MF fork),
                          check_roundtrip.py (export + import, needs the 3MF fork),
                          check_flatten.py (Flatten, renders before and after),
                          check_obj.py (Export OBJ, renders the re-imported OBJ),
                          check_legacy.py (files from 0.9.0; fixtures/ holds them),
                          check_uv_limit.py (the 8 UV map limit, #23),
                          check_undo.py and screenshots.py (real window, run through window.sh),
                          shapes.py (renders)
docs/                     DECISIONS.md, COMPATIBILITY.md (what other programs show), PROMPT_STATS.md,
                          images for the README
```

## Conventions

- 1 Blender unit = 1 mm.
- A decal's settings live on its Image (`Image.decal_press`), so they travel with the packed image.
- The layered node pattern (Mix RGBA factor = texture alpha, A = below, B = decal, UV Map node,
  extension CLIP) is what blender-3mf-io's `layers.py` recognizes. Change both together.
- Property updates: content changes find the fit again (`_on_content`), placement only rewrites
  UVs (`_on_place`), size changes rewrite UVs and redraw (`_on_scale`), looks only redraw
  (`_on_change`).
- Every face has a real material slot before a decal slot is added (`_prepare_slots`), and empty
  slots get the shared *White* material (`WHITE_KEY`, D-020; Remove gives them back); each decal
  has its own UV map; Remove leaves no slots, materials or UV maps behind. Tests check this.
- Images are packed on save (`save_pre`), not on every change. Undo restores settings but not
  pixels, so `undo_post` redraws decals whose settings no longer match what was drawn (`_drawn`).
- Fitting reads the mesh with numpy (`_mesh_array`): through the attribute API in Object Mode
  (10-80x faster than the legacy collections), through the legacy ones in Edit Mode, where
  `mesh.attributes` shows the edit mesh's layers instead of the synced mesh.
- Every decal UV lies inside its image: the image covers the faces' extent (`canvas`) and the
  decal is pasted into it (`_compose`). Readers repeat textures outside the image. Tests check it.
- Text resolution: 48 px/mm (two texels per 600 dpi printhead dot), at least 256 px short side,
  at most 8192 px a side and 16 MP (DECISIONS D-009).
- Each object's `dp:decals` custom property (blender-3mf-io's metadata format) mirrors its decals'
  settings for the 3MF round trip; `sync_metadata` rewrites it after every change, and
  `adopt_imported` turns imported textures back into decals (DECISIONS D-015). A new setting is
  carried automatically; add it to `_NOT_SAVED` if it's derived or UI state.
- SPDX `GPL-3.0-or-later` header on every source file.
- UI/UX matters more to the maintainer than code style.

## Where knowledge lives

Work moves between sessions and assistants, so anything a future session needs is written into this
repo and pushed. Current state and next steps go here, the reasons behind decisions go in
`docs/DECISIONS.md`, bugs and planned features go in GitHub Issues.

## State and next steps

**Current (2026-12-11): version 0.11.0** (labels other add-ons keep up to date; Replace Material removed, D-021). The bullets below are older notes; CHANGELOG.md is the version history. Roadmap: open `enhancement` issues (#24 QR and per-copy labels, #25 shared decals, #26 procedural textures) and `docs/proposals/`.

**Unreleased (2026-12-02, owner's decisions):** a part without a material turns White on every
face when it gets a decal (D-020); Replace Material is removed and old Replace decals are
converted to layered decals on opening or import (D-021, fixes #15). Investigation for the owner
the same day (Windows VM, synthetic cubes): SmartStream 2.0 shows textures only, so base materials
of any color and uncolored faces all show its default gray, and layered parts are gray all over;
flattened parts show correctly in SmartStream and Netfabb 2027. Not yet opened in MiniMagics or
3D Builder (the machine restarted and the VM card went back to Linux before those runs).

Updated 2026-12-01 (0.9.0, Export OBJ and the "Older Programs and OBJ" section).

- **Version:** 0.9.0, pre-release on GitHub. History in [CHANGELOG.md](CHANGELOG.md).
  VISION's milestone numbers are names: 0.6.0 shipped the round trip (#20), 0.7.0 Flatten (#11,
  VISION "0.6"), 0.8.0 Place Decal (#21); Placement (VISION "0.7", #12) is next.
- **Export OBJ (0.9.0, DECISIONS D-019):** the panel's *Older Programs and OBJ* section has
  *Flatten Decals*, *Export OBJ…* (flattens copies, PNG per part next to the .obj, scene
  untouched) and a ? button to the README's *When to flatten*. The UI names no other program; the
  docs do. Not tried by the owner; an OBJ from it not yet opened outside Blender.
- **Flatten (0.7.0, #11 closed, DECISIONS D-016):** done in the 3MF exporter first (owner,
  2026-12-01): blender-3mf-io 2.7.7-fork.20, branch `flatten-layered-textures` (from
  `layered-textures`, merged into `test-all-prs`), *Layered Textures: Flatten* by default. The
  button stays as an option. Not tested: a flattened file opened in SmartStream, Netfabb,
  MiniMagics or 3D Builder (Windows VM), or printed; the owner on real parts.
- **3MF round trip (0.6.0, #20):** needs *Keep Layers* since fork.20. The fork prints "Object ...
  refers to material collection N with index 0 which doesn't exist" on some imports; harmless (a
  fork issue, not reported yet).
- **Place Decal, Object Mode (#21, DECISIONS D-017, 0.8.0):** click for a label at Letter
  Height or drag a box; panel button and Object Mode toolbar tool; live outline on the surface;
  R/wheel turn, Ctrl+Wheel letter height. A placed decal stores its frame in the object's space
  (`placed`, `place_*`); the fit uses it instead of the clear-area search. Faces are picked once at
  placement (45°, connected, under the box). Next for #12: re-pick faces when a placed decal moves
  (On Surface), a hover preview for the tool, dragging a placed decal to move it. Not yet tried by
  the owner, or on real parts.
- **Builds:** every build gets a version bump, an annotated tag, a GitHub pre-release with the zip,
  a new download link on the Workbench row (ai-context, topics/workstation.md) and the zip sent to
  the owner first. Before a build, run `check_decals.py`, `check_place.py`, `window.sh
  check_undo.py`, `window.sh window_place.py`, `window.sh screenshots.py` (look at them),
  `check_export.py`, `check_roundtrip.py`, `check_flatten.py`, `check_obj.py`, `check_legacy.py` and `check_uv_limit.py`, then install the zip in a fresh
  config (`BLENDER_USER_CONFIG`/`BLENDER_USER_EXTENSIONS` in a temp folder, `blender --command
  extension install-file`, `addon_utils.enable(..., default_set=True)`) and add a decal.
- **Repo:** `calvin-young/blender-decal-press` (renamed from `decal-press`; git follows the
  redirect, `gh` needs the new name).
- **Milestone 0.5 "Trustworthy" (VISION.md):** done except a real print. 0.5.0 fixed the owner's
  "projected through, inverted on the back" (objects with no material slot) and five more bugs,
  and delivered the 2026-11-11 feedback; 0.5.1 tight fit, font fix after opening a file,
  multi-object Add, numpy fitting; 0.5.2 images cover all their faces (D-014), `decals_on(obj)`.
- **Readers (#10, tested 2026-11-26 in the Windows VM):** MiniMagics 23.5 shows layered, Replace,
  overlapping and no-material decals correctly. SmartStream 2.0 shows Replace decals; layered
  decal faces show gray (it shows one layer; the owner says layered files print on the 580 through
  the printer's API). Both repeat textures outside the image whatever `tilestyle` says, hence
  D-014. **Still open on #10: print a decal on the 580** (needs the owner). Test files come from
  `OUT=~/decal_press_tests/export check_export.py`; the VM helpers are in
  ai-context `tools/windows-vm/reader-benchmark/` (copy to a scratchpad, fix the paths).
- **Owner's answers (2026-11-23, DECISIONS R-010, D-009):** Flatten/Placement order is ours;
  sharp text first, image size won't matter; Dual Tone is a real target (5600 now, 1200 in about
  a year); the 580 and Dual Tone resolve the same (600 dpi head, bleed to about the PA 12 grain,
  55-60 um per HP); smallest text about 2 mm; build orientation doesn't change color.
- **Open issues:** #10 (580 print), #12 two placement modes (next; #21's placer is its first
  slice, closed), #13 API for Bucket Builder's labeled copies (0.8; Bucket Builder may get in touch about
  2D labels; `decals_on` exists), #14 Dual Tone (0.8), #16 linked duplicates share decals, #17 speed (Edit Mode on dense
  meshes is the slow case: 1.4 s per step at 1.3M faces; a cache of the decal's corners would
  fix it), #18 Blender 4.5 untested.
- **Suggested next steps:** the owner tries Place Decal; the owner's test on real parts (none
  yet); open a flattened file in the VM readers; #12 (On Surface: faces follow a moved decal);
  #17 Edit Mode cache.
- **Owner decisions pending:** keep the panel in Material Properties or the Sidebar after trying
  both (portfolio D3); the 580 print; Flatten as the exporter default for imported Magics files with placeholder
  layers (they need Keep Layers); whether Export OBJ should also appear in *File → Export*.
- **For other add-ons:** `decals_on(obj)` (in `__init__.py`) lists an object's decals with their
  text, size and problems, for Bucket Builder's export check (portfolio D6).
- [docs/AUDIT.md](docs/AUDIT.md) (2026-11-12) and [docs/VISION.md](docs/VISION.md) hold the review
  and the plan; AUDIT's bugs, P1, P3 and the four feedback items are done.
- Known limits: curved selections stretch (flat projection, AUDIT A1); Subdivision moves the
  surface under a decal by about 0.1 mm (D-011).

## Before you change things

- Read [docs/DECISIONS.md](docs/DECISIONS.md). The roadmap is in
  [GitHub Issues](https://github.com/calvin-young/blender-decal-press/issues).
- Update [docs/PROMPT_STATS.md](docs/PROMPT_STATS.md) at the end of each working session.

## Data

Tests and examples use synthetic geometry and generic names. Never commit real production or
customer data, real file paths, or fonts that can't be redistributed.

## Pull requests

Finish and test first, submit once, one logical change per PR, fill in the template including
**Requested vs. assumed**. AI-made commits end with `Co-Authored-By: Claude <model> <noreply@anthropic.com>`.

# Collaboration log

How this project was made with AI help, and how much of it the human steered. Counts and one-line
summaries only, never prompt text.

## Disclosure

- **Tools and models:** Claude Code on a dedicated development machine, Claude Opus 5.5.
- **How much is AI:** almost all. The AI writes the code, tests and docs and runs the tests; the
  maintainer reviews little of the code.
- **What the human did:** set the requirements, chose the name, tests builds on real parts, and
  polices the interface.
- **How AI work is marked:** commits made by the AI end with `Co-Authored-By: Claude <model>`.
- **Accountability:** the maintainer publishes and answers for everything in the repository.

## Steering tally

| Bugs found | UI tweaks | New features | Direction | Total |
|---|---|---|---|---|
| 3 | 10 | 11 | 12 | 36 |

## Sessions

| Date | Tool and model | Prompts | Steering lines | Notes |
|---|---|---|---|---|
| 2026-11-09/10 | Claude Code (workstation), Opus 5.5 | 6 | 13 | 0.1.0 to 0.4.0: text decals, layered and image decals, font, rename, fit on awkward faces, placement |
| 2026-11-11/26 | Claude Code (workstation), Fable 5.2 then Opus 5.5 | 6 (relayed by an orchestrating session) | 10 | Audit, vision, bug hunt, 0.5.0 to 0.5.2, reader test in the VM |
| 2026-11-30 | Claude Code (workstation), Opus 5.5 | 2 (relayed by an orchestrating session) | 2 | 3MF round-trip proposal (#20), then 0.6.0: editable decals after a 3MF import |
| 2026-11-30/12-01 | Claude Code (workstation), Opus 5.5 | 2 (relayed by an orchestrating session) | 3 | 0.7.0: Flatten in the 3MF exporter (fork.20) and as a button, compatibility notes, Object Mode placement investigated (#21) |
| 2026-12-01 | Claude Code (workstation), Opus 5.5 | 1 (relayed by an orchestrating session) | 2 | Place Decal in Object Mode (#21): click or drag a box, toolbar tool, scenario tests |
| 2026-12-01 | Claude Code (workstation), Opus 5.5 | 1 (relayed by an orchestrating session) | 2 | Notes reworded (compatibility first), OBJ and STL characterized, OBJ/STL dialog notes (0.8.0) |
| 2026-12-01 | Claude Code (workstation), Opus 5.5 | 1 (relayed by an orchestrating session) | 2 | 0.9.0: Export OBJ…, the Older Programs and OBJ section, a help link, When to flatten guide |
| 2026-12-02/03 | Claude Code (workstation), Opus 5.5 | 3 (relayed by an orchestrating session) | 3 | Faces without a material: 3MF and reader investigation (VM), White for parts with decals; Replace Material removed, old decals converted |

## Steering

Newest first, tagged with its kind (decide, correct, domain, tested, scope) and category (bug, ui,
feature, direction).

- 2026-12-02 [domain][direction]: SmartStream gives a part with no material an off-white/gray on the 580; asked how no-material faces are written and read.
- 2026-12-02 [decide][direction]: a part without a material that gets a decal turns 100% white on every face; color only where one is written.
- 2026-12-02 [decide][direction]: remove Replace Material, since Flatten Decals does its job better.
- 2026-12-01 [scope][ui]: two clear flatten paths (older 3MF programs; OBJ), with OBJ's unpack and Path Mode done for the user if possible.
- 2026-12-01 [scope][ui]: say in the UI that flattening is only for compatibility or OBJ, not for Blender or the printer API, with a help button to the docs.

- 2026-12-01 [scope][feature]: build the Object Mode placer, tried on a variety of scenarios, with the most intuitive interface.
- 2026-12-01 [scope][ui]: drag a box, like Alt+B, to set the label's rough bounds.
- 2026-12-01 [scope][feature]: OBJ can't be changed, so characterize Blender's OBJ exporter and recommend flattening before OBJ export.
- 2026-12-01 [correct][ui]: the reminder text should say first that flattening is for compatibility with other programs.
- 2026-12-01 [scope][feature]: can decals be applied without going into Edit Mode? (investigate, don't build yet)
- 2026-12-01 [decide][direction]: flatten primarily in the 3MF exporter, with the Decal Press button as an option.
- 2026-11-30 [scope][ui]: notes in the docs and UI that decals need flattening for programs like Netfabb, with recommendations.
- 2026-11-30 [decide][direction]: metadata for Decal Press is good; losing editability after Magics and other tools is acceptable.
- 2026-11-30 [scope][feature]: keep decals editable after a 3MF export and re-import with our own 3MF add-on, encoded in the 3MF without a hack.
- 2026-11-23 [domain][direction]: 580 and Dual Tone resolve the same: 600 dpi printhead, bleed to about the PA 12 grain; smallest text about 2 mm; orientation doesn't change color.
- 2026-11-23 [decide][direction]: Dual Tone is a real target (5600 now, 1200 in about a year).
- 2026-11-23 [decide][direction]: sharp text always comes first; image size won't be a problem.
- 2026-11-23 [tested][bug]: decals project through and show inverted on the backs of parts; not usable, mostly for text.
- 2026-11-12 [scope][feature]: keep an exact-faces placement mode beside placement on the surface, with a switch.
- 2026-11-12 [scope][feature]: a Flatten button baking layers into one texture, also as a 3MF export option.
- 2026-11-11 [scope][ui]: a panel location preference, the same in all the add-ons.
- 2026-11-11 [tested][bug]: decals invisible in Solid shading, so a part could print with a decal nobody saw.
- 2026-11-11 [correct][direction]: the Resolution setting shouldn't be needed; the same look at any size.
- 2026-11-11 [tested][feature]: images on Suzanne with Subdivision distort oddly.
- 2026-11-10 [scope][feature]: rotate, translate and scale a decal after placement.
- 2026-11-10 [tested][bug]: weird results on real parts that aren't planar or rectangular.
- 2026-11-10 [decide][ui]: the panel goes in the Material tab.
- 2026-11-10 [decide][ui]: ExtraBold looks best.
- 2026-11-10 [decide][direction]: "decal" in the name; Inkstamp too close to Inkscape; Decal Press.
- 2026-11-09 [correct][ui]: the sidebar is crowded; two-letter compact tabs are hard to scan.
- 2026-11-09 [decide][direction]: test on 5.2 only and adjust the compatibility claims.
- 2026-11-09 [scope][feature]: Replace background defaults to the existing material's color.
- 2026-11-09 [scope][feature]: bundle a font, with a failsafe when it won't load.
- 2026-11-09 [decide][ui]: default decal color pure black.
- 2026-11-09 [scope][feature]: image decals with a key color and fuzziness.
- 2026-11-09 [domain][direction]: layer the decal over the existing material instead of replacing it.
- 2026-11-09 [scope][feature]: the original brief: face text sized to height or width, live, packed for 3MF.

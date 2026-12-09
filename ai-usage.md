# How AI was used

## Models

- **Claude Opus 5.5, through Claude Code**: wrote nearly all of the code in this repository: the layer
  stack, the white traces and their corner routing, the blind vias, the drafted chip, the text and SVG
  handling, the 3MF and STL writers, the drawings, the renders, and these documents. It also ran the
  slicer tests, compared the output with earlier versions, and drew `logo.svg`.
- **The arm geometry** (`snowflake/arms.py`) started in an earlier Claude conversation, as a generator
  handed over for this work. Which model version wrote it was not recorded. It is used unchanged apart from
  its header.

## Constraints

- The owner (4o66) directed the work and made every design decision: the colors and layer stack, the
  trace routing, the two-layer gold, the three-layer chip legs, the chip's bevels and draft, the logo
  size, ironing every top surface, the back traces and blind vias, the maker's mark and its size, and the
  licenses. The AI proposed options and built what was chosen.
- The maker's mark is derived by code from the owner's master outline; the AI was not allowed to redraw
  or approximate it, only to simplify it as directed. The released file is that output, unchanged.
- The AI asked before anything outward-facing: pushing, creating repositories, publishing.
- The AI checked the printer's actual state before saying anything about it or acting on it, and never
  moved or heated it without being asked.

## Checks

- **Geometry**: `build.py` checks every color is a closed, oriented, valid solid, and warns when the chip
  art comes near the chip's edge or the pin-1 dot.
- **Maker's mark rule**: `build.py` recognizes 4o66's mark by its SHA-256 (wherever the file is copied),
  compares each color's volume with the published design, and stops if the design was changed, or the
  mark resized, while that mark is on. Tested: changing the text with the mark on stops the build, as do
  a resized mark and a renamed copy of it; the same text change builds with the mark off or with another
  SVG as the mark; an oversized mark warns that it reaches the back traces.
- **Renders**: coincident faces between the inlays and the board made green flicker along diagonal traces
  in the renders (a display artifact, not in the model); the renderer now resolves them, checked in
  close-ups.
- **Drawings**: the drawing's regions are checked against the solids' volumes (within 0.5 %), and every
  label against the geometry, the other labels and the other callouts' leaders; nothing may overlap.
  The chip, blind-via and maker's-mark leaders are routed through the open gaps between arms and
  checked to cross no arm, trace or pad past the chip's pad.
- **Against the earlier version**: the board and gold match the earlier build exactly in volume; the text
  outline matches the earlier FreeCAD-made text to within 0.01 mm of its bounds; the maker's mark matches
  the master-derived mark to 0.001 mm² in area.
- **Slicer**: the 3MF was loaded and re-saved by the OrcaSlicer 2.5.3 command line, which kept the four
  parts, their names and filament slots. Earlier versions of the same geometry were sliced with OrcaSlicer
  and their G-code checked: the white traces print along at least 90 % of their length, no white lands
  anywhere else on the trace layers, the maker's mark prints, and ironing runs where intended.
- **Real prints**: the design was printed on a Voron Trident with a four-lane filament changer while it
  was developed; the owner judged the results and asked for the changes.
- **Privacy**: the repository was checked for personal names, local paths and network addresses before
  it was shared.

## Known limits

- The images are renders, not photos.
- The 3MF was tested in OrcaSlicer only. PrusaSlicer and Bambu Studio should read it, but this was not
  tested.
- The tree logo was checked in the build and the drawings, not in a test print.

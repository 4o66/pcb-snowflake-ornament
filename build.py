"""Build the PCB snowflake ornament from config.json.

    python build.py              models, drawings and images
    python build.py --no-images  skip the rendered images (no PyVista needed)
    python build.py --release    also zip the source into dist/

Writes:
    models/<name>.3mf                 one object, four parts, filament slots set (config.json "filaments")
    models/stl/<name>-<slot>-<color>.stl   one STL per color, same coordinates
    drawings/<name>-drawings.pdf      two sheets (also SVG and DXF per sheet); the PDF needs Inkscape
    images/<name>-*.png               listing images (needs PyVista; the drawing preview needs Inkscape)
    dist/<name>-<version>.zip         with --release: everything needed to build it yourself
"""
import os
import sys
import zipfile

import manifold3d as mf

from snowflake import art, config, drawing, export3d
from snowflake import geometry as G

ROOT = os.path.dirname(os.path.abspath(__file__))
RELEASE_FILES = ["build.py", "config.json", "logo.svg", "requirements.txt", "VERSION", "README.md",
                 "LICENSE.md", "ai-prompt.md", "ai-usage.md", "mark/4o66.svg", "mark/4o66-outline.svg", "fonts/Inconsolata-Bold.ttf",
                 "fonts/OFL.txt"]
check = drawing.check
# The published design, by volume of each color (mm3). 4o66's maker's mark may appear only on this design
# (LICENSE.md): any change to the text, the logo or the shape changes these, and the build then stops
# unless the mark is off or swapped for your own. Changing only the filament slots does not change them.
AS_PUBLISHED = {"green": 3100.01, "yellow": 524.71, "black": 209.64, "white": 122.76}


def main(argv):
    cfg = config.load()
    name = cfg["name"]
    print("Geometry")
    solids, L, info = G.ornament(cfg)
    for w in info["warnings"]:
        print("  WARNING", w)
    meshes = {}
    for c in G.COLORS:
        m = solids[c]
        v, f, closed = G.mesh(m)
        check(closed and m.status() == mf.Error.NoError,
              "%-6s %8.1f mm3, %6d triangles, closed and valid" % (c, m.volume(), len(f)))
        meshes[c] = (v, f)
    if art.is_4o66_mark(cfg):
        changed = [c for c in G.COLORS if abs(solids[c].volume() - AS_PUBLISHED[c]) > 0.05]
        if cfg["makers_mark_height"]:
            changed.append("makers_mark_height")
        if changed:
            print("\nSTOP: the design differs from the published one (%s), and 4o66's maker's mark is on.\n"
                  "LICENSE.md allows that mark only on the published design, unmodified. In config.json, set\n"
                  "\"makers_mark\" to your own SVG, or to false, and build again." % ", ".join(changed))
            return 2
        print("  maker's mark: 4o66's, on the published design")
    elif cfg["makers_mark"]:
        print("  maker's mark: %s" % cfg["makers_mark"])
    b = solids["green"].bounding_box()
    print("  size %.1f x %.1f x %.1f mm" % (b[3] - b[0], b[4] - b[1], G.BOARD + G.CHIP_H))

    print("Models")
    mdir, sdir = os.path.join(ROOT, "models"), os.path.join(ROOT, "models", "stl")
    os.makedirs(sdir, exist_ok=True)
    fil = cfg["filaments"]
    parts = []
    for c in G.COLORS:                       # the board first: slicers treat the first part as the host
        v, f = meshes[c]
        export3d.write_stl(os.path.join(sdir, "%s-%d-%s.stl" % (name, fil[c], c)), v, f, "%s %s" % (name, c))
        parts.append(("%d %s" % (fil[c], c), c, fil[c], v, f))
    export3d.write_3mf(os.path.join(mdir, name + ".3mf"), parts, cfg["title"], "4o66")
    print("  wrote models/%s.3mf and %d STLs" % (name, len(parts)))

    print("Drawings")
    svgs, pdf = drawing.make(cfg, L, info, solids, os.path.join(ROOT, "drawings"))

    if "--no-images" not in argv:
        print("Images")
        try:
            from snowflake import render
        except ImportError as e:
            print("  skipped (%s): pip install pyvista" % e)
        else:
            idir = os.path.join(ROOT, "images")
            out = render.render_all(solids, idir, name)
            sheets = [render.sheet_preview(svg, os.path.join(idir, "%s-%d-drawing-sheet%d.png" % (name, 7 + i, i + 1)))
                      for i, svg in enumerate(svgs)]
            print("  wrote %d images" % (len(out) + len([x for x in sheets if x])))

    if "--release" in argv:
        ver = open(os.path.join(ROOT, "VERSION")).read().strip()
        os.makedirs(os.path.join(ROOT, "dist"), exist_ok=True)
        zp = os.path.join(ROOT, "dist", "%s-%s.zip" % (name, ver))
        files = RELEASE_FILES + sorted("snowflake/" + f for f in os.listdir(os.path.join(ROOT, "snowflake"))
                                       if f.endswith(".py"))
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in files:
                z.write(os.path.join(ROOT, f), "%s-%s/%s" % (name, ver, f))
        print("Release\n  wrote dist/%s (%d files)" % (os.path.basename(zp), len(files)))

    print("\n%d failed check(s)" % len(drawing.FAILS) if drawing.FAILS else "\nall checks passed")
    return 1 if drawing.FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

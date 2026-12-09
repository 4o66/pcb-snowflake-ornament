"""Images for a model listing (Printables and the like): rendered with PyVista (VTK), off screen.

Each image is 1600 x 1200 (4:3). The colors stand in for the four filaments; the gold is drawn a little
metallic. These are renders, not photos.
"""
import os

import numpy as np

COL = {"green": "#2E8B3E", "yellow": "#E8B830", "black": "#1C1C1E", "white": "#F4F4F2"}
PBR = {"green": (0.0, 0.5), "yellow": (0.35, 0.35), "black": (0.0, 0.4), "white": (0.0, 0.45)}
SIZE = (1600, 1200)
BG = ("#3A4656", "#151A21")


def _poly(v, f):
    import pyvista as pv
    faces = np.hstack([np.full((len(f), 1), 3), f]).ravel()
    return pv.PolyData(np.asarray(v, dtype=float), faces)


def meshes(solids):
    from . import geometry as G
    out = {}
    for c, m in solids.items():
        v, f, _ = G.mesh(m)
        out[c] = _poly(v, f)
    return out


def _plotter():
    import pyvista as pv
    import vtk
    vtk.vtkMapper.SetResolveCoincidentTopologyToPolygonOffset()
    p = pv.Plotter(off_screen=True, window_size=SIZE, lighting="none")
    p.set_background(BG[0], top=BG[1])
    p.add_light(pv.Light(light_type="headlight", intensity=0.55))
    for pos, inten in (((120, -160, 260), 1.0), ((-200, 80, 160), 0.6), ((0, 220, 120), 0.45),
                       ((0, -40, -200), 0.35)):
        p.add_light(pv.Light(position=pos, focal_point=(0, 0, 0), intensity=inten, light_type="scene light"))
    p.enable_anti_aliasing("ssaa")
    return p


def _add(p, ms, offsets=None, flip=False):
    for c, m in ms.items():
        mm = m.copy()
        if flip:
            mm = mm.rotate_y(180, point=(0, 0, 1.8), inplace=False)
        if offsets:
            mm = mm.translate((0, 0, offsets.get(c, 0)), inplace=False)
        met, rough = PBR[c]
        a = p.add_mesh(mm, color=COL[c], pbr=True, metallic=met, roughness=rough, smooth_shading=False)
        if c != "green":
            # the inlays share walls and faces with the board exactly; pull them toward the camera so the
            # renderer does not let green flicker through along their edges (a display artifact only)
            a.mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-0.5, -1.0)


def _shot(p, path, pos, focal, up=(0, 1, 0), angle=30.0, parallel=None):
    p.camera.position = pos
    p.camera.focal_point = focal
    p.camera.up = up
    p.camera.view_angle = angle
    if parallel:
        p.enable_parallel_projection()
        p.camera.parallel_scale = parallel
    p.screenshot(path)
    p.close()
    return path


def render_all(solids, outdir, name):
    import pyvista as pv
    pv.OFF_SCREEN = True
    os.makedirs(outdir, exist_ok=True)
    ms = meshes(solids)
    out = []
    J = lambda n: os.path.join(outdir, "%s-%s.png" % (name, n))   # noqa: E731

    p = _plotter(); _add(p, ms)
    out.append(_shot(p, J("1-hero"), (36, -100, 84), (0, 2, 0), up=(0, 0.6, 0.8), angle=30))
    p = _plotter(); _add(p, ms)
    out.append(_shot(p, J("2-front"), (0, 2, 400), (0, 2, 0), parallel=51))
    p = _plotter(); _add(p, ms, flip=True)
    out.append(_shot(p, J("3-back"), (0, 2, 400), (0, 2, 0), parallel=51))
    p = _plotter(); _add(p, ms)
    out.append(_shot(p, J("4-chip"), (14, -34, 30), (0, -1, 2.4), up=(0, 0.6, 0.8), angle=28))
    p = _plotter(); _add(p, ms, flip=True)
    out.append(_shot(p, J("5-mark"), (-6, -22, 22), (0, 0, 0), up=(0, 0.7, 0.7), angle=28))
    p = _plotter(); _add(p, ms, flip=True)
    out.append(_shot(p, J("6-back-angle"), (-36, -100, 84), (0, 2, 0), up=(0, 0.6, 0.8), angle=30))
    return out


def sheet_preview(svg, out):
    """A drawing sheet as a 4:3 listing image (needs Inkscape)."""
    import shutil
    import subprocess
    from PIL import Image
    ink = shutil.which("inkscape") or "/opt/homebrew/bin/inkscape"
    if not os.path.exists(ink):
        return None
    tmp = out + ".tmp.png"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "DYLD_", "QT_"))}
    subprocess.run([ink, "--export-type=png", "--export-background=#FFFFFF", "--export-filename=" + tmp,
                    "-w", str(SIZE[0]), svg], check=True, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    im = Image.open(tmp).convert("RGB")
    canvas = Image.new("RGB", SIZE, "#FFFFFF")
    canvas.paste(im, (0, (SIZE[1] - im.height) // 2))
    canvas.save(out)
    os.remove(tmp)
    return out

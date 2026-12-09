"""STL and 3MF files.

- One binary STL per color, all in the same coordinates, so they line up when loaded together.
- One 3MF: each color is a mesh object, and one object made of those four as components is placed on the
  plate, so slicers load it as one object with four parts. Metadata/model_settings.config names the parts
  and sets their filament slots (read by OrcaSlicer and Bambu Studio); each part also carries its color
  (3MF base materials) for viewers that show colors.
"""
import struct
import zipfile
from xml.sax.saxutils import escape, quoteattr

import numpy as np

FILL = {"green": "#2E8B3E", "yellow": "#E8B830", "black": "#1A1A1A", "white": "#F2F2F2"}

TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
  <Default Extension="config" ContentType="text/xml"/>
</Types>
"""
RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
"""


def write_stl(path, v, f, name):
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.divide(n, ln, out=np.zeros_like(n), where=ln > 0)
    with open(path, "wb") as fh:
        fh.write(name.encode("ascii", "replace")[:80].ljust(80, b" "))
        fh.write(struct.pack("<I", len(f)))
        rec = np.zeros(len(f), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        rec["n"], rec["v"] = n, tri
        fh.write(rec.tobytes())


def _mesh_object(oid, name, pindex, v, f):
    out = ['    <object id="%d" type="model" name=%s pid="1" pindex="%d">' % (oid, quoteattr(name), pindex),
           "      <mesh>", "        <vertices>"]
    out += ['          <vertex x="%.5f" y="%.5f" z="%.5f"/>' % tuple(p) for p in v]
    out += ["        </vertices>", "        <triangles>"]
    out += ['          <triangle v1="%d" v2="%d" v3="%d"/>' % tuple(t) for t in f]
    out += ["        </triangles>", "      </mesh>", "    </object>"]
    return "\n".join(out)


def write_3mf(path, parts, title, author):
    """parts: [(name, color, filament slot, vertices, triangles)], in the order they become parts."""
    top = len(parts) + 2
    m = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<model unit="millimeter" xml:lang="en-US" '
         'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
         '  <metadata name="Title">%s</metadata>' % escape(title),
         '  <metadata name="Designer">%s</metadata>' % escape(author),
         "  <resources>", '    <basematerials id="1">']
    m += ['      <base name=%s displaycolor="%sFF"/>' % (quoteattr(n), FILL[c]) for n, c, s, v, f in parts]
    m += ["    </basematerials>"]
    m += [_mesh_object(i + 2, n, i, v, f) for i, (n, c, s, v, f) in enumerate(parts)]
    m += ['    <object id="%d" type="model" name=%s>' % (top, quoteattr(title)), "      <components>"]
    m += ['        <component objectid="%d"/>' % (i + 2) for i in range(len(parts))]
    m += ["      </components>", "    </object>", "  </resources>", "  <build>",
          '    <item objectid="%d" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>' % top, "  </build>", "</model>"]
    ms = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>", '  <object id="%d">' % top,
          '    <metadata key="name" value=%s/>' % quoteattr(title),
          '    <metadata key="extruder" value="%d"/>' % parts[0][2]]
    for i, (n, c, slot, v, f) in enumerate(parts):
        ms += ['    <part id="%d" subtype="normal_part">' % (i + 2),
               '      <metadata key="name" value=%s/>' % quoteattr(n),
               '      <metadata key="extruder" value="%d"/>' % slot, "    </part>"]
    ms += ["  </object>", "</config>"]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/3dmodel.model", "\n".join(m) + "\n")
        z.writestr("Metadata/model_settings.config", "\n".join(ms) + "\n")

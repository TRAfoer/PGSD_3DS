"""Build world-space search overlays from the same P3M pieces as the scene.

The caller owns serialization. Each result is (vertices, triangles, mask).
Both mesh types have outward CCW winding and six little-endian floats per
vertex. Shells use XYZ + smooth normal, panels use XYZ + U,V,0. Panel UVs
follow scene UV0 (top V=0), with a bottom-up Morton-tiled 128x128 A8 mask.
"""
import json
from pathlib import Path
import struct

import numpy as np

from original_media import morton_order
from original_outline_bindings import outline_bindings


SIDE = 128
SAMPLES = 3
# A single authored-width mask is shared by both states. Target a 64-pixel
# panel on the upper LCD, between the distant and close inspection views.
PANEL_WIDTH = 64.
PIXEL_SCALE = 400. / 1600.


def _piece(folder, instance, batch):
    from scene_pack import VERTEX
    raw = (folder / "mesh" / (batch["id"] + ".p3m")).read_bytes()
    count, size = struct.unpack_from("<II", raw)
    start = 8 + count * VERTEX.itemsize
    if (count != batch["vertices"] or size != batch["indices"] or size % 3 or
            len(raw) != start + 2 * size or not count or not size):
        raise ValueError(f"Invalid outline mesh {batch['id']}")
    vertices = np.frombuffer(raw, VERTEX, count, 8)
    tri = np.frombuffer(raw, "<u2", size, start).reshape(-1, 3).astype(np.int32)
    matrix = np.asarray(instance["matrix"], float)
    linear = matrix[:3, :3]
    det = np.linalg.det(linear)
    if tri.max() >= count or abs(det) < 1.e-12:
        raise ValueError(f"Invalid outline transform or index in {batch['id']}")
    # P3M positions are already in the right-handed scene coordinate system.
    # Apply the same parity correction as original_scene's material culling.
    if det < 0:
        tri = tri[:, [0, 2, 1]]
    pos = vertices["position"] @ linear.T + matrix[:3, 3]
    return pos, tri, vertices["uv"]


def _corner_fans(pos, tri, normal):
    """Join corners across manifold edges, not across point contacts."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    # The four rails of a door meet at shared positions. Welding a whole
    # position would average opposite surfaces and cancel their normals.
    start = tri.ravel()
    end = np.roll(np.arange(tri.size).reshape(tri.shape), -1, axis=1).ravel()
    edge = np.sort(np.column_stack((start, start[end])), axis=1)
    _, key, counts = np.unique(edge, axis=0, return_inverse=True, return_counts=True)
    key = key.ravel()
    pairs = np.argsort(key, kind="stable")
    left, right = pairs[counts[key[pairs]] == 2].reshape(-1, 2).T
    dot = (normal[left // 3] * normal[right // 3]).sum(axis=1)
    ok = (start[left] == start[end[right]]) & (dot > -.99999)
    a, b = left[ok], right[ok]
    rows, cols = np.r_[a, end[a]], np.r_[end[b], b]
    graph = coo_matrix((np.ones(len(rows), np.uint8), (rows, cols)), shape=(tri.size, tri.size))
    count, group = connected_components(graph, directed=False)
    index = np.empty(count, np.int32)
    index[group] = start
    return pos[index], group.reshape(tri.shape)


def _shell(pieces):
    points, triangles, offset = [], [], 0
    for pos, tri, _ in pieces:
        points.append(pos)
        triangles.append(tri + offset)
        offset += len(pos)
    pos = np.concatenate(points)
    # A single outline normal per geometric corner, including UV seams and
    # material splits. Preserve exact source positions and disconnected parts.
    _, keep, weld = np.unique(np.round(pos, 6), axis=0, return_index=True, return_inverse=True)
    pos = pos[keep]
    tri = weld.ravel()[np.concatenate(triangles)]
    # The scene LOD can contain collapsed fins with two coincident, opposing
    # faces. They contribute no volume and would light up inside the shell.
    _, groups, counts = np.unique(np.sort(tri, axis=1), axis=0, return_inverse=True, return_counts=True)
    tri = tri[counts[groups.ravel()] == 1]
    p = pos[tri]
    normal = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area = np.linalg.norm(normal, axis=1)
    valid = area > 1.e-14
    tri = tri[valid]
    normal = normal[valid] / area[valid, None]
    pos, tri = _corner_fans(pos, tri, normal)
    # Angle weights avoid a diagonal bias on the hard corners of doors,
    # books and the chest. Work in world space for non-uniform mirror scale.
    smooth = np.zeros_like(pos)
    for corner in range(3):
        at, left, right = np.roll(tri, -corner, axis=1).T
        a, b = pos[left] - pos[at], pos[right] - pos[at]
        angle = np.arctan2(area[valid], np.einsum("ij,ij->i", a, b))
        np.add.at(smooth, at, angle[:, None] * normal)
    length = np.linalg.norm(smooth, axis=1)
    if np.any(length < 1.e-10):
        raise ValueError("Undefined outline normal after seam welding")
    return np.column_stack((pos, smooth / length[:, None])), tri, None


def _alpha(folder, texture):
    raw = (folder / "texture" / (texture["id"] + ".pgt")).read_bytes()
    width, height = struct.unpack_from("<II", raw)
    if (width, height) != (texture["width"], texture["height"]) or texture["format"] != "RGBA4":
        raise ValueError("Expected an RGBA4 cutout for the bottle shelf")
    packed = np.frombuffer(raw, "<u2", width * height, 8)
    return (packed[morton_order(width, height)].reshape(height, width)[::-1] & 15) * 17


def _coverage(projected, tri, uv, cutout):
    """Rasterize visible material coverage at subpixel resolution."""
    size = SIDE * SAMPLES
    inside = np.zeros((size, size), bool)
    for face in tri:
        coords = projected[face] * size - .5
        lo = np.maximum(np.ceil(coords.min(axis=0)).astype(int), 0)
        hi = np.minimum(np.floor(coords.max(axis=0)).astype(int), size - 1)
        a, b, c = coords
        ab, ac = b - a, c - a
        det = ab[0] * ac[1] - ab[1] * ac[0]
        if abs(det) < 1.e-9 or (hi < lo).any():
            continue
        ys, xs = np.ogrid[lo[1]:hi[1]+1, lo[0]:hi[0]+1]
        dx, dy = xs - a[0], ys - a[1]
        u = (dx * ac[1] - dy * ac[0]) / det
        v = (dy * ab[0] - dx * ab[1]) / det
        hit = (u >= -1.e-8) & (v >= -1.e-8) & (u + v <= 1.00000001)
        if cutout is not None:
            # The shelf is a pair of masked triangles. Trace the bottle
            # silhouettes through UV0, including the runtime alpha test.
            ta, tb, tc = uv[face]
            st = ta + u[..., None] * (tb - ta) + v[..., None] * (tc - ta)
            x, y = np.moveaxis(st * cutout.shape[::-1] - .5, -1, 0)
            from scipy.ndimage import map_coordinates
            hit &= map_coordinates(cutout, (y, x), order=1, mode="grid-wrap") > 84
        inside[lo[1]:hi[1]+1, lo[0]:hi[0]+1] |= hit
    return inside


def _mask(inside, span, params):
    from scipy.ndimage import distance_transform_edt
    if not inside.any() or inside.all():
        raise ValueError("No visible contour for planar overlay")
    # Match the source three depth-edge rings, inner band and outer halo at
    # the reference view. Supersample in physical panel units, so tall and
    # wide frames retain the same edge thickness along both local axes.
    spacing = span[::-1] / len(inside)
    dist = distance_transform_edt(inside, sampling=spacing)
    dist += distance_transform_edt(~inside, sampling=spacing)
    dist = np.maximum(0., dist - .5 * spacing.mean()) / PIXEL_SCALE
    width = params["EdgeWidthPx"]
    ring = dist / width
    line = np.select([ring < 1.5, ring < 2.5, ring < 3.5],
                     [params["EdgeW1"], params["EdgeW2"], params["EdgeW3"]])
    tail = np.maximum(0., dist - width)
    band = params["BandOpacity"] * np.exp2(-tail / params["BandFalloffPx"])
    halo = params["HaloOpacity"] * np.exp2(-tail / params["HaloFalloffPx"])
    alpha = np.where(inside, np.maximum(line, band), np.maximum(halo, line * .5))
    alpha *= np.clip(params["GlowPx"] - dist, 0, 1)
    # The raster's Y axis points up, which already matches PICA tile memory.
    alpha = alpha.reshape(SIDE, SAMPLES, SIDE, SAMPLES).mean(axis=(1, 3))
    tiled = np.empty(SIDE * SIDE, np.uint8)
    tiled[morton_order(SIDE, SIDE)] = np.rint(255 * np.clip(alpha, 0, 1)).ravel()
    return tiled.tobytes()


def _panel(piece, matrix, params, cutout):
    pos, tri, uv = piece
    # Local X/Y span the authored front face for SM_Picture* and the shelf.
    # Follow mesh orientation rather than the independent interaction box.
    basis = np.asarray(matrix, float)[:3, :3]
    basis = basis / np.linalg.norm(basis, axis=0)
    if not np.allclose(basis.T @ basis, np.eye(3), atol=1.e-5):
        raise ValueError("Non-orthogonal panel axes")
    xy = pos @ basis[:, :2]
    depth = pos @ basis[:, 2]
    width = np.ptp(xy[:, 0])
    if width <= 0 or np.ptp(xy[:, 1]) <= 0 or np.ptp(depth) > width * .15:
        raise ValueError("Unexpected outline panel dimensions")
    metres = width / PANEL_WIDTH
    pad = metres * (params["GlowPx"] * PIXEL_SCALE + 1.)
    origin = xy.min(axis=0) - pad
    span = np.ptp(xy, axis=0) + 2 * pad
    inside = _coverage((xy - origin) / span, tri, uv, cutout)
    mask = _mask(inside, span / metres, params)
    # Avoid coplanar depth ties without lifting the panel off its moulding.
    corners = np.array([[0., 0.], [1., 0.], [1., 1.], [0., 1.]])
    quad = (origin + corners * span) @ basis[:, :2].T + (depth.max() + .001) * basis[:, 2]
    faces = np.array([[0, 1, 2], [0, 2, 3]])
    if np.linalg.det(basis) < 0:
        faces = faces[:, [0, 2, 1]]
    return np.column_stack((quad, corners[:, 0], 1 - corners[:, 1], np.zeros(4))), faces, mask


def build_outline_geometry(out, bindings=None, instances=None, batches=None, textures=None):
    """Return one geometry tuple per bindings['points'] entry, in binding order."""
    folder = Path(out)
    if (folder / "scene").is_dir():
        folder /= "scene"
    if instances is None or batches is None or textures is None:
        report = json.loads((folder / "runtime-report.json").read_bytes())
        if instances is None:
            instances = report["instances"]
        if batches is None:
            batches = report["batches"]
        if textures is None:
            textures = report["textures"]
    if bindings is None:
        bindings = outline_bindings(folder, instances=instances)
    result = []
    for point in bindings["points"]:
        placements = [instances[i] for i in point["instances"]]
        meshes = [batches[p["mesh"]] for p in placements]
        pieces = [_piece(folder, p, m) for p, m in zip(placements, meshes)]
        name = meshes[0]["source"].rsplit("/", 1)[-1]
        if name.startswith("SM_Picture") or name == "SM_CenterBottle01":
            if len(pieces) != 1:
                raise ValueError(f"Expected one panel mesh for {name}")
            cutout = None
            if name == "SM_CenterBottle01":
                cutout = _alpha(folder, textures[meshes[0]["material"] & 0x07ffffff])
            vertices, faces, mask = _panel(pieces[0], placements[0]["matrix"],
                                           point["hint"]["scalars"], cutout)
        else:
            vertices, faces, mask = _shell(pieces)
        if (not 0 < len(vertices) <= 65535 or not np.isfinite(vertices).all() or
                not len(faces) or faces.min() < 0 or faces.max() >= len(vertices)):
            raise ValueError(f"Invalid PICA outline geometry for {point['name']}")
        result.append((np.ascontiguousarray(vertices, "<f4"), np.ascontiguousarray(faces, "<u2"), mask))
    return result

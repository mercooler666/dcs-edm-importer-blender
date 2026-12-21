
bl_info = {
    "name": "DCS World EDM Importer",
    "author": "Aldo_Claude_Apache",
    "version": (1, 7, 0),
    "blender": (4, 2, 0),
    "location": "File > Import > DCS World (.edm)",
    "description": "Imports DCS World .edm models (v10): hierarchy, geometry, UV, argument animation, LOD. Experimental: prepares the scene for the official ED exporter (export is unfinished)",
    "category": "Import-Export",
}

import os
import struct
import bpy
from bpy.props import BoolProperty, StringProperty, FloatProperty
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix, Quaternion, Vector
from . import edm_parser
from . import edm_materials

FRAME_SCALE = 100
USE_EDM_MATERIALS = [False]  # set per import by the operator
CREDIT = "created by Aldo_Claude_Apache"
# EDM (x, y, z) -> Blender (x, -z, y)
B = Matrix(((1.0, 0.0, 0.0, 0.0), (0.0, 0.0, -1.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
BI = B.inverted()

def mat_from_osg(seq):
    return Matrix([[seq[j * 4 + i] for j in range(4)] for i in range(4)])

def _interp(keys, t, is_quat):
    ks = sorted(keys, key=lambda kv: kv[0])
    if t <= ks[0][0]:
        return ks[0][1]
    if t >= ks[-1][0]:
        return ks[-1][1]
    for (f0, v0), (f1, v1) in zip(ks, ks[1:]):
        if f0 <= t <= f1:
            u = 0.0 if f1 == f0 else (t - f0) / (f1 - f0)
            if is_quat:
                return tuple(Quaternion(v0).slerp(Quaternion(v1), u))
            return tuple(v0[j] + (v1[j] - v0[j]) * u for j in range(len(v0)))
    return ks[-1][1]

def node_local(nd, t=0.0):
    """Local transform of a node in EDM space at argument value t.
    TransformNode: its matrix. Arg* nodes (verified on MiG-29 / C-130J cockpits):
    matrix * T(position) * R(quat_1) * T(posKey(t)) * R(rotKey(t)) * R(quat_2) * S(scale)."""
    if "matrix" in nd:
        return mat_from_osg(nd["matrix"])
    if nd.get("__type") == "model::Bone" and nd.get("data"):
        # model::Bone = (local pose matrix, inverse bind matrix). Written by the ED Blender exporter.
        return mat_from_osg(nd["data"][0])
    if "base" not in nd:
        return Matrix.Identity(4)
    b = nd["base"]
    M = mat_from_osg(b["matrix"])
    T = Matrix.Translation(Vector(b["position"]))
    q1 = Quaternion(b["quat_1"]).to_matrix().to_4x4()
    q2 = Quaternion(b["quat_2"]).to_matrix().to_4x4()
    s = b["scale"]
    S = Matrix.Diagonal((s[0], s[1], s[2], 1.0))
    Kp = Matrix.Identity(4)
    Kr = Matrix.Identity(4)
    if nd.get("posData"):
        Kp = Matrix.Translation(Vector(_interp(nd["posData"][0][1], t, False)))
    if nd.get("rotData"):
        Kr = Quaternion(_interp(nd["rotData"][0][1], t, True)).to_matrix().to_4x4()
    return M @ T @ q1 @ Kp @ Kr @ q2 @ S

def visible_at_zero(nd):
    if not nd.get("visData"):
        return True
    ranges = nd["visData"][0][1]
    return any(s <= 0.0 <= e for s, e in ranges)

def get_material(name_map, mi, mats):
    if mi is None or mi < 0 or mi >= len(mats):
        return None
    if mi in name_map:
        return name_map[mi]
    nm = mats[mi].get("NAME") or ("edm_mat_%d" % mi)
    mat = bpy.data.materials.get(nm)
    if mat is None:
        mat = bpy.data.materials.new(nm)
        if USE_EDM_MATERIALS[0]:
            edm_materials.make_edm_material(mat, mats[mi])
    name_map[mi] = mat
    return mat

def uv_offset(mats, mi, stride):
    """Float offset of UV channel 0 in a vertex, from the material VERTEX_FORMAT (None if no UV)."""
    if mi is None or mi < 0 or mi >= len(mats):
        return None
    vf = mats[mi].get("VERTEX_FORMAT")
    if not vf or len(vf) < 5 or vf[4] < 2:
        return None
    ofs = sum(vf[:4])
    return ofs if ofs + 2 <= stride else None

def normal_offset(mats, mi, stride):
    """Float offset of the vertex normal (3 floats right after position+tag), from VERTEX_FORMAT."""
    if mi is None or mi < 0 or mi >= len(mats):
        return None
    vf = mats[mi].get("VERTEX_FORMAT")
    if not vf or len(vf) < 2 or vf[0] < 4 or vf[1] < 3:
        return None
    return vf[0] if vf[0] + 3 <= stride else None

def set_vertex_normals(me, used, flat, stride, ofs):
    """Smooth shading from the EDM vertex normals (EDM space -> Blender space)."""
    if not hasattr(me, "normals_split_custom_set_from_vertices"):
        return
    B3 = B.to_3x3()
    normals = []
    for v in used:
        b = v * stride + ofs
        n = B3 @ Vector((flat[b], flat[b + 1], flat[b + 2]))
        normals.append(tuple(n.normalized()) if n.length > 1e-9 else (0.0, 0.0, 1.0))
    me.shade_smooth()
    me.normals_split_custom_set_from_vertices(normals)

def add_uv_layer(me, used, flat, stride, ofs):
    """EDM UV (DirectX, v down) -> Blender UV (v up)."""
    layer = me.uv_layers.new(name="UVMap")
    for li, loop in enumerate(me.loops):
        v = used[loop.vertex_index]
        b = v * stride + ofs
        layer.data[li].uv = (flat[b], 1.0 - flat[b + 1])

def key_frame(t):
    """Argument value -> Blender frame. Same convention as the ED exporter: frame = (value + 1) * 100,
    so frames 0..200 are argument values -1..1 and frame 100 is argument 0."""
    return int(round((t + 1.0) * FRAME_SCALE))

def first_argument(nd):
    for key in ("posData", "rotData", "visData"):
        data = nd.get(key) or []
        if data:
            return data[0][0]
    return None

def name_action(e, arg):
    """ED exporter only exports actions named '<argument>_<name>'."""
    ad = e.animation_data
    if arg is not None and ad is not None and ad.action is not None:
        ad.action.name = "%d_%s" % (arg, e.name)

def animate_node(e, nd, rest=None):
    base0 = node_local(nd, 0.0)
    corr = None
    if rest is not None:
        corr = rest @ base0.inverted()
    def local_at(t):
        L = node_local(nd, t)
        return corr @ L if corr is not None else L
    times = set()
    for track in (nd.get("posData") or [])[:1] + (nd.get("rotData") or [])[:1]:
        for fr, _v in track[1]:
            times.add(fr)
    if times:
        e.rotation_mode = "QUATERNION"
        prev = None
        for t in sorted(times):
            loc, rot, sca = (B @ local_at(t) @ BI).decompose()
            # Keep quaternion signs continuous: a sign flip between keys makes the engine
            # interpolate the long way round (seen on the F-16 nose gear).
            if prev is not None and rot.dot(prev) < 0.0:
                rot.negate()
            prev = rot.copy()
            e.location = loc
            e.rotation_quaternion = rot
            e.scale = sca
            f = key_frame(t)
            e.keyframe_insert("location", frame=f)
            e.keyframe_insert("rotation_quaternion", frame=f)
            e.keyframe_insert("scale", frame=f)
        e.matrix_basis = B @ local_at(0.0) @ BI
    vis = nd.get("visData") or []
    if vis:
        # ED exporter reads the VISIBLE property (registered by io_scene_edm); fall back to hide_viewport.
        use_ed = hasattr(bpy.types.Object, "VISIBLE")
        prop = "VISIBLE" if use_ed else "hide_viewport"
        on, off = (True, False) if use_ed else (False, True)
        setattr(e, prop, off)
        e.keyframe_insert(prop, frame=-100)
        for start, end in vis[0][1]:
            setattr(e, prop, on)
            e.keyframe_insert(prop, frame=key_frame(start))
            setattr(e, prop, off)
            e.keyframe_insert(prop, frame=key_frame(end))
        if use_ed:
            e.VISIBLE = visible_at_zero(nd)
        else:
            e.hide_viewport = not visible_at_zero(nd)
    name_action(e, first_argument(nd))

def set_special_type(ob, kind):
    """Mark an object for the ED exporter (EDMProps.SPECIAL_TYPE). No-op if the ED add-on is not enabled."""
    props = getattr(ob, "EDMProps", None)
    if props is not None:
        props.SPECIAL_TYPE = kind

def add_bounding_box(coll, lo, hi):
    """Empty cube matching the root bounding box, as the ED exporter expects (type BOUNDING_BOX)."""
    corners = [B @ Vector((x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    mn = [min(c[j] for c in corners) for j in range(3)]
    mx = [max(c[j] for c in corners) for j in range(3)]
    e = bpy.data.objects.new("Bounding_Box", None)
    e.empty_display_type = "CUBE"
    e.empty_display_size = 1.0
    e.location = [(mn[j] + mx[j]) * 0.5 for j in range(3)]
    e.scale = [max((mx[j] - mn[j]) * 0.5, 1e-4) for j in range(3)]
    coll.objects.link(e)
    set_special_type(e, "BOUNDING_BOX")
    return e

def add_shells(coll, objs, empties, W, nodes):
    """Collision shells (SHELL_NODES) as meshes of type COLLISION_SHELL."""
    count = 0
    for it in objs.get("SHELL_NODES", []):
        if it.get("__type") != "model::ShellNode":
            continue
        vts = it["vertices"]
        stride, flat = vts["stride"], vts["flat"]
        idx = list(it["indices"]["indices"])
        idx = idx[: len(idx) - len(idx) % 3]
        if not idx or max(idx) >= vts["count"]:
            continue
        parent = it.get("parent")
        used = sorted(set(idx))
        remap = {v: i for i, v in enumerate(used)}
        verts = [tuple(B @ Vector((flat[v * stride], flat[v * stride + 1], flat[v * stride + 2]))) for v in used]
        faces = [(remap[idx[i]], remap[idx[i + 1]], remap[idx[i + 2]]) for i in range(0, len(idx), 3)]
        nm = it.get("name") or "collision"
        me = bpy.data.meshes.new(nm)
        me.from_pydata(verts, [], faces)
        me.update()
        ob = bpy.data.objects.new(nm, me)
        coll.objects.link(ob)
        if parent in empties:
            ob.parent = empties[parent]
        ob.matrix_parent_inverse = Matrix.Identity(4)
        ob.display_type = "WIRE"
        set_special_type(ob, "COLLISION_SHELL")
        count += 1
    return count

LOD_FAR_CAP = 1000000
LINE_LIST = 1  # index-block primitive type: 5 = triangle list, 1 = line list (lines_material)

def add_line_mesh(coll, it, empties, mats, name_map):
    """Line-list geometry (lines_material: cables, antennas) as edge-only meshes, one per parent."""
    pd = it["parentData"]
    vts = it["vertices"]
    stride, flat, vcount = vts["stride"], vts["flat"], vts["count"]
    idx = list(it["indices"]["indices"])
    idx = idx[: len(idx) - len(idx) % 2]
    if not idx or max(idx) >= vcount:
        return 0
    groups = {}
    for i in range(0, len(idx), 2):
        e = (idx[i], idx[i + 1])
        if len(pd) > 1 and stride > 3:
            tag = int(round(flat[e[0] * stride + 3]))
            parent = pd[tag][0] if tag < len(pd) else pd[0][0]
        else:
            parent = pd[0][0]
        groups.setdefault(parent, []).append(e)
    mat = get_material(name_map, it.get("material"), mats)
    count = 0
    for parent, edges in groups.items():
        used = sorted({v for e in edges for v in e})
        remap = {v: i for i, v in enumerate(used)}
        verts = [tuple(B @ Vector((flat[v * stride], flat[v * stride + 1], flat[v * stride + 2]))) for v in used]
        me = bpy.data.meshes.new(it.get("name") or "lines")
        me.from_pydata(verts, [(remap[a], remap[b]) for a, b in edges], [])
        me.update()
        if mat is not None:
            me.materials.append(mat)
        ob = bpy.data.objects.new(me.name, me)
        coll.objects.link(ob)
        if parent in empties:
            ob.parent = empties[parent]
        ob.matrix_parent_inverse = Matrix.Identity(4)
        count += 1
    return count

def build_lod_collections(coll, stem, nodes, parents, empties, W):
    """One collection 'LOD_<index>_<far distance>' per child of every LodNode, as the ED exporter expects
    (LOD collections are siblings). The ED exporter only accepts LOD root objects without a parent,
    so each root is unparented and keeps its world matrix."""
    safe = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in stem)
    made = 0
    for k, nd in enumerate(nodes):
        if nd["__type"] != "model::LodNode":
            continue
        levels = nd.get("level") or []
        kids = [j for j, p in enumerate(parents) if p == k]
        lod_obj = empties[k]
        for i, c in enumerate(kids):
            far = levels[i][1] if i < len(levels) else LOD_FAR_CAP
            far = int(min(far, LOD_FAR_CAP)) if far == far else LOD_FAR_CAP
            lc = bpy.data.collections.new("%s_LOD_%d_%d" % (safe, i, far))
            coll.children.link(lc)
            root = empties[c]
            root.parent = None
            root.matrix_basis = B @ W(c) @ BI
            for o in [root] + list(root.children_recursive):
                for cc in list(o.users_collection):
                    cc.objects.unlink(o)
                lc.objects.link(o)
            made += 1
        for cc in list(lod_obj.users_collection):
            cc.objects.unlink(lod_obj)
        bpy.data.objects.remove(lod_obj)
    return made

def build(context, filepath, import_anim, hide_rest, group_max, bound_margin, import_skins=True, lod_only_first=True):
    P = edm_parser.parse(filepath)
    objs = P["objects"]
    nodes = P["nodes"]
    parents = P["parents"]
    mats = P["root"]["materials"]
    lo = P["root"]["bbmin"]
    hi = P["root"]["bbmax"]
    diag = sum((hi[j] - lo[j]) ** 2 for j in range(3)) ** 0.5
    group_limit = group_max if group_max > 0 else 1.5 * diag
    stem = os.path.splitext(os.path.basename(filepath))[0]
    coll = bpy.data.collections.new(stem)
    context.scene.collection.children.link(coll)

    world = {}
    rest_local = {}
    def W(k):
        if k in world:
            return world[k]
        p = parents[k]
        pw = W(p) if (p is not None and p != -1 and 0 <= p < len(nodes)) else Matrix.Identity(4)
        nd = nodes[k]
        if nd["__type"] == "model::ArgAnimatedBone" and "boneTransform" in nd:
            # Bones: rest world = inverse(boneTransform) (bind pose). Verified: helmet on head within 2-8 cm.
            wk = mat_from_osg(nd["boneTransform"]).inverted()
            rest_local[k] = pw.inverted() @ wk
        else:
            rest_local[k] = node_local(nd, 0.0)
            wk = pw @ rest_local[k]
        world[k] = wk
        return wk
    for k in range(len(nodes)):
        W(k)
    hidden = {}
    # LodNode: children in node order map to its levels; only the first (most detailed) level is shown.
    lod_rank = {}
    seen = {}
    for k in range(len(nodes)):
        p = parents[k]
        if p is not None and p != -1 and 0 <= p < len(nodes) and nodes[p]["__type"] == "model::LodNode":
            lod_rank[k] = seen.get(p, 0)
            seen[p] = lod_rank[k] + 1
    def is_hidden(k):
        if k in hidden:
            return hidden[k]
        p = parents[k]
        h = False
        if nodes[k]["__type"] == "model::ArgVisibilityNode" and not visible_at_zero(nodes[k]):
            h = True
        elif lod_rank.get(k, 0) > 0 and lod_only_first:
            h = True
        elif p is not None and p != -1 and 0 <= p < len(nodes):
            h = is_hidden(p)
        hidden[k] = h
        return h

    empties = {}
    for k, nd in enumerate(nodes):
        e = bpy.data.objects.new(nd.get("name") or ("node_%d" % k), None)
        e.empty_display_type = "PLAIN_AXES"
        e.empty_display_size = 0.02
        coll.objects.link(e)
        empties[k] = e
    for k, nd in enumerate(nodes):
        e = empties[k]
        p = parents[k]
        if p is not None and p != -1 and p in empties:
            e.parent = empties[p]
        e.matrix_parent_inverse = Matrix.Identity(4)
        e.rotation_mode = "QUATERNION"
        e.matrix_basis = B @ rest_local[k] @ BI

    name_map = {}
    n_mesh = n_hidden = n_bad = n_outside = 0
    for it in objs.get("RENDER_NODES", []):
        if it["__type"] not in ("model::RenderNode", "model::NumberNode"):
            continue
        pd = it["parentData"]
        vts = it["vertices"]
        stride = vts["stride"]
        flat = vts["flat"]
        vcount = vts["count"]
        if it["indices"].get("prefix") == LINE_LIST:
            n_mesh += add_line_mesh(coll, it, empties, mats, name_map)
            continue
        idx = list(it["indices"]["indices"])
        idx = idx[: len(idx) - len(idx) % 3]
        if not idx or max(idx) >= vcount:
            continue
        groups = {}
        for i in range(0, len(idx), 3):
            t = (idx[i], idx[i + 1], idx[i + 2])
            if len(pd) > 1:
                tag = int(round(flat[t[0] * stride + 3]))
                parent = pd[tag][0] if tag < len(pd) else pd[0][0]
            else:
                parent = pd[0][0]
            groups.setdefault(parent, []).append(t)
        mat = get_material(name_map, it.get("material"), mats)
        uv_ofs = uv_offset(mats, it.get("material"), stride)
        nrm_ofs = normal_offset(mats, it.get("material"), stride)
        nm = it.get("name") or "mesh"
        for parent, tris in groups.items():
            Wp = W(parent) if 0 <= parent < len(nodes) else Matrix.Identity(4)
            used = sorted(set(v for t in tris for v in t))
            local_pts = {v: Vector((flat[v * stride], flat[v * stride + 1], flat[v * stride + 2])) for v in used}
            if group_limit > 0:
                ws = [Wp @ local_pts[v] for v in used]
                dmin = [min(w[j] for w in ws) for j in range(3)]
                dmax = [max(w[j] for w in ws) for j in range(3)]
                if sum((dmax[j] - dmin[j]) ** 2 for j in range(3)) ** 0.5 > group_limit:
                    n_bad += 1
                    continue
            if bound_margin >= 0:
                ok = {}
                for v in used:
                    w = Wp @ local_pts[v]
                    ok[v] = all(lo[j] - bound_margin <= w[j] <= hi[j] + bound_margin for j in range(3))
                kept = [t for t in tris if ok[t[0]] and ok[t[1]] and ok[t[2]]]
                n_outside += len(tris) - len(kept)
                tris = kept
                if not tris:
                    continue
                used = sorted(set(v for t in tris for v in t))
            remap = {v: i for i, v in enumerate(used)}
            verts = [tuple(B @ local_pts[v]) for v in used]
            faces = [(remap[a], remap[b], remap[c]) for a, b, c in tris]
            me = bpy.data.meshes.new(nm)
            me.from_pydata(verts, [], faces)
            me.update()
            if uv_ofs is not None:
                add_uv_layer(me, used, flat, stride, uv_ofs)
            if nrm_ofs is not None:
                set_vertex_normals(me, used, flat, stride, nrm_ofs)
            if mat is not None:
                me.materials.append(mat)
            ob = bpy.data.objects.new(nm, me)
            coll.objects.link(ob)
            if parent in empties:
                ob.parent = empties[parent]
            ob.matrix_parent_inverse = Matrix.Identity(4)
            if hide_rest and is_hidden(parent):
                ob.hide_viewport = True
                ob.hide_render = True
                n_hidden += 1
            n_mesh += 1
    n_skin = 0

    def skin_space(bk):
        """Matrix mapping skin-vertex space to model space for bone node bk at argument 0.
        ArgAnimatedBone: W * boneTransform (= identity for ED pilots, rest = inverse(boneTransform)).
        model::Bone (ED Blender exporter): W * inverseBindMatrix (data[1])."""
        nd = nodes[bk]
        if nd["__type"] == "model::Bone" and nd.get("data"):
            return W(bk) @ mat_from_osg(nd["data"][1])
        if nd["__type"] == "model::ArgAnimatedBone" and "boneTransform" in nd:
            return W(bk) @ mat_from_osg(nd["boneTransform"])
        return W(bk)

    if import_skins:
        raw_bytes = open(filepath, "rb").read()
        for it in objs.get("RENDER_NODES", []):
            if it["__type"] != "model::SkinNode":
                continue
            vts = it["vertices"]
            stride = vts["stride"]
            flat = vts["flat"]
            vcount = vts["count"]
            idx = list(it["indices"]["indices"])
            idx = idx[: len(idx) - len(idx) % 3]
            if not idx or max(idx) >= vcount:
                continue
            bones = list(it.get("bones") or [])
            mi = it.get("material")
            vf = mats[mi].get("VERTEX_FORMAT") if mi is not None and 0 <= mi < len(mats) else None
            woff = None
            if vf:
                off = 0
                for ci, cn in enumerate(vf):
                    if ci == 21 and cn:
                        woff = off
                    off += cn
            S = {b: skin_space(b) for b in bones if 0 <= b < len(nodes)}
            # Per vertex: bone indices are 4 uint8 packed in the 4th position float, weights in channel 21.
            pos_w = []
            dom = []
            for v in range(vcount):
                p = Vector((flat[v * stride], flat[v * stride + 1], flat[v * stride + 2]))
                # read raw bytes: Blender's Python flushes denormal floats (packed small indices) to 0
                ro = vts["offset"] + (v * stride + 3) * 4
                ids = tuple(raw_bytes[ro:ro + 4])
                ws = list(flat[v * stride + woff: v * stride + woff + 4]) if woff is not None else [1.0, 0, 0, 0]
                tot = sum(ws)
                acc = Vector((0.0, 0.0, 0.0))
                best, bw = 0, -1.0
                if tot <= 1e-6:
                    ws = [1.0, 0, 0, 0]; tot = 1.0
                for j in range(4):
                    # index k -> bones[k + 1]; bones[0] is the object's own control bone (verified on ED pilots)
                    if ws[j] <= 0 or ids[j] + 1 >= len(bones):
                        continue
                    bk = bones[ids[j] + 1]
                    acc += (S.get(bk, Matrix.Identity(4)) @ p) * (ws[j] / tot)
                    if ws[j] > bw:
                        best, bw = bk, ws[j]
                pos_w.append(acc)
                dom.append(best if bw >= 0 else (bones[0] if bones else 0))
            by_bone = {}
            for i in range(0, len(idx), 3):
                tri = (idx[i], idx[i + 1], idx[i + 2])
                cnt = {}
                for v in tri:
                    cnt[dom[v]] = cnt.get(dom[v], 0) + 1
                bk = max(cnt.items(), key=lambda x: x[1])[0]
                by_bone.setdefault(bk, []).append(tri)
            nm0 = it.get("name") or "skin"
            for bk, tris in by_bone.items():
                used = sorted({v for t in tris for v in t})
                remap = {v: i for i, v in enumerate(used)}
                inv = W(bk).inverted() if bk in empties else Matrix.Identity(4)
                verts = [tuple(B @ (inv @ pos_w[v])) for v in used]
                faces = [(remap[a], remap[b], remap[c]) for a, b, c in tris]
                nm = "%s_%s" % (nm0, nodes[bk].get("name") or bk) if len(by_bone) > 1 else nm0
                me = bpy.data.meshes.new(nm)
                me.from_pydata(verts, [], faces)
                me.update()
                uv_ofs = uv_offset(mats, mi, stride)
                if uv_ofs is not None:
                    add_uv_layer(me, used, flat, stride, uv_ofs)
                mat = get_material(name_map, mi, mats)
                if mat is not None:
                    me.materials.append(mat)
                ob = bpy.data.objects.new(nm, me)
                coll.objects.link(ob)
                if bk in empties:
                    ob.parent = empties[bk]
                    ob.matrix_parent_inverse = Matrix.Identity(4)
                ob["edm_skin_bones"] = [nodes[b].get("name") or str(b) for b in bones]
                if hide_rest and 0 <= bk < len(nodes) and is_hidden(bk):
                    ob.hide_viewport = True
                    ob.hide_render = True
                    n_hidden += 1
                n_skin += 1
    for con in objs.get("CONNECTORS", []):
        e = bpy.data.objects.new(con.get("name") or "connector", None)
        e.empty_display_type = "ARROWS"
        e.empty_display_size = 0.02
        coll.objects.link(e)
        cp = con.get("parent")
        if cp in empties:
            e.parent = empties[cp]
        e.matrix_parent_inverse = Matrix.Identity(4)
        # ED adds its own Rx(90) Transform under a connector; verified: no compensation is needed
        # (identity local matrix reproduces the original connector matrix exactly).
        set_special_type(e, "CONNECTOR")
    n_shell = add_shells(coll, objs, empties, W, nodes)
    add_bounding_box(coll, lo, hi)
    n_lod = build_lod_collections(coll, stem, nodes, parents, empties, W)
    if import_anim:
        for k, nd in enumerate(nodes):
            if nd.get("posData") or nd.get("rotData") or nd.get("visData"):
                animate_node(empties[k], nd, rest_local[k] if nd["__type"] == "model::ArgAnimatedBone" else None)
    # Refresh evaluated matrices: the ED exporter reads obj.matrix_local, which is stale in background mode
    context.view_layer.update()
    return {"nodes": len(nodes), "meshes": n_mesh, "hidden_at_rest": n_hidden,
            "bad_groups": n_bad, "outside_tris": n_outside, "skins": n_skin, "shells": n_shell, "lod_levels": n_lod}

class EDM_OT_import(bpy.types.Operator, ImportHelper):
    bl_idname = "import_scene.edm"
    bl_label = "Import DCS EDM"
    bl_description = "Import a DCS World .edm model"
    bl_options = {"UNDO"}
    filename_ext = ".edm"
    filter_glob: StringProperty(default="*.edm;*.EDM", options={"HIDDEN"})
    import_animations: BoolProperty(name="Animations", description="Import argument animations (frame = (argument + 1) x 100, as in the ED exporter)", default=True)
    hide_rest: BoolProperty(name="Hide parts hidden at rest", description="Hide meshes whose visibility is off at argument 0", default=True)
    group_max_size: FloatProperty(name="Max part size (m)", description="Skip sub-parts larger than this. 0 = automatic: 1.5 x model bounding-box diagonal", default=0.0, min=0.0)
    lod_only_first: BoolProperty(name="Show only LOD 0", description="If the model has LOD levels, show only the most detailed one; other levels are imported hidden", default=True)
    import_skins: BoolProperty(name="Skinned meshes", description="Import skinned meshes (pilot, harness, flexible parts): bind pose from bone matrices; each part follows its dominant bone", default=True)
    edm_materials: BoolProperty(name="EDM materials (for ED exporter)", description="Build ED EDM Default Material nodes so the official Eagle Dynamics exporter accepts the model. Needs the ED add-on (io_scene_edm) enabled; otherwise plain materials are created", default=True)
    bound_margin: FloatProperty(name="Model bounds margin (m)", description="Optional safety filter: drop triangles outside the root bounding box plus this margin. Negative = off (default). The root box is not always exact (F-16C)", default=-1.0, min=-1.0)

    def draw(self, context):
        layout = self.layout
        for prop in ("import_animations", "hide_rest", "lod_only_first", "import_skins", "edm_materials", "group_max_size", "bound_margin"):
            layout.prop(self, prop)
        layout.separator()
        layout.label(text=CREDIT, icon="INFO")

    def execute(self, context):
        USE_EDM_MATERIALS[0] = self.edm_materials
        try:
            info = build(context, self.filepath, self.import_animations, self.hide_rest,
                         self.group_max_size, self.bound_margin, self.import_skins, self.lod_only_first)
        except Exception as ex:
            self.report({"ERROR"}, "EDM import failed: %s" % ex)
            return {"CANCELLED"}
        self.report({"INFO"}, CREDIT + " | EDM imported: %d meshes, %d skinned, %d hidden at rest, %d outside-bounds tris, %d oversized skipped" % (info["meshes"], info["skins"], info["hidden_at_rest"], info["outside_tris"], info["bad_groups"]))
        return {"FINISHED"}

def menu_func_import(self, context):
    self.layout.operator(EDM_OT_import.bl_idname, text="DCS World (.edm)")

classes = (EDM_OT_import,)

def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import)

def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)

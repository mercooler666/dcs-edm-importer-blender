"""Optional bridge to the official Eagle Dynamics Blender EDM exporter.

If the ED add-on (io_scene_edm) is enabled, imported materials are turned into
ED "EDM_Default_Material" nodes so that the official exporter accepts them.
Without the ED add-on nothing changes: plain empty materials are kept.

This module never imports or bundles ED code at load time. It looks the ED
modules up lazily at call time and only uses their public node types.
"""
import sys
import bpy

DEFAULT_NODE = "EdmDefaultShaderNodeType"
DEFAULT_TREE = "EDM_Default_Material"
GLASS_NODE = "EdmGlassShaderNodeType"
GLASS_TREE = "EDM_Glass_Material"
NORMAL_SOCKET = "Normal (Non-Color)"

# ED exporter treats an untextured pure-black base color (0,0,0) as "no base block" and fails
BLACK_EPS = 1.0 / 255.0

_descs = None
_unavailable = False


def _find_descriptions():
    """Return ED's material description dict, or None if the ED add-on is not usable."""
    global _descs, _unavailable
    if _descs is not None:
        return _descs
    if _unavailable:
        return None
    fn = None
    for name, mod in list(sys.modules.items()):
        if name == "materials.materials" or name.endswith(".materials.materials"):
            fn = getattr(mod, "build_material_descriptions", None)
            if fn:
                break
    if fn is None:
        try:
            from materials.materials import build_material_descriptions as fn  # type: ignore
        except Exception:
            fn = None
    if fn is None:
        _unavailable = True
        return None
    try:
        _descs = fn()
    except Exception:
        _unavailable = True
        return None
    return _descs


def ed_available():
    """True if the ED exporter's material node type is registered in this Blender."""
    return hasattr(bpy.types, "EdmDefaultShaderNode") or _find_descriptions() is not None


def _placeholder_image(tex_name):
    """Image datablock named like the EDM texture; ED stores textures by file name only."""
    nm = tex_name if "." in tex_name else tex_name + ".dds"
    img = bpy.data.images.get(nm)
    if img is None:
        img = bpy.data.images.new(nm, 4, 4)
        img.source = "GENERATED"
        img["edm_texture"] = tex_name
    return img


def make_edm_material(mat, desc):
    """Fill 'mat' with an ED default material node. 'desc' is the parsed EDM material dict.

    Returns True if converted, False if the ED add-on is not available.
    Texture slot 0 is linked as Base Color. Other texture slots are kept as
    unlinked image nodes (their meaning differs between EDM material versions).
    """
    descs = _find_descriptions()
    if descs is None or DEFAULT_TREE not in descs:
        return False
    node_type, tree = DEFAULT_NODE, DEFAULT_TREE
    if desc.get("MATERIAL_NAME") == "glass_material" and GLASS_TREE in descs:
        node_type, tree = GLASS_NODE, GLASS_TREE
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (500, 0)
    try:
        grp = nt.nodes.new(node_type)
    except RuntimeError:
        return False
    grp.location = (150, 0)
    grp.post_init(descs[tree])
    nt.links.new(grp.outputs[0], out.inputs["Surface"])

    textures = desc.get("TEXTURES") or []
    vf = desc.get("VERTEX_FORMAT") or b""
    has_tangent_space = len(vf) > 3 and vf[2] > 0 and vf[3] > 0
    for i, t in enumerate(textures):
        img_node = nt.nodes.new("ShaderNodeTexImage")
        img_node.image = _placeholder_image(t["name"])
        img_node.label = "EDM tex slot %d: %s" % (t["index"], t["name"])
        img_node.location = (-300, -300 * i)
        if t["index"] == 0 and "Base Color" in grp.inputs:
            nt.links.new(img_node.outputs["Color"], grp.inputs["Base Color"])
        elif t["index"] == 1 and has_tangent_space and NORMAL_SOCKET in grp.inputs:
            # verified on ED pilot models: slot 1 is the normal map when the vertex format has tangent channels
            img_node.image.colorspace_settings.name = "Non-Color"
            nt.links.new(img_node.outputs["Color"], grp.inputs[NORMAL_SOCKET])

    uni = desc.get("UNIFORMS") or {}
    col = uni.get("color")
    if col and not textures and "Base Color" in grp.inputs:
        c = [max(float(x), BLACK_EPS) for x in col[:3]] if max(col[:3]) <= 0.0 else list(col[:3])
        grp.inputs["Base Color"].default_value = (c[0], c[1], c[2], 1.0)

    mat["edm_material_name"] = desc.get("MATERIAL_NAME") or ""
    return True

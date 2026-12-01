
import struct

READERS = {}
PROBES = []

def reg(*names):
    def deco(fn):
        for n in names:
            READERS[n] = fn
        return fn
    return deco

class Rd:
    def __init__(self, data):
        self.d = data
        self.p = 0
        self.strings = None
    def take(self, fmt):
        v = struct.unpack_from(fmt, self.d, self.p)
        self.p += struct.calcsize(fmt)
        return v
    def u8(self): return self.take("<B")[0]
    def u32(self): return self.take("<I")[0]
    def i32(self): return self.take("<i")[0]
    def f32(self): return self.take("<f")[0]
    def f64(self): return self.take("<d")[0]
    def u32n(self, n): return self.take("<%dI" % n)
    def i32n(self, n): return self.take("<%di" % n)
    def f32n(self, n): return self.take("<%df" % n)
    def f64n(self, n): return self.take("<%dd" % n)
    def u8n(self, n): return self.take("<%dB" % n)
    def raw_str(self):
        n = self.u32()
        s = self.d[self.p:self.p + n].decode("windows-1251", "replace")
        self.p += n
        return s
    def lk(self):
        return self.strings[self.u32()]
    def named(self):
        t = self.lk()
        fn = READERS.get(t)
        if fn is None:
            raise KeyError("no reader for type %r at byte %d" % (t, self.p))
        obj = fn(self)
        if isinstance(obj, dict):
            obj["__type"] = t
        return obj
    def plist(self, fn):
        return [fn(self) for _ in range(self.u32())]

def quat(r):
    q = r.f64n(4)
    return (q[3], q[0], q[1], q[2])

def read_props(r):
    out = {}
    for _ in range(r.u32()):
        e = r.named()
        out[e["name"]] = e["keys"] if "keys" in e else e["value"]
    return out

def base(r):
    name = r.raw_str()
    version = r.u32()
    return {"name": name, "version": version, "props": read_props(r)}

@reg("model::Property<float>")
def _pf(r):
    name = r.lk(); return {"name": name, "value": r.f32()}
@reg("model::Property<unsigned int>")
def _pu(r):
    name = r.lk(); return {"name": name, "value": r.u32()}
@reg("model::Property<osg::Vec2f>")
def _pv2(r):
    name = r.lk(); return {"name": name, "value": r.f32n(2)}
@reg("model::Property<osg::Vec3f>")
def _pv3(r):
    name = r.lk(); return {"name": name, "value": r.f32n(3)}
@reg("model::Property<osg::Vec3d>")
def _pv3d(r):
    name = r.lk(); return {"name": name, "value": r.f64n(3)}

def _anim(n):
    def fn(r):
        name = r.lk(); arg = r.u32(); cnt = r.u32(); keys = []
        for _ in range(cnt):
            fr = r.f64()
            val = r.f32n(n) if n > 1 else r.f32()
            keys.append((fr, val))
        return {"name": name, "argument": arg, "keys": keys}
    return fn
READERS["model::AnimatedProperty<float>"] = _anim(1)
READERS["model::AnimatedProperty<osg::Vec2f>"] = _anim(2)
READERS["model::AnimatedProperty<osg::Vec3f>"] = _anim(3)

def read_vf(r):
    ch = r.u32()
    return bytes(r.u8n(ch))

def read_texture(r):
    idx = r.u32()
    assert r.i32() == -1
    name = r.lk()
    u = tuple(r.u32n(4))
    assert u == (2, 2, 10, 6), u
    return {"index": idx, "name": name, "matrix": r.f32n(16)}

MAT_ENTRY = {
    "BLENDING": lambda r: r.u8(),
    "CULLING": lambda r: r.u8(),
    "DEPTH_BIAS": lambda r: r.u32(),
    "TEXTURE_COORDINATES_CHANNELS": lambda r: r.i32n(r.u32()),
    "MATERIAL_NAME": lambda r: r.lk(),
    "NAME": lambda r: r.lk(),
    "SHADOWS": lambda r: r.u8(),
    "VERTEX_FORMAT": read_vf,
    "UNIFORMS": read_props,
    "ANIMATED_UNIFORMS": lambda r: [r.named() for _ in range(r.u32())],
    "TEXTURES": lambda r: r.plist(read_texture),
}

def read_material(r):
    props = {}
    n = r.u32()
    for i in range(n):
        name = r.lk()
        if name in MAT_ENTRY:
            props[name] = MAT_ENTRY[name](r)
        else:
            chosen = None
            if i != n - 1:
                for cand in (1, 4, 2, 8, 12, 16, 24, 32):
                    v = struct.unpack_from("<I", r.d, r.p + cand)[0]
                    if v < len(r.strings) and r.strings[v] in MAT_ENTRY:
                        chosen = cand
                        break
            if chosen is None:
                chosen = 1
            PROBES.append((name, chosen))
            props[name] = r.take("<%dB" % chosen)
    return props

@reg("model::RootNode")
def _root(r):
    b = base(r)
    b["bbmin"] = r.f64n(3)
    b["bbmax"] = r.f64n(3)
    b["unknownB"] = [r.f64n(3) for _ in range(4)]
    b["materials"] = r.plist(read_material)
    b["unknownD"] = tuple(r.u32n(2))
    return b

@reg("model::Node")
def _node(r):
    return base(r)

@reg("model::TransformNode")
def _tf(r):
    b = base(r); b["matrix"] = r.f64n(16); return b

@reg("model::Bone")
def _bone(r):
    b = base(r); b["data"] = [r.f64n(16), r.f64n(16)]; return b

def read_argbase(r):
    m = r.f64n(16)
    pos = r.f64n(3)
    q1 = quat(r)
    q2 = quat(r)
    sc = r.f64n(3)
    return {"matrix": m, "position": pos, "quat_1": q1, "quat_2": q2, "scale": sc}

def read_pos_arg(r):
    arg = r.u32(); cnt = r.u32()
    return (arg, [(r.f64(), r.f64n(3)) for _ in range(cnt)])

def read_rot_arg(r):
    arg = r.u32(); cnt = r.u32()
    return (arg, [(r.f64(), quat(r)) for _ in range(cnt)])

def read_scale_arg(r):
    arg = r.u32(); cnt = r.u32()
    k4 = [(r.f64(), r.f64n(4)) for _ in range(cnt)]
    cnt2 = r.u32()
    k3 = [(r.f64(), r.f64n(3)) for _ in range(cnt2)]
    return (arg, (k4, k3))

def read_argnode(r):
    b = base(r)
    b["base"] = read_argbase(r)
    b["posData"] = r.plist(read_pos_arg)
    b["rotData"] = r.plist(read_rot_arg)
    b["scaleData"] = r.plist(read_scale_arg)
    return b

for _n in ["model::ArgAnimationNode", "model::ArgPositionNode", "model::ArgRotationNode", "model::ArgScaleNode"]:
    READERS[_n] = read_argnode

@reg("model::ArgAnimatedBone")
def _aab(r):
    b = read_argnode(r); b["boneTransform"] = r.f64n(16); return b

def read_vis_arg(r):
    arg = r.u32(); cnt = r.u32()
    return (arg, [r.f64n(2) for _ in range(cnt)])

@reg("model::ArgVisibilityNode")
def _vis(r):
    b = base(r); b["visData"] = r.plist(read_vis_arg); return b

def read_vertices(r):
    count = r.u32(); stride = r.u32()
    off = r.p
    return {"count": count, "stride": stride, "offset": off, "flat": r.f32n(count * stride)}

def read_indices(r):
    dt = r.u8(); entries = r.u32(); unk = r.u32()
    if dt == 0:
        data = r.u8n(entries)
    elif dt == 1:
        data = r.take("<%dH" % entries)
    elif dt == 2:
        data = r.u32n(entries)
    else:
        raise IOError("index type %d" % dt)
    return {"prefix": unk, "indices": tuple(data)}

def read_parent_data(r):
    n = r.u32()
    if n == 1:
        node = r.u32(); dmg = r.i32()
        return [(node, None, dmg)]
    out = []
    for _ in range(n):
        node = r.u32(); a = r.i32(); b = r.i32()
        out.append((node, a, b))
    return out

@reg("model::RenderNode")
def _rn(r):
    b = base(r)
    b["unknown_start"] = r.u32()
    b["material"] = r.u32()
    b["parentData"] = read_parent_data(r)
    b["vertices"] = read_vertices(r)
    b["indices"] = read_indices(r)
    return b

@reg("model::NumberNode")
def _numn(r):
    # Same as RenderNode plus a list of 16-byte entries (int, float, uint argument, float).
    # Verified on f-5e_lod_00.edm: the next object type index follows directly.
    b = _rn(r)
    n = r.u32()
    b["number_args"] = [(r.i32(), r.f32(), r.u32(), r.f32()) for _ in range(n)]
    return b

@reg("model::LodNode")
def _lod(r):
    b = base(r)
    n = r.u32()
    b["level"] = [tuple(x ** 0.5 for x in r.f64n(2)) for _ in range(n)]
    return b

@reg("model::SegmentsNode")
def _seg(r):
    b = base(r)
    b["unknown"] = r.u32()
    n = r.u32()
    b["segments"] = [r.f32n(6) for _ in range(n)]
    return b

@reg("model::ShellNode")
def _sh(r):
    b = base(r); b["parent"] = r.u32(); b["vf"] = read_vf(r)
    b["vertices"] = read_vertices(r); b["indices"] = read_indices(r); return b

@reg("model::SkinNode")
def _skin(r):
    b = base(r)
    b["unknown"] = r.u32(); b["material"] = r.u32()
    cnt = r.u32()
    b["bones"] = tuple(r.u32n(cnt)); b["post_bone"] = r.u32()
    b["vertices"] = read_vertices(r); b["indices"] = read_indices(r); return b

@reg("model::Connector")
def _conn(r):
    b = base(r); b["parent"] = r.u32(); b["data"] = r.u32(); return b

@reg("model::LightNode")
def _light(r):
    b = base(r); b["parent"] = r.u32(); b["unknown0"] = r.u8()
    b["lightProps"] = read_props(r); b["unknown1"] = r.u8(); return b

def read_objects(r):
    objs = {"__declared__": {}, "__errors__": []}
    for _ in range(r.u32()):
        name = r.lk()
        n = r.u32()
        objs["__declared__"][name] = n
        items = []
        for i in range(n):
            try:
                items.append(r.named())
            except Exception as e:
                objs["__errors__"].append({"group": name, "item": i, "of": n, "err": repr(e)[:160], "pos": r.p})
                objs[name] = items
                return objs
        objs[name] = items
    return objs

def parse(path):
    data = open(path, "rb").read()
    r = Rd(data)
    assert r.take("<3s")[0] == b"EDM", "not an EDM file"
    ver = r.take("<H")[0]
    assert ver == 10, "unsupported EDM version %d" % ver
    ssz = r.u32()
    tbl = data[r.p:r.p + ssz]
    r.p += ssz
    r.strings = [x.decode("windows-1251", "replace") for x in tbl.split(b"\x00")]
    def read_index(rr):
        n = rr.u32(); d = {}
        for _ in range(n):
            k = rr.lk(); d[k] = rr.u32()
        return d
    read_index(r)
    read_index(r)
    root = r.named()
    nodes = r.plist(lambda rr: rr.named())
    parents = list(r.i32n(len(nodes)))
    objects = read_objects(r)
    return {"root": root, "nodes": nodes, "parents": parents, "objects": objects,
            "pos_end": r.p, "size": len(data), "probes": PROBES[:]}

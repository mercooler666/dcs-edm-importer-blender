"""Compare an original EDM with a round-tripped one using the add-on's own parser.

    python tools/compare_edm.py original.edm exported.edm
"""
import collections
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("edm_parser", os.path.join(HERE, "..", "edm_importer", "edm_parser.py"))
edm_parser = importlib.util.module_from_spec(spec)
spec.loader.exec_module(edm_parser)


def summary(path):
    d = edm_parser.parse(path)
    objs = d["objects"]
    tris = {}
    for group in ("RENDER_NODES", "SHELL_NODES"):
        tris[group] = sum(len(i["indices"]["indices"]) // 3 for i in objs.get(group, []) if "indices" in i)
    vis = collections.Counter()
    anims = 0
    for n in d["nodes"]:
        for arg, rng in n.get("visData") or []:
            vis[(arg, tuple((round(a, 2), round(b, 2)) for a, b in rng))] += 1
        for key in ("posData", "rotData", "scaleData"):
            anims += len(n.get(key) or [])
    lods = [[tuple(round(x, 1) for x in lv) for lv in n["level"]] for n in d["nodes"] if n["__type"] == "model::LodNode"]
    textures = sorted({t["name"] for m in d["root"]["materials"] for t in m.get("TEXTURES", [])})
    return {
        "node types": dict(collections.Counter(n["__type"].split("::")[1] for n in d["nodes"])),
        "groups": {k: len(v) for k, v in objs.items() if not k.startswith("__")},
        "triangles": tris,
        "bbox": [round(x, 2) for x in d["root"]["bbmin"] + d["root"]["bbmax"]],
        "materials": len(d["root"]["materials"]),
        "texture names": len(textures),
        "lod levels": lods,
        "visibility signatures": len(vis),
        "parse errors": objs["__errors__"],
    }, textures


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    (a, ta), (b, tb) = summary(sys.argv[1]), summary(sys.argv[2])
    for key in a:
        flag = "ok " if a[key] == b[key] else "DIFF"
        print("[%s] %s\n   original: %s\n   exported: %s" % (flag, key, a[key], b[key]))
    print("[%s] texture names identical" % ("ok " if ta == tb else "DIFF"))


if __name__ == "__main__":
    main()

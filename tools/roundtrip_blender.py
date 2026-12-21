"""Round-trip test: import an EDM with this add-on, export it with the official ED exporter.

Run headless (the ED add-on io_scene_edm must be installed in Blender, Windows only):

    blender -b --factory-startup --python tools/roundtrip_blender.py -- in.edm out.edm

If the ED add-on is not installed but unpacked somewhere, point EDM_ED_ADDON_DIR at the folder
that contains the io_scene_edm folder and set BLENDER_USER_SCRIPTS so Blender can find it.
Then compare the result with tools/compare_edm.py.
"""
import os
import sys

import addon_utils
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # repository root, so `edm_importer` is importable

extra = os.environ.get("EDM_ED_ADDON_DIR")
if extra:
    sys.path.append(os.path.join(extra, "io_scene_edm"))

import edm_importer  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
if len(argv) != 2:
    raise SystemExit("usage: ... -- in.edm out.edm")
src, dst = argv

edm_importer.register()
bpy.ops.wm.read_factory_settings(use_empty=True)
# enable ED first: the importer then builds ED material nodes and the VISIBLE property exists
addon_utils.enable("io_scene_edm", default_set=True, persistent=True)
bpy.ops.import_scene.edm(filepath=src)
result = bpy.ops.edm.export(filepath=dst)
print("ROUNDTRIP", os.path.basename(src), result)

# DCS World EDM Importer for Blender

**Import DCS World `.edm` 3D models into Blender.** A free Blender add-on that brings aircraft, cockpits and ground objects from DCS World (Eagle Dynamics) into Blender 4.2+ with their node hierarchy, animations, LOD levels and skinned meshes intact.

Ideal for DCS modders, livery and cockpit artists, 3D artists and anyone who wants to inspect, edit or re-texture DCS World models in Blender. Supports the EDM format used by DCS World (file version 10).

> Ищете, как импортировать модели DCS в Blender? Этот аддон импортирует файлы `.edm` из DCS World (самолёты, кабины, наземные объекты) в Blender со сборкой иерархии, анимаций и LOD.

---

> **Status.** Import is the main, working feature. **Export is experimental and unfinished:** the add-on
> only prepares the scene so that the official Eagle Dynamics exporter can write an EDM (see
> [Export back to EDM](#export-back-to-edm-experimental)). Animation export is **not finished**: some animations
> come out wrong (for example parts of the F-16 landing gear), and the export as a whole is not done properly yet
> (skinned parts become rigid parts, most texture slots are not linked, line geometry is dropped).
> Exported files are not verified in the game itself.

## Features

- **Native DCS EDM import** — `File > Import > DCS World (.edm)`
- **Full node hierarchy** — every EDM node becomes an Empty, parent/child links preserved
- **Static geometry** — meshes split by parent node, with materials named from the EDM file
- **Argument animation** — position, rotation and visibility keyframes; frame = (argument + 1) × 100, the same convention as the official ED exporter; frame 100 = argument 0, action names are `<argument>_<object>`
- **Hidden-at-rest parts** — parts that are invisible at argument 0 can be hidden automatically
- **LOD handling** — show only the most detailed level (LOD 0), other levels are imported hidden
- **Skinned meshes** — pilots, harnesses and flexible parts imported in bind pose and attached to their dominant bone
- **Connectors** — attachment points imported as Empties
- **Bounds filter (optional)** — drop stray triangles outside the model's bounding box
- **UV coordinates** — imported from the EDM vertex format (V flipped for Blender)
- **EDM materials (optional)** — if the official Eagle Dynamics exporter add-on (`io_scene_edm`) is enabled, materials are created as ED `EDM_Default_Material` nodes so the model can be re-exported with the ED exporter
- **Export-ready scene (with the ED exporter add-on)** — `Bounding_Box` empty from the root box, collision shells (`COLLISION_SHELL`), connectors (`CONNECTOR`), one `<name>_LOD_<n>_<distance>` collection per LOD level, visibility animation on the `VISIBLE` property
- **Coordinate conversion** — EDM axes are converted to Blender's Z-up system automatically

## Requirements

- Blender **4.2** or newer. Version 1.7.0 was tested on Blender 5.3.1 (earlier releases were tested from 3.3)
- For export: the official ED exporter add-on (Blender 4.2 / 4.5 / 5.1+ LTS, Windows)
- A `.edm` model file from DCS World (e.g. from your DCS installation's `Bazar` / `Mods` folders or your own exports)

## Installation

1. Download the repository as a ZIP, or clone it:
   ```bash
   git clone https://github.com/mercooler666/dcs-edm-importer-blender.git
   ```
2. Zip the `edm_importer` folder (it must contain `__init__.py` and `edm_parser.py`).
3. In Blender: **Edit > Preferences > Add-ons > Install...**, select the ZIP, then enable **DCS World EDM Importer**.

## Usage

1. **File > Import > DCS World (.edm)**
2. Select your `.edm` file.
3. Adjust the import options:

| Option | Default | Description |
|---|---|---|
| Animations | On | Import argument animations (frame = (argument + 1) × 100) |
| Hide parts hidden at rest | On | Hide meshes whose visibility is off at argument 0 |
| Show only LOD 0 | On | Show only the most detailed LOD; other levels are imported hidden |
| EDM materials | On | Build ED EDM Default Material nodes (needs the ED add-on enabled; otherwise plain materials) |
| Skinned meshes | On | Import pilot, harness and flexible skinned parts |
| Max part size (m) | 0 (auto) | Skip sub-parts larger than this; 0 = 1.5 × model bounding-box diagonal |
| Model bounds margin (m) | -1 (off) | Drop triangles outside the root bounding box plus this margin |

## Export back to EDM (experimental)

This add-on only **imports**. Exporting is **experimental and not finished**. Writing EDM is done by the official Eagle Dynamics exporter
([EagleDynamics/Blender-EDM-Exporter](https://github.com/EagleDynamics/Blender-EDM-Exporter)),
which is installed separately and is **not** bundled here (its binaries have their own EULA).
The importer prepares the scene the way that exporter expects:

1. Install and enable the ED add-on (`io_scene_edm`) **before** importing. It is Windows-only for export.
2. Import the `.edm` with the **EDM materials** option on.
3. Edit the model, then export with the ED exporter (`File > Export`, or `bpy.ops.edm.export`).

What the importer sets up for the ED exporter:

| In the EDM | In Blender |
|---|---|
| Materials | `EDM_Default_Material` nodes; texture names kept (placeholder images, no file needed); untextured colour kept |
| UV coordinates | UV map `UVMap` (V flipped) |
| Vertex normals | Custom normals + smooth shading (otherwise the re-exported model looks faceted) |
| Argument animation | Actions named `<argument>_<object>`, frame = (argument + 1) × 100 |
| Visibility by argument | Keys on the `VISIBLE` property |
| Root bounding box | `Bounding_Box` empty cube, type `BOUNDING_BOX` |
| Collision shells | Meshes of type `COLLISION_SHELL` |
| Connectors | Empties of type `CONNECTOR` |
| LOD levels | One `<name>_LOD_<n>_<distance>` collection per level |

Verified on Blender 5.3.1 with the ED add-on from the repository above, import then export on
DCS models: a delivery truck (`40b6m`), `f-16a` (LOD, 1382 visibility nodes, 1050 collision shells, connectors),
and pilot models with skinned parts. Root bounding box, argument animation keys, UV, texture names,
LOD ranges, visibility ranges and connector matrices came back identical; triangle counts matched
except for a few dozen (about 0.1 %), most likely degenerate triangles dropped on export.
**Not verified in DCS itself**, and **animation export is not finished**: in a ModelViewer comparison
of `f-16a` some animations were visibly wrong (a nose-gear part flew away); a quaternion sign fix was added afterwards
but has not been re-verified in the game. Treat exported animated models as a starting point, not a result.

Known limitations of the round trip (export is a work in progress):

- Animation export is incomplete: only the first argument of each node is imported, scale animation is not imported, and some animated parts are wrong after export.
- Skinned parts do not get their vertex normals imported (they look faceted).
- Skinned parts (pilots, harnesses) are imported as rigid meshes attached to their dominant bone, so they are exported as rigid parts, not skinned.
- Texture slot 0 is linked as Base Color and, for materials with tangent-space vertices, slot 1 as the normal map. Other slots (roughness/metal, glass textures, ...) are kept as unlinked image nodes; connect them by hand.
- `lines_material` geometry (cables, antennas: index type 1 = line list) is imported as edge-only meshes; the ED exporter cannot write render lines, so they are not exported. A handful of degenerate triangles can also be dropped.
- A single LOD level is exported without a LOD node (ED behaviour).
- LOD roots are unparented (the ED exporter requires it); animated LOD roots are not supported.

Round-trip test scripts: `tools/roundtrip_blender.py` (Blender, headless) and `tools/compare_edm.py` (plain Python).

## Supported files

- DCS World `.edm` models, format version **10**
- Verified during development on DCS aircraft and cockpit models, including MiG-29 and C-130J cockpits and F-16C / F-5E models

Other EDM versions are rejected with a clear error message.

## Keywords

DCS World, DCS EDM, EDM importer, Blender DCS, DCS to Blender, import DCS models, DCS 3D models, Eagle Dynamics, DCS aircraft Blender, DCS cockpit Blender, Blender addon, Blender 4.2, 3D model import, flight simulator models, DCS mod tools, импорт DCS в Blender, модели DCS Blender, аддон Blender DCS

## Credits

Created by **Aldo_Claude_Apache**. The add-on is an independent community tool and is not affiliated with or endorsed by Eagle Dynamics. DCS World and all related models are property of their respective owners.

## License

See the license file in this repository (to be added by the author).

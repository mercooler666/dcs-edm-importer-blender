# DCS World EDM Importer for Blender

**Import DCS World `.edm` 3D models into Blender.** A free Blender add-on that brings aircraft, cockpits and ground objects from DCS World (Eagle Dynamics) into Blender 4.2+ with their node hierarchy, animations, LOD levels and skinned meshes intact.

Ideal for DCS modders, livery and cockpit artists, 3D artists and anyone who wants to inspect, edit or re-texture DCS World models in Blender. Supports the EDM format used by DCS World (file version 10).

> Ищете, как импортировать модели DCS в Blender? Этот аддон импортирует файлы `.edm` из DCS World (самолёты, кабины, наземные объекты) в Blender со сборкой иерархии, анимаций и LOD.

---

## Features

- **Native DCS EDM import** — `File > Import > DCS World (.edm)`
- **Full node hierarchy** — every EDM node becomes an Empty, parent/child links preserved
- **Static geometry** — meshes split by parent node, with materials named from the EDM file
- **Argument animation** — position, rotation and visibility keyframes; EDM argument × 100 = frame number
- **Hidden-at-rest parts** — parts that are invisible at argument 0 can be hidden automatically
- **LOD handling** — show only the most detailed level (LOD 0), other levels are imported hidden
- **Skinned meshes** — pilots, harnesses and flexible parts imported in bind pose and attached to their dominant bone
- **Connectors** — attachment points imported as Empties
- **Bounds filter (optional)** — drop stray triangles outside the model's bounding box
- **Coordinate conversion** — EDM axes are converted to Blender's Z-up system automatically

## Requirements

- Blender **3.3** or newer. Tested on all versions from 3.3 to the latest release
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
| Animations | On | Import argument animations (frame = argument × 100) |
| Hide parts hidden at rest | On | Hide meshes whose visibility is off at argument 0 |
| Show only LOD 0 | On | Show only the most detailed LOD; other levels are imported hidden |
| Skinned meshes | On | Import pilot, harness and flexible skinned parts |
| Max part size (m) | 0 (auto) | Skip sub-parts larger than this; 0 = 1.5 × model bounding-box diagonal |
| Model bounds margin (m) | -1 (off) | Drop triangles outside the root bounding box plus this margin |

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

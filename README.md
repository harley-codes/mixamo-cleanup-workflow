# Mixamo Cleanup Workflow [AI Used]

An asset pipeline for cleaning up and repacking [Mixamo](https://www.mixamo.com/)
animation and model FBX exports. Mixamo exports come with messy file names,
`mixamorig:`-prefixed bones, and every animation take generically named
`mixamo.com`. This project normalizes that, then merges a full pack of
animations onto a single character model.

See [Claude.md](Claude.md) for the full behavior spec these scripts are
built against, including trigger phrases used when driving this repo with
Claude Code.

## Requirements

- Python 3.10+
- The [Autodesk FBX Python SDK](https://aps.autodesk.com/developer/overview/fbx-sdk) bindings (`import fbx`) installed for at least one Python
  interpreter on the machine.

Both scripts auto-detect a suitable interpreter on first run (see
`Scripts/Common/fbx_sdk.py`) and cache the result in
`Scripts/Common/sdk_config.json`, so once one is found you don't need to
think about it again. If detection ever fails, install the FBX Python SDK
bindings for your Python install, or delete `sdk_config.json` to force
re-detection.

## Layout

```
Animations/<PackName>/        Mixamo animation FBX exports, one folder per pack
Models/<ModelName>/           Mixamo model/character FBX exports
Repack/<Model>-<PackName>/    Task-Repack output: one merged model+animations FBX
Scripts/Common/               Shared Python helpers (FBX SDK locator, naming)
Scripts/Task-Cleanup/         cleanup.py
Scripts/Task-Repack/          repack.py
```

`.fbx` files are git-ignored throughout this repo (see `.gitignore`) - only
the scripts and folder structure are tracked. Add your own Mixamo exports
into `Animations/` and `Models/` locally.

## Usage

### Task-Cleanup

Normalizes file names to `Snake_Pascal_Case`, strips the `mixamorig:` prefix
from bone names, and renames each file's animation stack to match its
filename (lower snake_case). Never modifies the source folder - writes into
a sibling `<FolderName>-Cleaned` folder instead.

```
python Scripts\Task-Cleanup\cleanup.py "Animations\Pro-Melee-Axe-Pack"
python Scripts\Task-Cleanup\cleanup.py "Models\Prototype"
```

The folder argument must start with `Animations` or `Models`, given relative
to the project root. If the `-Cleaned` output folder already exists, the
script refuses to touch it - pass `--clean-existing` to wipe it and redo:

```
python Scripts\Task-Cleanup\cleanup.py "Animations\Pro-Melee-Axe-Pack" --clean-existing
```

### Task-Repack

Merges every animation from a Cleaned pack onto a Cleaned model, matching
bones by name, and writes a single merged FBX. Assumes both inputs have
already been through Task-Cleanup (bone names must match exactly). Never
modifies the source model file or animations folder.

```
python Scripts\Task-Repack\repack.py "Models\Prototype-Cleaned\Prototype.fbx" "Animations\Pro-Melee-Axe-Pack-Cleaned"
```

Output goes to `Repack\<Model>-<PackName>\`, where `<PackName>` has any
trailing `-Cleaned` stripped (e.g. the example above writes to
`Repack\Prototype-Pro-Melee-Axe-Pack\Prototype.fbx`). If that destination
already exists, pass `--clean-existing` to wipe it and redo:

```
python Scripts\Task-Repack\repack.py "Models\Prototype-Cleaned\Prototype.fbx" "Animations\Pro-Melee-Axe-Pack-Cleaned" --clean-existing
```

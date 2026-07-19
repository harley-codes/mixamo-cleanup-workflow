# New Mixamo Workflow

Asset pipeline for Mixamo animation/model exports.

## Layout
- `Animations/<PackName>/` - Mixamo animation FBX exports, one subfolder per pack.
- `Models/<ModelName>/` - Mixamo model/character FBX exports.
- `Repack/<Model>-<PackName>/` - Task-Repack output: one merged model+animations FBX.
- `Scripts/Common/` - shared Python helpers used by scripts in this repo.
- `Scripts/Task-Cleanup/` - the cleanup script described below.
- `Scripts/Task-Repack/` - the repack script described below.

## Task-Cleanup workflow

Trigger phrase: the user says something like "cleanup 'Animations\Pro-Melee-Axe-Pack'"
or "clean up Models\Prototype". When this happens, run:

```
python Scripts\Task-Cleanup\cleanup.py "Animations\Pro-Melee-Axe-Pack"
```

The folder argument must start with `Animations` or `Models` and be given
relative to the project root (this directory).

### What it does
1. **Never modifies the source folder.** All output goes into a sibling folder
   named `<FolderName>-Cleaned` (e.g. `Pro-Melee-Axe-Pack` -> `Pro-Melee-Axe-Pack-Cleaned`).
   Only the top-level pack folder gets the `-Cleaned` suffix; any nested
   subfolder names are preserved as-is.
2. **Renames every file to Snake_Pascal_Case.** Splits on any run of
   non-alphanumeric characters (spaces, dashes, periods, parentheses...),
   capitalizes each word, joins with `_`. Purely numeric tokens are kept as-is.
   Extensions are lowercased. Example:
   `standing idle looking ver. 1.fbx` -> `Standing_Idle_Looking_Ver_1.fbx`
3. **Strips the `mixamorig:` prefix from skeleton/bone node names** in every
   `.fbx` file in the copy, using the Autodesk FBX Python SDK. Only bone/joint
   node names are touched (meshes and materials are left alone).
4. **Renames the animation stack(s)/take(s) to match the file name**, lower
   snake_case. Mixamo leaves every export named `mixamo.com`; this renames it
   to e.g. `crouch_idle` for `Crouch_Idle.fbx`. If a file has more than one
   anim stack (rare - e.g. a reference skeleton file), they're suffixed
   `_1`, `_2`, ... and whichever stack was originally active stays active
   (`scene.ActiveAnimStackName` is updated explicitly, since the SDK does not
   follow a stack rename automatically). Each file is re-saved in its
   original FBX format (binary/ASCII) via the SDK's detected file format.
5. **Refuses to clobber a previous run.** If `<FolderName>-Cleaned` already
   exists, the script exits with an error instead of touching it. **Always
   confirm with the user before re-running with `--clean-existing`** - that
   flag wipes the existing `-Cleaned` folder and redoes it from scratch.

### FBX SDK precheck
`cleanup.py` needs a Python interpreter that can `import fbx`. It handles this
itself:
- On start, it tries `import fbx` in the current interpreter.
- If that fails, it calls `Scripts/Common/fbx_sdk.py`, which tries the cached
  interpreter in `Scripts/Common/sdk_config.json`, then probes PATH pythons
  and the `py -0p` launcher list until one successfully imports `fbx`.
- Once found, `cleanup.py` transparently re-launches itself under that
  interpreter and forwards all arguments - callers never need to know or
  specify which python.exe to use.
- Currently cached/verified interpreter:
  `C:\Users\harley\AppData\Local\Programs\Python\Python310\python.exe`
  (Autodesk FBX Python SDK 2020.3.9).

If cleanup ever reports it can't find `fbx` anywhere: either the SDK bindings
were removed from that Python install, or a new machine/Python setup needs
detecting. Delete `Scripts/Common/sdk_config.json` (or run
`python Scripts\Common\fbx_sdk.py --recheck`) to force re-detection, and ask
the user where the FBX Python SDK is installed if it still can't be found.

### Verified behavior
Tested against `Animations\Pro-Melee-Axe-Pack` (48 files): source folder was
left byte-for-byte untouched, all 48 files were copied and renamed into
`Pro-Melee-Axe-Pack-Cleaned`, all 65 `mixamorig:`-prefixed bones per file were
stripped in the copies only, and each file's anim stack was renamed to match
(e.g. `Crouch_Idle.fbx` -> stack `crouch_idle`). `Y_Bot.fbx` has 2 anim
stacks and correctly became `y_bot_1`/`y_bot_2` with the originally-active one
preserved as active. Also verified against `Models\Prototype`.

## Task-Repack workflow

Trigger phrase: the user says something like `Repack "Models\Prototype-Cleaned\Prototype.fbx" "Animations\Pro-Melee-Axe-Pack-Cleaned"`.
When this happens, run:

```
python Scripts\Task-Repack\repack.py "Models\Prototype-Cleaned\Prototype.fbx" "Animations\Pro-Melee-Axe-Pack-Cleaned"
```

Two arguments: a path to a single model `.fbx` file, and a path to an
animations folder. **Assumes both have already been through Task-Cleanup** -
bone names must match exactly between the model and every animation file (no
`mixamorig:` prefix) for anything to merge.

### What it does
1. **Never modifies the source model file or source animations folder.**
   Output goes into `Repack\<Model>-<PackName>\`, where `<Model>` is the model
   file's stem (e.g. `Prototype`) and `<PackName>` is the animations folder's
   name with a trailing `-Cleaned` stripped (e.g. `Pro-Melee-Axe-Pack-Cleaned`
   -> `Pro-Melee-Axe-Pack`). Example: `Repack\Prototype-Pro-Melee-Axe-Pack\`.
2. **Copies the model file into that folder** under its original name, then
   opens the copy with the Autodesk FBX Python SDK.
3. **For every `.fbx` in the animations folder**, opens it, and for each of
   its anim stacks (Task-Cleanup already named these to match the filename,
   e.g. `crouch_idle`), creates a matching anim stack + layer on the model
   and copies the Translation/Rotation/Scaling X/Y/Z curves from every bone
   in the animation file onto the same-named bone on the model
   (`FbxAnimCurve.CopyFrom`, which deep-copies keys). The stack's playback
   range (`GetLocalTimeSpan`/`SetLocalTimeSpan`) is copied too, since a new
   stack otherwise defaults to a zero-length range. The model's own original
   anim stack(s) are left in place - this is additive, not a replacement.
4. **Warns (doesn't fail) if 0 bones matched** for a given animation file -
   that means the model and animation skeletons don't share bone names, most
   likely because one side was never run through Task-Cleanup.
5. **Refuses to clobber a previous run**, same `--clean-existing` pattern as
   Task-Cleanup: if `Repack\<Model>-<PackName>\` already exists, it exits with
   an error. **Always confirm with the user before re-running with
   `--clean-existing`** - it wipes the existing output folder.

Uses the same FBX SDK precheck/self-relaunch mechanism as Task-Cleanup (see
above) via `Scripts\Common\fbx_sdk.py` - no separate setup needed.

### FBX SDK gotcha (important if this script is ever modified)
`fbx.FbxCriteria.ObjectType(fbx.FbxAnimStack.ClassId)` silently returns a
criteria that matches **nothing** if it's evaluated before any
`FbxManager` has been created in the process - `GetSrcObjectCount()` /
`GetSrcObject()` against it will report 0 objects even when the scene clearly
has anim stacks, with no error raised. There's no visible connection between
"manager not created yet" and "criteria object customer silently broken" -
it just returns empty results. Always create the `FbxManager` first, then
build any `FbxCriteria` object fresh, close to where it's used - don't cache
one at module load time or before manager creation. This cost real debugging
time once already; the fix in `repack.py` is to construct `stack_criteria`/
`layer_criteria` locally inside each function, right after the relevant
manager/scene already exists.

### Verified behavior
Tested with `Models\Prototype-Cleaned\Prototype.fbx` +
`Animations\Pro-Melee-Axe-Pack-Cleaned` (48 files, 49 anim stacks total incl.
`Y_Bot.fbx`'s 2): output `Repack\Prototype-Pro-Melee-Axe-Pack\Prototype.fbx`
ended up with 51 anim stacks (2 original + 49 merged), all with correct key
counts, curve values, and playback ranges matching the source animation
files. Source model (still only 2 stacks) and source animations folder (48
files) were both confirmed untouched afterward.

"""Task-Repack: merge every animation from a Cleaned animations pack onto a
Cleaned model, producing one FBX ready to use.

Assumes Task-Cleanup has already run on both inputs: bone names must match
between the model and the animation files (no "mixamorig:" prefix) for
anything to merge, and each animation file's own anim stack name is reused
as-is for the merged stack (Task-Cleanup already derived those from the
animation filenames).

Neither the source model file nor the source animations folder is ever
modified. All output goes into Repack/<Model>-<PackName>/, where <PackName>
has any trailing "-Cleaned" stripped from the animations folder's name.

Usage:
    python Scripts\\Task-Repack\\repack.py "Models\\Prototype-Cleaned\\Prototype.fbx" "Animations\\Pro-Melee-Axe-Pack-Cleaned"
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[1]
COMMON_DIR = PROJECT_ROOT / "Scripts" / "Common"
sys.path.insert(0, str(COMMON_DIR))


def _ensure_fbx_available() -> None:
    """If the current interpreter can't `import fbx`, find one that can and
    re-launch this script under it."""
    try:
        import fbx  # noqa: F401

        return
    except ImportError:
        pass

    from fbx_sdk import find_python_with_fbx

    python_path = find_python_with_fbx()
    if Path(python_path).resolve() == Path(sys.executable).resolve():
        raise RuntimeError(
            "Resolved interpreter still cannot import fbx; check the FBX SDK install."
        )

    result = subprocess.run([python_path, str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.exit(result.returncode)


_ensure_fbx_available()

import fbx  # noqa: E402  (deferred until _ensure_fbx_available confirms availability)

from naming import to_snake_pascal_case  # noqa: E402

ANIM_PROPERTIES = ("LclTranslation", "LclRotation", "LclScaling")
ANIM_CHANNELS = ("X", "Y", "Z")


def open_scene(manager, path: Path):
    """path is opened as-is - callers must never pass a path inside a source
    folder that must stay untouched, since the FBX SDK unconditionally
    extracts any embedded media to a "<name>.fbm" folder next to whatever
    path it opens, at import time. Pass a throwaway temp copy instead."""
    importer = fbx.FbxImporter.Create(manager, "")
    if not importer.Initialize(str(path), -1, manager.GetIOSettings()):
        raise RuntimeError(
            f"Failed to open {path}: {importer.GetStatus().GetErrorString()}"
        )
    file_format = importer.GetFileFormat()
    scene = fbx.FbxScene.Create(manager, path.stem)
    importer.Import(scene)
    importer.Destroy()
    return scene, file_format


def index_nodes_by_name(root_node) -> dict:
    index = {}

    def walk(node):
        index.setdefault(node.GetName(), node)
        for i in range(node.GetChildCount()):
            walk(node.GetChild(i))

    walk(root_node)
    return index


def copy_curves(src_node, dst_node, src_layer, dst_layer) -> bool:
    """Copy Translation/Rotation/Scaling XYZ curves for one bone from src to
    dst. Returns True if any channel actually had keys to copy."""
    copied_any = False
    for prop_name in ANIM_PROPERTIES:
        src_prop = getattr(src_node, prop_name)
        dst_prop = getattr(dst_node, prop_name)
        for channel in ANIM_CHANNELS:
            src_curve = src_prop.GetCurve(src_layer, channel, False)
            if src_curve is None or src_curve.KeyGetCount() == 0:
                continue
            dst_curve = dst_prop.GetCurve(dst_layer, channel, True)
            dst_curve.CopyFrom(src_curve)
            copied_any = True
    return copied_any


def merge_animation_file(
    manager, model_scene, model_node_index: dict, anim_src_path: Path, tmp_dir: Path, used_stack_names: set
) -> dict:
    tmp_anim_subdir = Path(tempfile.mkdtemp(dir=tmp_dir))
    tmp_anim_path = tmp_anim_subdir / anim_src_path.name
    shutil.copy2(anim_src_path, tmp_anim_path)
    anim_scene, _ = open_scene(manager, tmp_anim_path)
    try:
        stack_criteria = fbx.FbxCriteria.ObjectType(fbx.FbxAnimStack.ClassId)
        layer_criteria = fbx.FbxCriteria.ObjectType(fbx.FbxAnimLayer.ClassId)
        anim_node_index = index_nodes_by_name(anim_scene.GetRootNode())
        stacks_merged = []
        bones_merged = 0

        for i in range(anim_scene.GetSrcObjectCount(stack_criteria)):
            src_stack = anim_scene.GetSrcObject(stack_criteria, i)
            stack_name = src_stack.GetName()

            if stack_name in used_stack_names:
                print(f"    ! skipping duplicate anim stack name '{stack_name}'")
                continue

            src_layer = src_stack.GetMember(layer_criteria, 0)
            if src_layer is None:
                continue

            dst_stack = fbx.FbxAnimStack.Create(model_scene, stack_name)
            dst_layer = fbx.FbxAnimLayer.Create(model_scene, "Layer0")
            dst_stack.AddMember(dst_layer)
            dst_stack.SetLocalTimeSpan(src_stack.GetLocalTimeSpan())

            file_bones_merged = 0
            for bone_name, src_node in anim_node_index.items():
                dst_node = model_node_index.get(bone_name)
                if dst_node is None:
                    continue
                if copy_curves(src_node, dst_node, src_layer, dst_layer):
                    file_bones_merged += 1

            used_stack_names.add(stack_name)
            stacks_merged.append(stack_name)
            bones_merged += file_bones_merged

        return {"stacks": stacks_merged, "bones": bones_merged}
    finally:
        anim_scene.Destroy()


def resolve_repack_name(model_path: Path, animations_dir: Path) -> str:
    model_name = model_path.stem
    pack_name = animations_dir.name
    if pack_name.endswith("-Cleaned"):
        pack_name = pack_name[: -len("-Cleaned")]
    return f"{model_name}-{pack_name}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge all animations from a Cleaned pack onto a Cleaned model."
    )
    parser.add_argument(
        "model", help=r"Path to the model fbx, e.g. Models\Prototype-Cleaned\Prototype.fbx"
    )
    parser.add_argument(
        "animations",
        help=r"Path to the animations folder, e.g. Animations\Pro-Melee-Axe-Pack-Cleaned",
    )
    parser.add_argument(
        "--clean-existing",
        action="store_true",
        help="If the Repack destination folder already exists, wipe it and start fresh.",
    )
    args = parser.parse_args()

    model_path = (PROJECT_ROOT / args.model).resolve()
    animations_dir = (PROJECT_ROOT / args.animations).resolve()

    if not model_path.is_file():
        raise SystemExit(f"Model file not found: {model_path}")
    if not animations_dir.is_dir():
        raise SystemExit(f"Animations folder not found: {animations_dir}")

    anim_files = sorted(animations_dir.rglob("*.fbx"))
    if not anim_files:
        raise SystemExit(f"No .fbx files found in {animations_dir}")

    repack_name = resolve_repack_name(model_path, animations_dir)
    dest_dir = PROJECT_ROOT / "Repack" / repack_name
    if dest_dir.exists():
        if not args.clean_existing:
            raise SystemExit(
                f"Destination '{dest_dir}' already exists.\n"
                "Re-run with --clean-existing to confirm wiping it and starting fresh."
            )
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True)

    dest_model_name = f"{to_snake_pascal_case(repack_name)}{model_path.suffix.lower()}"
    dest_model_path = dest_dir / dest_model_name

    print(f"Model:       {model_path}")
    print(f"Animations:  {animations_dir}  ({len(anim_files)} file(s))")
    print(f"Destination: {dest_model_path}\n")

    manager = fbx.FbxManager.Create()
    try:
        ios = fbx.FbxIOSettings.Create(manager, fbx.IOSROOT)
        manager.SetIOSettings(ios)

        # Everything is imported from throwaway temp copies (never the source
        # model/animation files, never dest_model_path) because the FBX SDK
        # unconditionally extracts embedded media to a "<name>.fbm" folder
        # next to whatever path it opens, at import time. That folder must
        # still exist when we export with EXP_FBX_EMBEDDED below - the SDK
        # reads texture bytes back from it lazily rather than keeping them in
        # memory - so the whole merge+export happens inside this tempdir's
        # lifetime.
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_dir_path = Path(tmp_dir)
            tmp_model_path = tmp_dir_path / model_path.name
            shutil.copy2(model_path, tmp_model_path)

            model_scene, model_file_format = open_scene(manager, tmp_model_path)
            model_node_index = index_nodes_by_name(model_scene.GetRootNode())

            model_stack_criteria = fbx.FbxCriteria.ObjectType(fbx.FbxAnimStack.ClassId)
            used_stack_names = {
                model_scene.GetSrcObject(model_stack_criteria, i).GetName()
                for i in range(model_scene.GetSrcObjectCount(model_stack_criteria))
            }

            total_stacks = 0
            for anim_path in anim_files:
                result = merge_animation_file(
                    manager, model_scene, model_node_index, anim_path, tmp_dir_path, used_stack_names
                )
                total_stacks += len(result["stacks"])
                stacks_desc = ", ".join(result["stacks"]) or "none"
                print(f"  {anim_path.name} -> anim stack(s) [{stacks_desc}], {result['bones']} bone(s) keyed")
                if result["stacks"] and result["bones"] == 0:
                    print(
                        f"    ! WARNING: 0 bones matched for {anim_path.name} - "
                        "model and animation skeletons may not share bone names "
                        "(has this pack been through Task-Cleanup?)"
                    )

            ios.SetBoolProp(fbx.EXP_FBX_EMBEDDED, True)

            exporter = fbx.FbxExporter.Create(manager, "")
            if not exporter.Initialize(str(dest_model_path), model_file_format, manager.GetIOSettings()):
                raise RuntimeError(
                    f"Failed to save {dest_model_path}: {exporter.GetStatus().GetErrorString()}"
                )
            exporter.Export(model_scene)
            exporter.Destroy()
    finally:
        manager.Destroy()

    print(f"\nDone. Merged {total_stacks} anim stack(s) from {len(anim_files)} file(s) into '{dest_model_path}'.")


if __name__ == "__main__":
    main()

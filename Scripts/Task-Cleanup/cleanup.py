"""Task-Cleanup: normalize file names and strip the "mixamorig:" bone prefix
from an Animations/ or Models/ asset folder.

The source folder is NEVER modified. All output goes into a sibling folder
named "<FolderName>-Cleaned".

Usage:
    python Scripts\\Task-Cleanup\\cleanup.py "Animations\\Pro-Melee-Axe-Pack"
    python Scripts\\Task-Cleanup\\cleanup.py "Models\\Prototype" --clean-existing
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[1]
COMMON_DIR = PROJECT_ROOT / "Scripts" / "Common"
sys.path.insert(0, str(COMMON_DIR))

MIXAMO_PREFIX = "mixamorig:"


def _ensure_fbx_available() -> None:
    """If the current interpreter can't `import fbx`, find one that can and
    re-launch this script under it, so callers never have to think about
    which python.exe to use."""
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


def strip_mixamo_prefix(node, count: dict) -> None:
    name = node.GetName()
    if name.startswith(MIXAMO_PREFIX):
        node.SetName(name[len(MIXAMO_PREFIX):])
        count["renamed"] += 1
    for i in range(node.GetChildCount()):
        strip_mixamo_prefix(node.GetChild(i), count)


def rename_anim_stacks(scene, base_name: str) -> list:
    """Rename every FbxAnimStack (Mixamo leaves these as "mixamo.com") to
    base_name, keeping scene.ActiveAnimStackName pointed at whichever stack
    was originally active. Returns the list of new names actually written."""
    criteria = fbx.FbxCriteria.ObjectType(fbx.FbxAnimStack.ClassId)
    stack_count = scene.GetSrcObjectCount(criteria)
    if stack_count == 0:
        return []

    active_original = scene.ActiveAnimStackName.Get()
    new_names = []
    for i in range(stack_count):
        stack = scene.GetSrcObject(criteria, i)
        original_name = stack.GetName()
        new_name = base_name if stack_count == 1 else f"{base_name}_{i + 1}"
        stack.SetName(new_name)
        new_names.append(new_name)
        if original_name == active_original:
            scene.ActiveAnimStackName.Set(new_name)
    return new_names


def clean_fbx_file(src_path: Path, dest_path: Path, anim_stack_name: str) -> dict:
    """Import from a throwaway temp copy of src_path (never dest_path) so that
    if the FBX SDK extracts embedded textures to a "<name>.fbm" folder during
    import - which it does unconditionally, next to whatever path it opens,
    regardless of any IOSettings - that folder lands in a temp dir instead of
    the destination folder. The SDK reads texture bytes back from that
    extracted .fbm folder lazily at export time (it doesn't keep them in
    memory), so the temp dir - and thus the extracted files - must still
    exist when Export() runs; only delete it after Export() returns. With
    EXP_FBX_EMBEDDED set, that re-embeds the media into dest_path itself."""
    manager = fbx.FbxManager.Create()
    try:
        ios = fbx.FbxIOSettings.Create(manager, fbx.IOSROOT)
        manager.SetIOSettings(ios)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir) / src_path.name
            shutil.copy2(src_path, tmp_path)

            importer = fbx.FbxImporter.Create(manager, "")
            if not importer.Initialize(str(tmp_path), -1, manager.GetIOSettings()):
                raise RuntimeError(
                    f"Failed to open {src_path}: {importer.GetStatus().GetErrorString()}"
                )
            file_format = importer.GetFileFormat()

            scene = fbx.FbxScene.Create(manager, "scene")
            importer.Import(scene)
            importer.Destroy()

            count = {"renamed": 0}
            strip_mixamo_prefix(scene.GetRootNode(), count)
            new_stack_names = rename_anim_stacks(scene, anim_stack_name)

            ios.SetBoolProp(fbx.EXP_FBX_EMBEDDED, True)

            exporter = fbx.FbxExporter.Create(manager, "")
            if not exporter.Initialize(str(dest_path), file_format, manager.GetIOSettings()):
                raise RuntimeError(
                    f"Failed to save {dest_path}: {exporter.GetStatus().GetErrorString()}"
                )
            exporter.Export(scene)
            exporter.Destroy()

        return {"bones": count["renamed"], "stack_names": new_stack_names}
    finally:
        manager.Destroy()


def build_destination_name(filename: str) -> str:
    stem, sep, ext = filename.rpartition(".")
    if not sep:
        return to_snake_pascal_case(filename)
    return f"{to_snake_pascal_case(stem)}.{ext.lower()}"


def clean_folder(source: Path, dest: Path, clean_existing: bool) -> None:
    if dest.exists():
        if not clean_existing:
            raise SystemExit(
                f"Destination '{dest}' already exists.\n"
                "Re-run with --clean-existing to confirm wiping it and starting fresh."
            )
        shutil.rmtree(dest)

    dest.mkdir(parents=True)

    total_files = 0
    total_bones_renamed = 0
    total_stacks_renamed = 0

    for src_dir, _dirnames, filenames in os.walk(source):
        rel_dir = Path(src_dir).relative_to(source)
        dest_dir = dest / rel_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

        used_names = set()
        for filename in sorted(filenames):
            new_name = build_destination_name(filename)
            final_name = new_name
            suffix = 2
            while final_name.lower() in used_names:
                stem, sep, ext = new_name.rpartition(".")
                final_name = f"{stem}_{suffix}.{ext}" if sep else f"{new_name}_{suffix}"
                suffix += 1
            used_names.add(final_name.lower())

            src_file = Path(src_dir) / filename
            dest_file = dest_dir / final_name
            total_files += 1

            if src_file.suffix.lower() == ".fbx":
                anim_stack_name = dest_file.stem.lower()
                result = clean_fbx_file(src_file, dest_file, anim_stack_name)
                total_bones_renamed += result["bones"]
                total_stacks_renamed += len(result["stack_names"])
                stacks_desc = ", ".join(result["stack_names"]) or "none"
                print(
                    f"  {filename} -> {final_name}  "
                    f"({result['bones']} bone name(s) cleaned, "
                    f"anim stack(s) -> {stacks_desc})"
                )
            else:
                shutil.copy2(src_file, dest_file)
                print(f"  {filename} -> {final_name}")

    print(
        f"\nDone. {total_files} file(s) copied to '{dest}', "
        f"{total_bones_renamed} bone name(s) cleaned and "
        f"{total_stacks_renamed} anim stack(s) renamed across all fbx files."
    )


def resolve_paths(raw_arg: str) -> tuple[Path, Path]:
    rel = Path(raw_arg.strip().strip("/\\"))
    if rel.parts[0] not in ("Animations", "Models"):
        raise SystemExit(
            f"Path must start with 'Animations' or 'Models', got '{raw_arg}'."
        )

    source = (PROJECT_ROOT / rel).resolve()
    if not source.is_dir():
        raise SystemExit(f"Source folder not found: {source}")

    dest = source.parent / f"{source.name}-Cleaned"
    return source, dest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Clean up an Animations/ or Models/ asset folder without touching the original."
    )
    parser.add_argument(
        "folder",
        help=r"Folder path relative to the project root, e.g. Animations\Pro-Melee-Axe-Pack",
    )
    parser.add_argument(
        "--clean-existing",
        action="store_true",
        help="If the destination '-Cleaned' folder already exists, wipe it and start fresh.",
    )
    args = parser.parse_args()

    source, dest = resolve_paths(args.folder)
    print(f"Source:      {source}")
    print(f"Destination: {dest}\n")
    clean_folder(source, dest, args.clean_existing)


if __name__ == "__main__":
    main()

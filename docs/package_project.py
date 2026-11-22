from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

project = Path(__file__).resolve().parents[1]
archive = project.parent / "OrfoGid-submission.zip"
excluded_dirs = {".git", ".venv", "__pycache__", "edge-profile"}
excluded_names = {"koboldcpp.exe"}
excluded_suffixes = {".gguf", ".log", ".pyc"}

with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=7) as zf:
    for path in sorted(project.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(project)
        if any(part in excluded_dirs for part in rel.parts):
            continue
        if path.name in excluded_names or path.suffix.lower() in excluded_suffixes:
            continue
        zf.write(path, Path("OrfoGid") / rel)

with ZipFile(archive, "r") as zf:
    print(f"Архив создан: {archive}")
    print(f"Файлов в архиве: {len(zf.namelist())}")
    print(f"Размер: {archive.stat().st_size} байт")

"""Zip one staged release folder, preserving its name, UTF-8 paths and executable bits."""
import stat
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def package(folder: Path, target: Path):
    if folder.is_symlink() or not folder.is_dir() or folder.resolve() in target.resolve().parents:
        raise ValueError("Expected a staging folder and a separate ZIP destination.")
    entries = []
    with ZipFile(target, 'x', compression=ZIP_DEFLATED) as archive:
        for path in [folder, *sorted(folder.rglob('*'))]:
            mode = path.lstat().st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError("Release packages accept only regular files and directories.")
            name = path.relative_to(folder.parent).as_posix()
            entries.append(name + ('/' if stat.S_ISDIR(mode) else ''))
            archive.write(path, name)

    # Some Mac archivers write UTF-8 bytes without the ZIP language flag.
    # Finder can read them but other extractors may silently rename files,
    # breaking the reader's relative links and invalidating file checks.
    with ZipFile(target) as archive:
        if archive.namelist() != entries or archive.testzip() is not None:
            raise ValueError("Unexpected names or damaged release contents.")
        for entry in archive.infolist():
            if not entry.filename.isascii() and not (entry.flag_bits & 0x800):
                raise ValueError("ZIP entry has no UTF-8 flag.")
            path = folder.parent / entry.filename
            if (entry.external_attr >> 16) & 0o111 != path.stat().st_mode & 0o111:
                raise ValueError("ZIP entry changed executable permissions.")


if __name__ == '__main__':
    package(Path(sys.argv[1]), Path(sys.argv[2]))

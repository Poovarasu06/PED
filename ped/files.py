"""Bounded file intake and non-overwriting exports."""
import os
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile

MAX_FILE = 128 * 1024 * 1024
MAX_XML = 48 * 1024 * 1024
MAX_SCHEMA = 1024 * 1024


class BillingError(ValueError):
    """A problem staff can correct before proceeding."""


def check_size(path: Path, limit: int = MAX_FILE) -> None:
    if not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise BillingError("Choose a non-empty local file within the supported size limit.")


def read_limited(path: Path, limit: int) -> bytes:
    check_size(path, limit)
    with path.open("rb") as handle:
        contents = handle.read(limit + 1)
    if len(contents) > limit:
        raise BillingError("The selected file exceeds the supported size limit.")
    return contents


def inspect_excel_archive(path: Path) -> None:
    with ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 4000 or sum(m.file_size for m in members) > 256 * 1024 * 1024:
            raise BillingError("The workbook expands beyond the supported size limit.")


def save_as(source: Path, destination: Path) -> None:
    if source.suffix.lower() != destination.suffix.lower():
        raise BillingError(f"Use the {source.suffix} file extension for this export.")
    if destination.exists():
        raise BillingError("That filename already exists. Choose a new name.")
    with tempfile.TemporaryDirectory(prefix=".ped-export-", dir=destination.parent) as folder:
        ready = Path(folder) / "export"
        shutil.copyfile(source, ready)
        try:
            os.link(ready, destination)
        except FileExistsError as exc:
            raise BillingError("That filename already exists. Choose a new name.") from exc
        except OSError as exc:
            raise BillingError("Choose an output folder on a drive that supports hard links.") from exc

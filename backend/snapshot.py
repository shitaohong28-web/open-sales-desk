"""Local backup. Run with the same user who owns the data directory."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import argparse
import os
import shutil
import sqlite3


def checksum(path):
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def backup(records: Path, dest: Path):
    records, dest = records.absolute(), dest.absolute()
    if (records.resolve() != records or dest.resolve() != dest
            or records == dest or records in dest.parents):
        raise ValueError("Use real, separate data and backup directories")
    database = records / "sales.db"
    uploads = records / "uploads"
    if not database.is_file() or not uploads.is_dir():
        raise FileNotFoundError("No initialized workspace at this location")
    sources = [database, uploads]
    ledger = records / "external-calls.sqlite3"
    if ledger.exists():
        sources.append(ledger)
    if any(f.resolve() != f or f.is_symlink() for f in sources):
        raise ValueError("Refusing linked data files")
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    target = dest / stamp
    temp = dest / ("incomplete-" + stamp)
    temp.mkdir(mode=0o700)
    (temp / "uploads").mkdir(mode=0o700)
    sums = []
    for path in sources:
        if path == uploads:
            continue
        output = temp / path.name
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=8)) as src, \
             closing(sqlite3.connect(str(output))) as db:
            src.backup(db)
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("The database did not pass its integrity check")
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("The database has invalid links")
        sums.append(checksum(output) + "  " + path.name)
    for base, folders, files in os.walk(uploads, followlinks=False, onerror=_raise):
        for name in folders + files:
            file = Path(base) / name
            if file.resolve() != file or file.is_symlink():
                raise ValueError("Refusing linked uploads")
            relative = file.relative_to(records)
            out = temp / relative
            if file.is_dir():
                out.mkdir(mode=0o700)
                continue
            if not file.is_file():
                raise ValueError("Unexpected item in uploads")
            shutil.copyfile(file, out)
            original = checksum(file)
            if checksum(out) != original:
                raise ValueError("A file changed while the backup was running. Retry after uploads finish.")
            sums.append(original + "  " + relative.as_posix())
    (temp / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf8")
    temp.rename(target)
    return target


def _raise(error):
    raise error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Back up a local sales workspace including uploaded files.")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--to", type=Path, required=True)
    args = parser.parse_args()
    print("Backup verified:", backup(args.data, args.to))

from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from snapshot import backup


def test_snapshot_is_restorable_and_skips_local_credentials(tmp_path):
    source = tmp_path.resolve() / "data"
    nested = source / "uploads" / "guides"
    nested.mkdir(parents=True)
    (nested / "desk.txt").write_text("product info")
    for key in ("mailbox.dpapi", "model.dpapi", "first-setup.txt", ".env"):
        (source / key).write_text("fixture")
    with closing(sqlite3.connect(source / "sales.db")) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT)")
        db.execute("INSERT INTO products(name) VALUES('Desk')")
        db.commit()
        saved = backup(source, source.parent / "backups")
        db.execute("UPDATE products SET name='Chair'")
        db.commit()
    assert {p.name for p in saved.iterdir()} == {"sales.db", "uploads", "SHA256SUMS"}
    assert (saved / "uploads" / "guides" / "desk.txt").read_text() == "product info"
    for row in (saved / "SHA256SUMS").read_text().splitlines():
        digest, name = row.split("  ", 1)
        assert digest == sha256((saved / name).read_bytes()).hexdigest()
    with closing(sqlite3.connect((saved / "sales.db").as_uri()+"?mode=ro", uri=True)) as db:
        assert db.execute("SELECT name FROM products").fetchall() == [("Desk",)]
    with pytest.raises(ValueError):
        backup(source, source / "uploads" / "copies")

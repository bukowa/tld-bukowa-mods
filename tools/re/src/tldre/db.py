"""SQLite storage for extracted data and the read-only queries behind `tldre q`."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS functions (
    address   INTEGER PRIMARY KEY,
    name      TEXT NOT NULL,          -- Ghidra name (namespace::name)
    kind      TEXT NOT NULL,          -- method | generic | helper | other
    asm       TEXT,
    type      TEXT,                   -- .NET declaring type (methods only)
    method    TEXT,                   -- .NET method name (methods only)
    size      INTEGER NOT NULL,
    signature TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pseudocode (
    address INTEGER PRIMARY KEY,
    status  TEXT NOT NULL CHECK (status IN ('ok', 'timeout', 'error', 'skipped')),
    c_code  TEXT,
    error   TEXT,
    ms      INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS refs (
    from_fn INTEGER NOT NULL,
    to_addr INTEGER NOT NULL,
    kind    TEXT NOT NULL CHECK (kind IN ('call', 'data')),
    PRIMARY KEY (from_fn, to_addr, kind)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS globals (
    address INTEGER PRIMARY KEY,
    kind    TEXT NOT NULL,
    name    TEXT NOT NULL,
    symbol  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fields (
    type      TEXT NOT NULL,
    name      TEXT NOT NULL,
    offset    INTEGER,
    ftype     TEXT NOT NULL,
    is_static INTEGER NOT NULL
);
"""

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_functions_name ON functions (name);
CREATE INDEX IF NOT EXISTS idx_functions_type ON functions (type, method);
CREATE INDEX IF NOT EXISTS idx_refs_to ON refs (to_addr, kind);
CREATE INDEX IF NOT EXISTS idx_globals_kind ON globals (kind);
CREATE INDEX IF NOT EXISTS idx_fields_type ON fields (type);
"""


@dataclass(frozen=True, slots=True)
class FunctionRow:
    address: int
    name: str
    kind: str
    asm: str | None
    type: str | None
    method: str | None
    size: int
    signature: str


@dataclass(frozen=True, slots=True)
class PseudocodeRow:
    address: int
    status: str
    c_code: str | None
    error: str | None
    ms: int


class Writer:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA journal_mode=OFF")
        self.conn.execute("PRAGMA synchronous=OFF")
        self.conn.executescript(SCHEMA)

    def meta(self, items: dict[str, object]) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO meta VALUES (?, ?)", [(k, str(v)) for k, v in items.items()]
        )

    def functions(self, rows: Iterable[FunctionRow]) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO functions VALUES (?,?,?,?,?,?,?,?)",
            [
                (r.address, r.name, r.kind, r.asm, r.type, r.method, r.size, r.signature)
                for r in rows
            ],
        )

    def pseudocode(self, rows: Sequence[PseudocodeRow]) -> None:
        self.conn.executemany(
            "INSERT OR REPLACE INTO pseudocode VALUES (?,?,?,?,?)",
            [(r.address, r.status, r.c_code, r.error, r.ms) for r in rows],
        )

    def refs(self, rows: Iterable[tuple[int, int, str]]) -> None:
        self.conn.executemany("INSERT OR IGNORE INTO refs VALUES (?,?,?)", rows)

    def globals(self, rows: Iterable[tuple[int, str, str, str]]) -> None:
        self.conn.executemany("INSERT OR REPLACE INTO globals VALUES (?,?,?,?)", rows)

    def fields(self, rows: Iterable[tuple[str, str, int | None, str, int]]) -> None:
        self.conn.executemany("INSERT INTO fields VALUES (?,?,?,?,?)", rows)

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.executescript(INDEXES)
        self.conn.commit()
        self.conn.close()


# --- queries -----------------------------------------------------------------------------


class Reader:
    def __init__(self, path: Path) -> None:
        if not path.exists():
            raise FileNotFoundError(f"database not found: {path} (run `tldre extract`)")
        self.conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row

    def resolve(self, ref: str) -> list[sqlite3.Row]:
        """Functions matching `0xADDR`, `Type.Method`, `Type::Method` or a name substring."""
        ref = ref.strip()
        if ref.lower().startswith("0x"):
            return self.conn.execute(
                "SELECT * FROM functions WHERE address = ?", (int(ref, 16),)
            ).fetchall()
        for sep in ("::", "."):
            if sep in ref:
                type_part, _, method = ref.rpartition(sep)
                rows = self.conn.execute(
                    "SELECT * FROM functions WHERE method = ? AND (type = ? OR type LIKE ?) "
                    "ORDER BY address",
                    (method, type_part, f"%.{type_part}"),
                ).fetchall()
                if rows:
                    return rows
        exact = self.conn.execute(
            "SELECT * FROM functions WHERE name = ? ORDER BY address", (ref,)
        ).fetchall()
        if exact:
            return exact
        return self.sym(ref, limit=50)

    def sym(self, needle: str, limit: int = 200) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM functions WHERE instr(lower(name), lower(?)) > 0 ORDER BY name LIMIT ?",
            (needle, limit),
        ).fetchall()

    def code(self, address: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM pseudocode WHERE address = ?", (address,)
        ).fetchone()

    def callers(self, address: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT f.address, f.name, r.kind FROM refs r JOIN functions f ON f.address = r.from_fn "
            "WHERE r.to_addr = ? ORDER BY f.name",
            (address,),
        ).fetchall()

    def callees(self, address: int) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT r.to_addr AS address, coalesce(f.name, g.symbol) AS name, r.kind "
            "FROM refs r LEFT JOIN functions f ON f.address = r.to_addr "
            "LEFT JOIN globals g ON g.address = r.to_addr "
            "WHERE r.from_fn = ? ORDER BY r.kind, name",
            (address,),
        ).fetchall()

    def grep(self, needle: str, limit: int = 100) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT f.address, f.name, p.c_code FROM pseudocode p JOIN functions f "
            "ON f.address = p.address WHERE p.status = 'ok' AND instr(p.c_code, ?) > 0 "
            "ORDER BY f.name LIMIT ?",
            (needle, limit),
        ).fetchall()

    def strings(self, needle: str, limit: int = 100) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT g.address, g.name, g.symbol, "
            "(SELECT group_concat(f.name, ', ') FROM refs r JOIN functions f "
            " ON f.address = r.from_fn WHERE r.to_addr = g.address) AS used_by "
            "FROM globals g WHERE g.kind = 'StringLiteral' AND instr(lower(g.name), lower(?)) > 0 "
            "ORDER BY g.name LIMIT ?",
            (needle, limit),
        ).fetchall()

    def fields(self, type_name: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM fields WHERE type = ? OR type LIKE ? ORDER BY is_static, offset",
            (type_name, f"%.{type_name}"),
        ).fetchall()

    def sql(self, query: str) -> list[sqlite3.Row]:
        return self.conn.execute(query).fetchall()

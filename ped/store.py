"""Local batch storage, audit history and versioned exports."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
from uuid import uuid4

from .excel import PROCESSED_FIELDS, Reading, original_index, process, workbook_rows, write_workbook
from .files import BillingError, MAX_SCHEMA, MAX_XML, check_size, save_as
from .xmlio import Format, exclude, review

SCHEMA = """
CREATE TABLE IF NOT EXISTS batch (
    id TEXT PRIMARY KEY,
    created TEXT NOT NULL,
    kind TEXT NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    validated INTEGER NOT NULL DEFAULT 0,
    filtered INTEGER NOT NULL DEFAULT 0,
    defaulted_export INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS artifact (
    batch TEXT NOT NULL REFERENCES batch,
    kind TEXT NOT NULL,
    version INTEGER NOT NULL,
    path TEXT NOT NULL,
    label TEXT NOT NULL,
    PRIMARY KEY (batch, kind, version)
);
CREATE TABLE IF NOT EXISTS source_row (
    batch TEXT NOT NULL REFERENCES batch,
    consumer TEXT NOT NULL,
    sheet TEXT NOT NULL,
    line INTEGER NOT NULL,
    fields TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS source_row_lookup ON source_row(batch, consumer);
CREATE TABLE IF NOT EXISTS reading (
    batch TEXT NOT NULL REFERENCES batch,
    fields TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS removal (
    id INTEGER PRIMARY KEY,
    batch TEXT NOT NULL REFERENCES batch,
    version INTEGER NOT NULL,
    consumer TEXT NOT NULL,
    removed_at TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    original_fields TEXT NOT NULL,
    xml_fields TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event (
    id INTEGER PRIMARY KEY,
    batch TEXT NOT NULL REFERENCES batch,
    created TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dump(value):
    return json.dumps(value, ensure_ascii=False, default=str)


def excel_integer(value):
    return str(value) if isinstance(value, int) and abs(value) >= 10**15 else value


class Workspace:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, *, write=False):
        db = sqlite3.connect(self.directory / "work.sqlite3", timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @contextmanager
    def operation(self, *, kind=None):
        folder = self.directory / uuid4().hex
        folder.mkdir(mode=0o700)
        try:
            with self.connect(write=True) as db:
                if kind is not None:
                    db.execute("INSERT INTO batch(id, created, kind) VALUES (?, ?, ?)",
                               (folder.name, now(), kind))
                yield folder, db
        except BaseException:
            if folder.exists():
                shutil.rmtree(folder)
            raise

    @staticmethod
    def event(db, batch, action, detail):
        db.execute("INSERT INTO event(batch, created, action, detail) VALUES (?, ?, ?, ?)",
                   (batch, now(), action, dump(detail)))

    def register(self, db, batch, kind, version, path, label=None):
        db.execute("INSERT INTO artifact VALUES (?, ?, ?, ?, ?)",
                   (batch, kind, version, path.relative_to(self.directory).as_posix(), label or path.name))

    def snapshot(self, folder, source, name, *, limit=None):
        if limit is None:
            check_size(source)
        else:
            check_size(source, limit)
        destination = folder / f"{name}{source.suffix.lower()}"
        shutil.copyfile(source, destination)
        if limit is None:
            check_size(destination)
        else:
            check_size(destination, limit)
        return destination

    def add_source_rows(self, db, batch, index):
        db.executemany("INSERT INTO source_row VALUES (?, ?, ?, ?, ?)", (
            (batch, entry.consumer, entry.sheet, entry.row, dump(entry.fields))
            for entries in index.values() for entry in entries
        ))

    def import_excel(self, excel: Path, month, year, *, template: Path | None = None, allow_zero_export=False):
        with self.operation(kind="Excel") as (folder, db):
            batch = folder.name
            source = self.snapshot(folder, excel, "source")
            data = process(source, month, year, allow_zero_export=allow_zero_export)
            self.register(db, batch, "Original Excel", 0, source, excel.name)
            if template:
                if template.suffix.lower() != ".xlsm":
                    raise BillingError("Choose an .xlsm macro reference workbook.")
                reference = self.snapshot(folder, template, "macro-reference")
                try:
                    with workbook_rows(reference):
                        pass
                except Exception as exc:
                    raise BillingError("The macro reference is not a readable .xlsm file.") from exc
                self.register(db, batch, "Macro reference", 0, reference, template.name)
            self.add_source_rows(db, batch, data.originals)
            db.executemany("INSERT INTO reading VALUES (?, ?)",
                           ((batch, dump(row.values())) for row in data.readings))
            processed = folder / "processed.xlsx"
            write_workbook(processed, "Processed readings", PROCESSED_FIELDS,
                           (tuple(map(excel_integer, row.values())) for row in data.readings))
            self.register(db, batch, "Processed Excel", 0, processed)
            db.execute("UPDATE batch SET total=?, filtered=?, defaulted_export=? WHERE id=?",
                       (len(data.readings), data.filtered, data.defaulted_export, batch))
            self.event(db, batch, "Excel processed", {
                "month": month, "year": year, "kept": len(data.readings),
                "filtered": data.filtered, "zero_export_confirmed": allow_zero_export,
                "zero_export_rows": data.defaulted_export,
            })
        return batch

    def import_xml(self, xml: Path, schema: Path, *, excel: Path | None = None):
        if xml.suffix.lower() != ".xml" or schema.suffix.lower() != ".xsd":
            raise BillingError("Choose an XML file and an XSD schema.")
        with self.operation(kind="XML") as (folder, db):
            batch = folder.name
            original = self.snapshot(folder, xml, "original", limit=MAX_XML)
            xsd = self.snapshot(folder, schema, "schema", limit=MAX_SCHEMA)
            fmt = Format(xsd)
            _, tree = fmt.load(original)
            total = len(fmt.records(tree))
            if excel:
                source = self.snapshot(folder, excel, "source")
                self.add_source_rows(db, batch, original_index(source))
                self.register(db, batch, "Original Excel", 0, source, excel.name)
            self.register(db, batch, "Original XML", 0, original, xml.name)
            self.register(db, batch, "XSD", 0, xsd, schema.name)
            db.execute("UPDATE batch SET total=?, validated=1 WHERE id=?", (total, batch))
            self.event(db, batch, "XML imported and validated", {"records": total, "source_attached": bool(excel)})
        return batch

    def artifact(self, db, batch, kind, version=None):
        sql = "SELECT * FROM artifact WHERE batch=? AND kind=?"
        params = [batch, kind]
        if version is not None:
            sql += " AND version=?"
            params.append(version)
        return db.execute(sql + " ORDER BY version DESC LIMIT 1", params).fetchone()

    def path(self, artifact):
        return self.directory / artifact["path"]

    def generate(self, batch, schema: Path, *, reference="", upload_date="", include_count=False):
        if schema.suffix.lower() != ".xsd":
            raise BillingError("Choose an XSD schema file.")
        with self.operation() as (folder, db):
            if self.artifact(db, batch, "Original XML"):
                raise BillingError("This batch already has original XML. Create a new Excel batch to generate another.")
            readings = [Reading(*json.loads(row[0])) for row in
                        db.execute("SELECT fields FROM reading WHERE batch=? ORDER BY rowid", (batch,))]
            if not readings:
                raise BillingError("Process a source workbook first.")
            xsd = self.snapshot(folder, schema, "schema", limit=MAX_SCHEMA)
            xml = folder / "generated.xml"
            xml.write_bytes(Format(xsd).generate(readings, reference=reference, upload_date=upload_date,
                                                 include_count=include_count))
            self.register(db, batch, "Original XML", 0, xml)
            self.register(db, batch, "XSD", 0, xsd, schema.name)
            db.execute("UPDATE batch SET validated=1 WHERE id=?", (batch,))
            self.event(db, batch, "XML generated and validated", {"records": len(readings)})

    def xml_state(self, db, batch):
        active = self.artifact(db, batch, "Regenerated XML") or self.artifact(db, batch, "Original XML")
        xsd = self.artifact(db, batch, "XSD")
        if not active or not xsd:
            raise BillingError("Import or generate XML before reviewing exclusions.")
        return Format(self.path(xsd)), self.path(active), active["version"]

    def preview(self, batch, pasted):
        with self.connect() as db:
            fmt, source, version = self.xml_state(db, batch)
            return version, review(fmt, source, pasted)

    def apply(self, batch, version, selection, *, approved=False, recount=False):
        if not approved:
            raise BillingError("Review and confirm the exclusions first.")
        with self.operation() as (folder, db):
            fmt, source, active_version = self.xml_state(db, batch)
            if active_version != version:
                raise BillingError("A newer XML version exists. Review the exclusions again.")
            xml = folder / f"regenerated-v{version + 1}.xml"
            xml.write_bytes(exclude(fmt, source, selection, recount=recount))
            self.register(db, batch, "Regenerated XML", version + 1, xml)
            _, original = fmt.load(source)
            matches = set(selection.matched)
            removed_at = now()
            for key, record in fmt.records(original):
                if key not in matches:
                    continue
                entries = [
                    {"sheet": entry["sheet"], "line": entry["line"], "fields": json.loads(entry["fields"])}
                    for entry in db.execute("SELECT * FROM source_row WHERE batch=? AND consumer=?", (batch, key))
                ]
                db.execute("""INSERT INTO removal(batch, version, consumer, removed_at, original_fields, xml_fields)
                              VALUES (?, ?, ?, ?, ?, ?)""",
                           (batch, version + 1, key, removed_at, dump(entries),
                            dump({child.tag: child.text for child in record if isinstance(child.tag, str)})))
            self.event(db, batch, "Exclusions confirmed and XML validated", {
                "version": version + 1, "previous_records": selection.total, "entered": selection.entered,
                "matched": len(selection.matched), "unmatched": len(selection.unmatched),
                "ambiguous": len(selection.ambiguous), "duplicate_ids": len(selection.duplicates),
                "removed": len(matches), "remaining": selection.remaining, "count_updated": selection.has_count,
            })
        return version + 1

    def batches(self):
        with self.connect() as db:
            return db.execute("SELECT * FROM batch ORDER BY created DESC, rowid DESC").fetchall()

    def metrics(self, batch):
        with self.connect() as db:
            raw = db.execute("SELECT * FROM batch WHERE id=?", (batch,)).fetchone()
            if raw is None:
                return {}
            result = dict(raw)
            event = db.execute("""SELECT detail FROM event WHERE batch=? AND action LIKE 'Exclusions%'
                                  ORDER BY id DESC LIMIT 1""", (batch,)).fetchone()
            result.update(json.loads(event["detail"]) if event else {})
            removed = db.execute("SELECT COUNT(*) FROM removal WHERE batch=?", (batch,)).fetchone()[0]
            result.update(removed_total=removed, remaining=result["total"] - removed)
            return result

    def history(self, batch=None):
        with self.connect() as db:
            if batch is None:
                return db.execute("SELECT * FROM event ORDER BY id DESC").fetchall()
            return db.execute("SELECT * FROM event WHERE batch=? ORDER BY id DESC", (batch,)).fetchall()

    def removals(self, batch):
        with self.connect() as db:
            return db.execute("SELECT * FROM removal WHERE batch=? ORDER BY id", (batch,)).fetchall()

    def reason(self, batch, removal_id, explanation):
        if len(explanation) > 4000:
            raise BillingError("Keep the error reason to 4,000 characters or fewer.")
        with self.connect(write=True) as db:
            updated = db.execute("UPDATE removal SET reason=? WHERE id=? AND batch=?",
                                 (explanation.strip(), removal_id, batch))
            if not updated.rowcount:
                raise BillingError("Select a removed record first.")
            self.event(db, batch, "Manual error reason updated", {"removal_number": removal_id})

    def artifacts(self, batch):
        with self.connect() as db:
            return db.execute("SELECT * FROM artifact WHERE batch=? ORDER BY kind, version DESC",
                              (batch,)).fetchall()

    def download(self, batch, kind, version, destination):
        with self.connect(write=True) as db:
            artifact = self.artifact(db, batch, kind, version)
            if not artifact:
                raise BillingError("This file does not exist in the selected batch.")
            save_as(self.path(artifact), destination)
            self.event(db, batch, "File saved", {"type": kind, "version": version})

    def report(self, batch, kind, destination):
        with self.operation() as (folder, db):
            if kind == "Removed customer report":
                rows = db.execute("SELECT * FROM removal WHERE batch=? ORDER BY id", (batch,)).fetchall()
                write_removals(folder / "report.xlsx", rows)
                detail = {"type": kind, "removed": len(rows)}
            elif kind == "Processing summary":
                events = list(reversed(self.history(batch)))
                write_workbook(folder / "report.xlsx", "Processing summary",
                               ("Batch", "Time (UTC)", "Action", "Details"),
                               ((batch, e["created"], e["action"], e["detail"]) for e in events))
                detail = {"type": kind}
            else:
                raise BillingError("Choose a supported report.")
            save_as(folder / "report.xlsx", destination)
            (folder / "report.xlsx").unlink()
            folder.rmdir()
            self.event(db, batch, "Report saved", detail)


def write_removals(path, rows):
    if not rows:
        raise BillingError("Apply at least one exclusion before exporting this report.")
    data = []
    for row in rows:
        originals = json.loads(row["original_fields"])
        xml = json.loads(row["xml_fields"])
        status = "One source row" if len(originals) == 1 else (
            "Multiple source rows" if originals else "Source details unavailable")
        for original in originals or [{"sheet": "", "line": "", "fields": {}}]:
            entry = {
                "Customer ID": row["consumer"], "Exclusion time (UTC)": row["removed_at"],
                "Processing batch": row["batch"], "XML version": row["version"],
                "Removal status": "Removed", "Manual error reason": row["reason"], "Source match": status,
                "Source sheet": original["sheet"], "Source row": original["line"],
            }
            entry.update({f"Source · {label}": value for label, value in original["fields"].items()})
            entry.update({f"XML · {label}": value for label, value in xml.items()})
            data.append(entry)
    headers = tuple(dict.fromkeys(label for entry in data for label in entry))
    write_workbook(path, "Removed customers", headers,
                   (tuple(entry.get(label) for label in headers) for entry in data))

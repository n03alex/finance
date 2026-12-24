"""Local SQLite ledger; no network or third-party dependencies."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid

MAX_RECEIPT_BYTES = 20_000_000
MAX_CENTS = 999_999_999_999
MIME_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
              ".gif": "image/gif", ".webp": "image/webp", ".heic": "image/heic",
              ".heif": "image/heif", ".avif": "image/avif", ".tiff": "image/tiff",
              ".tif": "image/tiff", ".bmp": "image/bmp", ".pdf": "application/pdf"}
EXTENSIONS = {kind: ext for ext, kind in MIME_TYPES.items()}
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def new_id() -> str:
    return str(uuid.uuid4())


def parse_cents(value: str) -> int:
    match = re.fullmatch(r"([0-9]{1,10})(?:[,.]([0-9]{1,2}))?", value.strip())
    if not match:
        raise ValueError("Bitte einen positiven Betrag eingeben, z. B. 12,50.")
    cents = int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))
    if not 0 < cents <= MAX_CENTS:
        raise ValueError("Der Betrag muss größer als null sein.")
    return cents


def money(cents: int) -> str:
    whole, fraction = divmod(abs(cents), 100)
    return f"{'−' if cents < 0 else ''}{whole:,}".replace(",", ".") + f",{fraction:02d} €"


def amount_input(cents: int) -> str:
    return f"{cents // 100},{cents % 100:02d}"


def normalize_id(value: object) -> str:
    if not isinstance(value, str) or not UUID_RE.fullmatch(value):
        raise ValueError("Ungültige eindeutige ID.")
    return value.lower()


def text_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def validate_date(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Bitte ein Datum im Format TT.MM.JJJJ eingeben.")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("Das Datum ist nicht gültig.") from None
    return value


@dataclass(frozen=True)
class Receipt:
    id: str
    name: str
    type: str
    data: bytes

    @classmethod
    def from_file(cls, path: str | Path) -> Receipt:
        file = Path(path)
        kind = MIME_TYPES.get(file.suffix.lower())
        if kind is None:
            raise ValueError(f"{file.name}: Bitte ein Bild oder PDF auswählen.")
        with file.open("rb") as stream:
            data = stream.read(MAX_RECEIPT_BYTES + 1)
        receipt = cls(new_id(), file.name, kind, data)
        return validate_receipt(receipt)


@dataclass(frozen=True)
class Booking:
    id: str
    flow: str
    cents: int
    date: str
    note: str
    receipts: tuple[Receipt, ...] = ()
    revision: str = ""


@dataclass(frozen=True)
class Summary:
    id: str
    flow: str
    cents: int
    date: str
    note: str
    receipt_count: int


def validate_receipt(receipt: Receipt) -> Receipt:
    rid = normalize_id(receipt.id)
    if (not isinstance(receipt.name, str) or not receipt.name or "\0" in receipt.name
            or text_length(receipt.name) > 1024 or receipt.type not in EXTENSIONS
            or not isinstance(receipt.data, bytes) or not 0 < len(receipt.data) <= MAX_RECEIPT_BYTES):
        raise ValueError("Ungültiger Beleg. Bilder und PDFs dürfen jeweils höchstens 20 MB groß sein.")
    return Receipt(rid, receipt.name, receipt.type, receipt.data)


def validate_booking(booking: Booking) -> Booking:
    bid = normalize_id(booking.id)
    if booking.flow not in ("income", "expense") or type(booking.cents) is not int or not 0 < booking.cents <= MAX_CENTS:
        raise ValueError("Ungültiger Buchungstyp oder Betrag.")
    day = validate_date(booking.date)
    if not isinstance(booking.note, str) or "\0" in booking.note or text_length(booking.note) > 2000:
        raise ValueError("Die Beschreibung darf höchstens 2.000 Zeichen enthalten.")
    receipts = tuple(validate_receipt(r) for r in booking.receipts)
    if len({r.id for r in receipts}) != len(receipts):
        raise ValueError("Doppelte Beleg-ID.")
    return Booking(bid, booking.flow, booking.cents, day, booking.note, receipts, new_id())


def default_database() -> Path:
    folder = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    return folder / "Finance" / "finance.sqlite3"


class Ledger:
    def __init__(self, path: str | Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path, timeout=10)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA busy_timeout = 10000")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS bookings (
            id TEXT PRIMARY KEY, flow TEXT NOT NULL CHECK(flow IN ('income','expense')),
            cents INTEGER NOT NULL CHECK(cents > 0), date TEXT NOT NULL,
            note TEXT NOT NULL, revision TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS receipts (
            booking_id TEXT NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
            id TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL, data BLOB NOT NULL,
            position INTEGER NOT NULL, PRIMARY KEY (booking_id, id)
        );
        CREATE INDEX IF NOT EXISTS booking_date ON bookings(date DESC);
        """)

    def close(self):
        self.db.close()

    def summaries(self) -> list[Summary]:
        return [Summary(*row) for row in self.db.execute("""
            SELECT id, flow, cents, date, note,
                (SELECT count(*) FROM receipts WHERE booking_id = bookings.id)
            FROM bookings ORDER BY date DESC, rowid DESC
        """)]

    def get(self, bid: str) -> Booking | None:
        # Single query transaction gives metadata and receipts a consistent snapshot.
        with self.db:
            self.db.execute("BEGIN")
            return self._get(bid)

    def _get(self, bid: str) -> Booking | None:
        row = self.db.execute("SELECT id, flow, cents, date, note, revision FROM bookings WHERE id=?", (bid,)).fetchone()
        if row is None:
            return None
        receipts = tuple(Receipt(*r) for r in self.db.execute(
            "SELECT id, name, type, data FROM receipts WHERE booking_id=? ORDER BY position", (bid,)))
        return Booking(*row[:5], receipts, row[5])

    def _insert_receipts(self, booking: Booking):
        self.db.executemany("INSERT INTO receipts (booking_id,id,name,type,data,position) VALUES (?,?,?,?,?,?)",
                           [(booking.id, r.id, r.name, r.type, r.data, pos) for pos, r in enumerate(booking.receipts)])

    def _insert(self, booking: Booking):
        self.db.execute("INSERT INTO bookings VALUES (?,?,?,?,?,?)",
                        (booking.id, booking.flow, booking.cents, booking.date, booking.note, booking.revision))
        self._insert_receipts(booking)

    def save(self, booking: Booking, expected_revision: str | None = None) -> Booking:
        valid = validate_booking(booking)
        with self.db:
            if expected_revision is None:
                self._insert(valid)
            else:
                result = self.db.execute("UPDATE bookings SET flow=?, cents=?, date=?, note=?, revision=? WHERE id=? AND revision=?",
                    (valid.flow, valid.cents, valid.date, valid.note, valid.revision, valid.id, expected_revision))
                if result.rowcount != 1:
                    raise ValueError("Die Buchung wurde inzwischen geändert. Bitte erneut öffnen.")
                self.db.execute("DELETE FROM receipts WHERE booking_id=?", (valid.id,))
                self._insert_receipts(valid)
        return valid

    def delete(self, booking: Booking):
        with self.db:
            result = self.db.execute("DELETE FROM bookings WHERE id=? AND revision=?", (booking.id, booking.revision))
            if result.rowcount != 1:
                raise ValueError("Die Buchung wurde inzwischen geändert. Bitte erneut öffnen.")

    def export_backup(self, destination: str | Path):
        with self.db:
            self.db.execute("BEGIN")
            records = []
            for (bid,) in self.db.execute("SELECT id FROM bookings ORDER BY date, id").fetchall():
                booking = self._get(bid)
                records.append({"id": booking.id, "flow": booking.flow, "cents": booking.cents,
                    "date": booking.date, "note": booking.note, "revision": booking.revision,
                    "receipts": [{"id": r.id, "name": r.name, "type": r.type,
                                  "base64": base64.b64encode(r.data).decode("ascii")} for r in booking.receipts]})
        target = Path(destination)
        # Never leave a partial backup or overwrite a database with a failed export.
        if target.resolve() == self.path.resolve():
            raise ValueError("Bitte einen anderen Dateinamen als die Datenbank verwenden.")
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as temp:
                temp_name = temp.name
                json.dump({"format": "finance-backup", "version": 1, "bookings": records}, temp, ensure_ascii=False)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp_name, target)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)

    def import_backup(self, source: str | Path) -> tuple[int, int]:
        with Path(source).open(encoding="utf-8-sig") as stream:
            try:
                document = json.load(stream)
            except (ValueError, UnicodeError) as error:
                raise ValueError("Die Backup-Datei konnte nicht gelesen werden.") from error
        entries = decode_backup(document)
        added = skipped = 0
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for booking in entries:
                if self.db.execute("SELECT 1 FROM bookings WHERE id=?", (booking.id,)).fetchone():
                    skipped += 1
                else:
                    self._insert(booking)
                    added += 1
        return added, skipped


def decode_backup(document: object) -> list[Booking]:
    if (not isinstance(document, dict) or document.get("format") != "finance-backup"
            or type(document.get("version")) is not int or document["version"] != 1
            or not isinstance(document.get("bookings"), list)):
        raise ValueError("Dies ist kein unterstütztes Finance-Backup.")
    result = []
    seen = set()
    try:
        for entry in document["bookings"]:
            if not isinstance(entry, dict) or not isinstance(entry.get("receipts"), list):
                raise ValueError("Ungültige Buchung im Backup.")
            receipts = []
            for receipt in entry["receipts"]:
                if not isinstance(receipt, dict):
                    raise ValueError("Ungültiger Beleg im Backup.")
                encoded = receipt["base64"]
                if not isinstance(encoded, str) or len(encoded) > ((MAX_RECEIPT_BYTES + 2) // 3) * 4:
                    raise ValueError("Ungültige Beleggröße im Backup.")
                data = base64.b64decode(encoded, validate=True)
                receipts.append(Receipt(receipt["id"], receipt["name"], receipt["type"], data))
            booking = validate_booking(Booking(entry["id"], entry["flow"], entry["cents"],
                                               entry["date"], entry["note"], tuple(receipts)))
            if booking.id in seen:
                raise ValueError("Doppelte Buchungs-ID im Backup.")
            seen.add(booking.id)
            result.append(booking)
    except (KeyError, TypeError, binascii.Error, UnicodeError) as error:
        raise ValueError("Das Backup enthält ungültige Daten.") from error
    return result

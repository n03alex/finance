"""Local SQLite ledger; no network or third-party dependencies."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import tempfile
import uuid

MAX_RECEIPT_BYTES = 20_000_000
MAX_BACKUP_BYTES = 256 * 1024 * 1024
MAX_BOOKING_RECEIPT_BYTES = 100_000_000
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


def receipt_matches_type(data: bytes, kind: str) -> bool:
    """Basic signature validation only; this does not detect malicious document contents."""
    if kind == "application/pdf":
        return data.startswith(b"%PDF-")
    if kind == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if kind == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if kind == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if kind == "image/tiff":
        return data.startswith((b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"))
    if kind == "image/bmp":
        return data.startswith(b"BM")
    if kind in ("image/heic", "image/heif", "image/avif"):
        if len(data) < 16 or data[4:8] != b"ftyp":
            return False
        size = int.from_bytes(data[:4], "big")
        if not 16 <= size <= len(data) or size > 4096 or (size - 16) % 4:
            return False
        brands = {data[8:12], *(data[i:i+4] for i in range(16, size, 4))}
        allowed = {b"avif", b"avis"} if kind == "image/avif" else {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs", b"mif1", b"msf1", b"heif", b"hevi"}
        return bool(brands & allowed)
    return False


def validate_receipt(receipt: Receipt) -> Receipt:
    rid = normalize_id(receipt.id)
    if (not isinstance(receipt.name, str) or not receipt.name or "\0" in receipt.name
            or text_length(receipt.name) > 1024 or not isinstance(receipt.type, str) or receipt.type not in EXTENSIONS
            or not isinstance(receipt.data, bytes) or not 0 < len(receipt.data) <= MAX_RECEIPT_BYTES):
        raise ValueError("Ungültiger Beleg. Bilder und PDFs dürfen jeweils höchstens 20 MB groß sein.")
    if not receipt_matches_type(receipt.data, receipt.type):
        raise ValueError("Der Dateiinhalt stimmt nicht mit dem Bild- oder PDF-Format überein.")
    return Receipt(rid, receipt.name, receipt.type, receipt.data)


def validate_booking(booking: Booking) -> Booking:
    bid = normalize_id(booking.id)
    if booking.flow not in ("income", "expense") or type(booking.cents) is not int or not 0 < booking.cents <= MAX_CENTS:
        raise ValueError("Ungültiger Buchungstyp oder Betrag.")
    day = validate_date(booking.date)
    if not isinstance(booking.note, str) or "\0" in booking.note or text_length(booking.note) > 2000:
        raise ValueError("Die Beschreibung darf höchstens 2.000 Zeichen enthalten.")
    receipts = tuple(validate_receipt(r) for r in booking.receipts)
    if sum(len(r.data) for r in receipts) > MAX_BOOKING_RECEIPT_BYTES:
        raise ValueError("Pro Buchung sind insgesamt höchstens 100 MB an Belegen erlaubt.")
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
        self.db.execute("PRAGMA secure_delete = ON")
        self.db.execute("PRAGMA trusted_schema = OFF")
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

    def _export_target(self, destination: str | Path) -> Path:
        target = Path(destination)
        # Guard the DB and its sidecars, including aliases and hard links.
        protected = [self.path, *(Path(str(self.path) + suffix) for suffix in ("-journal", "-wal", "-shm"))]
        if any(c in target.name for c in "<>:\\|?*\"") or any(ord(c) < 32 for c in target.name):
            raise ValueError("Ungültiger Dateiname.")
        if PureWindowsPath(target.name).is_reserved() or target.name.endswith((" ", ".")):
            raise ValueError("Dieser Dateiname ist unter Windows reserviert.")
        if target.is_symlink():
            raise ValueError("Bitte keine symbolische Verknüpfung als Speicherziel auswählen.")
        for item in protected:
            if target.resolve() == item.resolve() or (target.exists() and item.exists() and os.path.samefile(target, item)):
                raise ValueError("Die Datenbank und ihre Hilfsdateien dürfen nicht überschrieben werden.")
        return target

    def _atomic_export(self, destination: str | Path, writer):
        target = self._export_target(destination)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(mode="wb", dir=target.parent, delete=False) as temp:
                temp_name = temp.name
                writer(temp)
                temp.flush()
                os.fsync(temp.fileno())
            # Never truncate another file through an alias; replace only the chosen name.
            self._export_target(target)
            os.replace(temp_name, target)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)

    def export_receipt(self, destination: str | Path, receipt: Receipt):
        receipt = validate_receipt(receipt)
        if MIME_TYPES.get(Path(destination).suffix.lower()) != receipt.type:
            raise ValueError("Bitte die ursprüngliche Bild- oder PDF-Dateiendung beibehalten.")
        self._atomic_export(destination, lambda stream: stream.write(receipt.data))

    def export_backup(self, destination: str | Path):
        def writer(stream):
            def write(data: bytes):
                if stream.tell() + len(data) > MAX_BACKUP_BYTES:
                    raise ValueError("Das JSON-Backup überschreitet 256 MiB. Datenbank separat sichern.")
                stream.write(data)
            with self.db:
                self.db.execute("BEGIN")
                write(b'{"format":"finance-backup","version":1,"bookings":[')
                for index, (bid,) in enumerate(self.db.execute("SELECT id FROM bookings ORDER BY date, id")):
                    booking = self._get(bid)
                    record = {"id": booking.id, "flow": booking.flow, "cents": booking.cents,
                        "date": booking.date, "note": booking.note, "revision": booking.revision,
                        "receipts": [{"id": r.id, "name": r.name, "type": r.type,
                                      "base64": base64.b64encode(r.data).decode("ascii")} for r in booking.receipts]}
                    if index:
                        write(b",")
                    for chunk in json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).iterencode(record):
                        write(chunk.encode("utf-8"))
                write(b"]}")
        self._atomic_export(destination, writer)

    def import_backup(self, source: str | Path) -> tuple[int, int]:
        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("Doppelte JSON-Felder im Backup.")
                result[key] = value
            return result
        def reject_constant(value):
            raise ValueError("Ungültiger JSON-Wert im Backup.")
        with Path(source).open("rb") as stream:
            if os.fstat(stream.fileno()).st_size > MAX_BACKUP_BYTES:
                raise ValueError("Das JSON-Backup überschreitet 256 MiB.")
            data = stream.read(MAX_BACKUP_BYTES + 1)
            if len(data) > MAX_BACKUP_BYTES:
                raise ValueError("Das JSON-Backup überschreitet 256 MiB.")
            try:
                document = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object, parse_constant=reject_constant)
            except (ValueError, UnicodeError, RecursionError) as error:
                raise ValueError("Die Backup-Datei konnte nicht gelesen werden.") from error
            finally:
                del data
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
            receipt_bytes = 0
            for receipt in entry["receipts"]:
                if not isinstance(receipt, dict):
                    raise ValueError("Ungültiger Beleg im Backup.")
                encoded = receipt["base64"]
                if not isinstance(encoded, str) or len(encoded) > ((MAX_RECEIPT_BYTES + 2) // 3) * 4:
                    raise ValueError("Ungültige Beleggröße im Backup.")
                data = base64.b64decode(encoded, validate=True)
                receipt_bytes += len(data)
                if receipt_bytes > MAX_BOOKING_RECEIPT_BYTES:
                    raise ValueError("Pro Buchung sind insgesamt höchstens 100 MB an Belegen erlaubt.")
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

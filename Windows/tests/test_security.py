"""Adversarial regression tests; all inputs and files are synthetic."""
from dataclasses import replace
import base64
import json
import os
from pathlib import Path, PureWindowsPath
import random
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from finance import safe_receipt_name
from ledger import Booking, Ledger, Receipt, new_id, validate_receipt


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.path = self.folder / "finance.sqlite3"
        self.ledger = Ledger(self.path)
        self.original = self.ledger.save(Booking(new_id(), "income", 101, "2026-12-24", "original"))
        self.pdf = Receipt(new_id(), "Rechnung.pdf", "application/pdf", b"%PDF-1.7 synthetic")
        self.backup = self.folder / "backup.json"

    def tearDown(self):
        self.ledger.close()
        self.temp.cleanup()

    def record(self):
        return {"id": new_id(), "flow": "expense", "cents": 1, "date": "2026-12-24", "note": "test", "receipts": []}

    def write_backup(self, records):
        self.backup.write_text(json.dumps({"format": "finance-backup", "version": 1, "bookings": records}), encoding="utf-8")

    def assert_intact(self):
        self.assertEqual(self.ledger.get(self.original.id), self.original)
        self.assertEqual(self.ledger.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_sql_injection_uses_literal_parameters(self):
        text = "' OR 1=1; DROP TABLE bookings; --"
        saved = self.ledger.save(Booking(new_id(), "expense", 33, "2026-12-24", text))
        self.assertEqual(self.ledger.get(saved.id).note, text)
        self.assertIsNone(self.ledger.get(text))
        with self.assertRaises(ValueError):
            self.ledger.save(replace(saved, id=text), saved.revision)
        self.assert_intact()

    def test_duplicate_uuid_case_insensitive_rejects_all(self):
        victim = self.record()
        self.write_backup([victim, dict(victim, id=victim["id"].upper())])
        with self.assertRaises(ValueError): self.ledger.import_backup(self.backup)
        self.assertEqual(len(self.ledger.summaries()), 1)
        self.assert_intact()

    def test_existing_id_not_overwritten(self):
        self.write_backup([dict(self.record(), id=self.original.id.upper(), cents=999999)])
        self.assertEqual(self.ledger.import_backup(self.backup), (0, 1))
        self.assert_intact()

    def test_synthetic_path_traversal_and_devices(self):
        for name in ("../../outside.exe", r"..\..\NUL.pdf", r"C:\Windows\evil.exe", "CON.pdf", "COM¹.pdf", "LPT9.pdf", "AUX.pdf", "x:y.exe", "x\u202eexe.pdf"):
            with self.subTest(name=name):
                safe = safe_receipt_name(replace(self.pdf, name=name))
                self.assertEqual(Path(safe).name, safe)
                self.assertFalse(PureWindowsPath(safe).is_reserved())
                self.assertNotIn(":", safe)
                self.assertNotIn("\\", safe)
                self.assertEqual(Path(safe).suffix, ".pdf")
        with self.assertRaises(ValueError): self.ledger.export_receipt(self.folder / "NUL.pdf", self.pdf)

    def test_disguised_executable_or_wrong_image_rejected(self):
        for kind, data in (("application/pdf", b"MZ synthetic not an executable"), ("image/png", b"GIF89a synthetic"), ("image/jpeg", b"plain text")):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                validate_receipt(replace(self.pdf, type=kind, data=data))
        fake = self.folder / "fake.pdf"
        fake.write_bytes(b"not a PDF")
        with self.assertRaises(ValueError): Receipt.from_file(fake)
        record = self.record()
        record["receipts"] = [{"id": self.pdf.id, "name": self.pdf.name, "type": "application/pdf", "base64": base64.b64encode(b"not a PDF").decode()}]
        self.write_backup([self.record(), record])
        with self.assertRaises(ValueError): self.ledger.import_backup(self.backup)
        self.assertEqual(len(self.ledger.summaries()), 1)

    def test_attachment_signatures_supported(self):
        signatures = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/gif": b"GIF89a",
            "image/webp": b"RIFF\x04\x00\x00\x00WEBP", "image/tiff": b"II*\0", "image/bmp": b"BM", "application/pdf": b"%PDF-1.7",
            "image/heic": b"\0\0\0\x14ftypheic\0\0\0\0mif1", "image/heif": b"\0\0\0\x14ftypmif1\0\0\0\0heic", "image/avif": b"\0\0\0\x14ftypavif\0\0\0\0mif1"}
        for kind, header in signatures.items():
            with self.subTest(kind=kind): self.assertEqual(validate_receipt(replace(self.pdf, type=kind, data=header)).data, header)

    def test_dangerous_output_extension_rejected(self):
        output = self.folder / "receipt.exe"
        with self.assertRaises(ValueError): self.ledger.export_receipt(output, self.pdf)
        self.assertFalse(output.exists())

    def test_database_hardlink_cannot_be_overwritten(self):
        alias = self.folder / "alias.pdf"
        os.link(self.path, alias)
        with self.assertRaises(ValueError): self.ledger.export_receipt(alias, self.pdf)
        with self.assertRaises(ValueError): self.ledger.export_backup(alias)
        self.assert_intact()

    def test_database_and_sqlite_sidecars_protected(self):
        for target in (self.path, Path(str(self.path)+"-journal"), Path(str(self.path)+"-wal"), Path(str(self.path)+"-shm")):
            with self.subTest(target=target), self.assertRaises(ValueError): self.ledger.export_backup(target)
        self.assert_intact()

    def test_symbolic_link_cannot_be_overwritten(self):
        alias = self.folder / "alias.pdf"
        try: alias.symlink_to(self.path)
        except OSError: self.skipTest("Symlink unavailable on runner")
        with self.assertRaises(ValueError): self.ledger.export_receipt(alias, self.pdf)
        self.assert_intact()

    def test_duplicate_json_keys_and_nonstandard_numbers(self):
        for raw in ('{"format":"bad","format":"finance-backup","version":1,"bookings":[]}',
                    '{"format":"finance-backup","version":1,"bookings":[],"bad":NaN}'):
            self.backup.write_text(raw, encoding="utf-8")
            with self.assertRaises(ValueError): self.ledger.import_backup(self.backup)
        self.assert_intact()

    def test_deep_and_truncated_json_cleanly_rejected(self):
        for raw in ("[" * 2000 + "0" + "]" * 2000, '{"format":"finance-backup","version":1,"bookings":['):
            self.backup.write_text(raw, encoding="utf-8")
            with self.assertRaises(ValueError): self.ledger.import_backup(self.backup)
        self.assert_intact()

    def test_backup_size_limit_and_atomic_export_failure(self):
        self.backup.write_bytes(b"old backup sentinel")
        with patch("ledger.MAX_BACKUP_BYTES", 8):
            with self.assertRaises(ValueError): self.ledger.import_backup(self.backup)
            with self.assertRaises(ValueError): self.ledger.export_backup(self.backup)
        self.assertEqual(self.backup.read_bytes(), b"old backup sentinel")
        self.assert_intact()
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["backup.json", "finance.sqlite3"])

    def test_per_booking_attachment_limit(self):
        with patch("ledger.MAX_BOOKING_RECEIPT_BYTES", len(self.pdf.data)):
            with self.assertRaises(ValueError): self.ledger.save(replace(self.original, receipts=(self.pdf, replace(self.pdf, id=new_id()))), self.original.revision)
        self.assert_intact()

    def test_secure_delete_reduces_plaintext_residue(self):
        marker = "SYNTHETIC_DELETE_MARKER_6ccbc7d7a026"
        booking = self.ledger.save(Booking(new_id(), "expense", 123, "2026-12-24", marker))
        self.assertEqual(self.ledger.db.execute("PRAGMA secure_delete").fetchone()[0], 1)
        self.assertIn(marker.encode(), self.path.read_bytes())
        self.ledger.delete(booking)
        self.assertNotIn(marker.encode(), self.path.read_bytes())
        self.assert_intact()

    def test_invalid_fuzz_records_rollback(self):
        rnd = random.Random(20261224)
        fields = {"id": [True, [], "bad", "' OR 1=1"], "flow": [None, "refund", 1], "cents": [False, 0, -1, 1.5, 10**30, "100"],
                  "date": ["2026-02-31", "", 9], "note": [None, [], "\0", "x"*2001], "receipts": [None, 42, [42], [{"base64":"!"}]]}
        for _ in range(200):
            field = rnd.choice(list(fields))
            bad = dict(self.record(), **{field: rnd.choice(fields[field])})
            self.write_backup([self.record(), bad])
            with self.assertRaises(ValueError): self.ledger.import_backup(self.backup)
        self.assertEqual(len(self.ledger.summaries()), 1)
        self.assert_intact()

    def test_ordinary_export_and_backup_roundtrip(self):
        path = self.folder / "saved.pdf"
        self.ledger.export_receipt(path, self.pdf)
        self.assertEqual(path.read_bytes(), self.pdf.data)
        self.ledger.export_backup(self.backup)
        self.assertEqual(self.ledger.import_backup(self.backup), (0, 1))
        self.assert_intact()

if __name__ == "__main__": unittest.main()

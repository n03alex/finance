import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace

from ledger import Booking, Ledger, Receipt, money, new_id, parse_cents


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.path = self.folder / "bookings.sqlite3"
        self.ledger = Ledger(self.path)

    def tearDown(self):
        self.ledger.close()
        self.temp.cleanup()

    def booking(self, flow="income", cents=1250, receipts=()):
        return Booking(new_id(), flow, cents, "2026-12-24", "Beispiel ä €", receipts)

    def test_exact_cents_and_validation(self):
        self.assertEqual(parse_cents("12,50"), 1250)
        self.assertEqual(parse_cents("12.5"), 1250)
        self.assertEqual(parse_cents(" 0,01 "), 1)
        self.assertEqual(parse_cents("9999999999,99"), 999999999999)
        self.assertEqual(money(-1234567), "−12.345,67 €")
        for invalid in ("", "0", "-1", "1,234", "1e3", "1.000,00", "10000000000", "1,"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_cents(invalid)

    def test_persistence_update_delete(self):
        image = Receipt(new_id(), "Foto.png", "image/png", b"\x89PNG\r\n\x1a\npseudophoto")
        pdf = Receipt(new_id(), "Rechnung.pdf", "application/pdf", b"%PDF-test")
        original = self.ledger.save(self.booking(receipts=(image, pdf)))
        expense = self.ledger.save(self.booking("expense", 301))
        self.ledger.close()
        self.ledger = Ledger(self.path)
        self.assertEqual(self.ledger.get(original.id), original)
        self.assertEqual(len(self.ledger.summaries()), 2)
        changed = self.ledger.save(replace(original, note="Geändert", cents=1251, receipts=(pdf,)), original.revision)
        self.assertEqual(changed.id, original.id)
        self.assertNotEqual(changed.revision, original.revision)
        self.assertEqual(self.ledger.get(changed.id).receipts, (pdf,))
        self.assertEqual(sum(r.cents if r.flow == "income" else -r.cents for r in self.ledger.summaries()), 950)
        self.ledger.delete(changed)
        self.assertIsNone(self.ledger.get(changed.id))
        self.assertEqual(self.ledger.db.execute("SELECT count(*) FROM receipts").fetchone()[0], 0)
        self.assertEqual(self.ledger.get(expense.id), expense)

    def test_conflict_prevents_overwrite_and_deletion(self):
        original = self.ledger.save(self.booking())
        other = Ledger(self.path)
        try:
            latest = other.save(replace(original, cents=13), original.revision)
            with self.assertRaises(ValueError):
                self.ledger.save(replace(original, cents=42), original.revision)
            with self.assertRaises(ValueError):
                self.ledger.delete(original)
            self.assertEqual(self.ledger.get(original.id), latest)
        finally:
            other.close()

    def test_web_backup_merge(self):
        receipt = Receipt(new_id(), "Bild.jpeg", "image/jpeg", b"\xff\xd8\xff\x00\xff\x07")
        saved = self.ledger.save(self.booking(receipts=(receipt,)))
        backup = self.folder / "finance.json"
        self.ledger.export_backup(backup)
        exported = json.loads(backup.read_text(encoding="utf-8"))
        self.assertEqual(exported["format"], "finance-backup")
        self.assertEqual(exported["version"], 1)
        self.assertEqual(exported["bookings"][0]["receipts"][0]["base64"], "/9j/AP8H")
        other = Ledger(self.folder / "import.sqlite3")
        try:
            self.assertEqual(other.import_backup(backup), (1, 0))
            self.assertEqual(other.get(saved.id).receipts, (receipt,))
            changed = other.save(replace(other.get(saved.id), cents=200), other.get(saved.id).revision)
            self.assertEqual(other.import_backup(backup), (0, 1))
            self.assertEqual(other.get(saved.id), changed)
        finally:
            other.close()

    def test_invalid_backup_is_atomic(self):
        data = {"format": "finance-backup", "version": 1, "bookings": [{"id": new_id(), "flow": "expense", "cents": 1,
                "note": "", "date": "2026-12-24", "receipts": []}, {"id": new_id(), "flow": "expense", "cents": 2,
                "note": "", "date": "2026-12-24", "receipts": [{"id": new_id(), "name": "x.pdf", "type": "application/pdf", "base64": "not base64"}]}]}
        backup = self.folder / "bad.json"
        backup.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.ledger.import_backup(backup)
        self.assertEqual(self.ledger.summaries(), [])
        data["bookings"][1] = data["bookings"][0]
        backup.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.ledger.import_backup(backup)
        self.assertEqual(self.ledger.summaries(), [])

    def test_receipt_file_validation(self):
        path = self.folder / "file.PDF"
        path.write_bytes(b"%PDF-1.7")
        receipt = Receipt.from_file(path)
        self.assertEqual(receipt.type, "application/pdf")
        self.assertEqual(receipt.data, b"%PDF-1.7")
        path.write_bytes(b"")
        with self.assertRaises(ValueError):
            Receipt.from_file(path)
        with self.assertRaises(ValueError):
            Receipt.from_file(self.folder / "unexpected.exe")

    def test_invalid_booking_preserves_database(self):
        saved = self.ledger.save(self.booking())
        for changed in (replace(saved, cents=0), replace(saved, date="2026-02-31"), replace(saved, note="a"*2001)):
            with self.assertRaises(ValueError):
                self.ledger.save(changed, saved.revision)
        self.assertEqual(self.ledger.get(saved.id), saved)


if __name__ == "__main__":
    unittest.main()

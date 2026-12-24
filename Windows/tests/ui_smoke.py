"""Run on Windows runner: exercise the real Tk widgets with temporary data."""
import tempfile
from pathlib import Path
import tkinter as tk
from unittest.mock import patch
from finance import FinanceApp, Editor
from ledger import Ledger, Receipt, new_id

with tempfile.TemporaryDirectory() as directory:
    ledger = Ledger(Path(directory) / "test.sqlite3")
    root = tk.Tk()
    root.report_callback_exception = lambda typ, val, tb: (_ for _ in ()).throw(val)
    with patch("finance.messagebox.showerror", side_effect=AssertionError("Unexpected UI error")):
        app = FinanceApp(root, ledger)
        root.update()
        editor = Editor(app, None)
        root.update()
        editor.flow.set("income")
        editor.amount.set("520,50")
        editor.day.set("24.12.2026")
        editor.note.insert("1.0", "UI-Test")
        editor.receipts.append(Receipt(new_id(), "test.pdf", "application/pdf", b"%PDF-test"))
        editor.draw_files()
        editor.save()
        root.update()
        assert len(app.rows) == 1
        original = app.current
        assert original.cents == 52050 and len(original.receipts) == 1
        assert app.detail_id.get() == original.id
        assert app.total_labels[0].cget("text") == "520,50 €"
        editor = Editor(app, original)
        root.update()
        editor.amount.set("100,00")
        editor.save()
        root.update()
        assert app.current.id == original.id and app.current.cents == 10000
        app.search.set("no match")
        root.update()
        assert not app.tree.get_children()
        app.search.set("")
        root.update()
        assert len(app.tree.get_children()) == 1
        app.close()
print("Windows UI smoke passed")

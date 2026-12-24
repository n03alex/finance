"""Finance – portable, offline Windows desktop app."""
from __future__ import annotations

from datetime import date, datetime
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ledger import (Booking, Ledger, Receipt, EXTENSIONS, amount_input, default_database,
                    money, new_id, parse_cents, validate_receipt, MAX_BOOKING_RECEIPT_BYTES)

BG = "#eef2f4"
WHITE = "#ffffff"
INK = "#19313b"
MUTED = "#60737c"
LINE = "#d8e2e5"
GREEN = "#14775d"
RED = "#a13e43"
NAVY = "#16383e"
ACCENT = "#0c7067"
FONT = "Segoe UI" if os.name == "nt" else "TkDefaultFont"


def display_date(value):
    return date.fromisoformat(value).strftime("%d.%m.%Y")


def parse_date(value):
    value = value.strip()
    try:
        return datetime.strptime(value, "%d.%m.%Y").date().isoformat()
    except ValueError:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError("Bitte ein gültiges Datum eingeben (TT.MM.JJJJ).") from None


def configure_style(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(background=BG)
    style.configure(".", font=(FONT, 10), background=BG, foreground=INK)
    style.configure("TFrame", background=BG)
    style.configure("Panel.TFrame", background=WHITE)
    style.configure("TLabel", background=BG, foreground=INK)
    style.configure("Panel.TLabel", background=WHITE, foreground=INK)
    style.configure("Muted.TLabel", foreground=MUTED, background=WHITE)
    style.configure("Title.TLabel", font=(FONT, 23, "bold"), background=BG, foreground=INK)
    style.configure("Heading.TLabel", font=(FONT, 14, "bold"), background=WHITE, foreground=INK)
    style.configure("TButton", padding=(12, 8), relief="flat", background=WHITE, foreground=INK, bordercolor=LINE)
    style.map("TButton", background=[("active", "#e4f0ef"), ("disabled", "#e7ebed")], foreground=[("disabled", "#91a0a5")])
    style.configure("Primary.TButton", background=ACCENT, foreground=WHITE, bordercolor=ACCENT, font=(FONT, 10, "bold"))
    style.map("Primary.TButton", background=[("active", "#095b55"), ("disabled", "#a0bcb9")], foreground=[("disabled", WHITE)])
    style.configure("Danger.TButton", foreground=RED)
    style.configure("TEntry", padding=7, fieldbackground=WHITE, bordercolor=LINE)
    style.configure("TCombobox", padding=7, fieldbackground=WHITE, bordercolor=LINE)
    style.map("TCombobox", fieldbackground=[("readonly", WHITE)], selectbackground=[("readonly", WHITE)], selectforeground=[("readonly", INK)])
    style.configure("Treeview", font=(FONT, 10), rowheight=36, background=WHITE, fieldbackground=WHITE, borderwidth=0, foreground=INK)
    style.configure("Treeview.Heading", font=(FONT, 9, "bold"), background="#e8eff0", foreground=MUTED, padding=(8, 9), relief="flat")
    style.map("Treeview", background=[("selected", "#d5ebe8")], foreground=[("selected", INK)])
    style.configure("TRadiobutton", background=WHITE, foreground=INK, padding=(0, 5))
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))


def list_widget(parent, height=5):
    frame = ttk.Frame(parent, style="Panel.TFrame")
    box = tk.Listbox(frame, height=height, font=(FONT, 10), bg="#f4f7f8", fg=INK,
                    selectbackground="#c9e6e2", selectforeground=INK, relief="flat", borderwidth=0,
                    highlightthickness=1, highlightbackground=LINE, exportselection=False)
    scroll = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    box.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return frame, box


def set_enabled(widget, enabled):
    widget.state(["!disabled"] if enabled else ["disabled"])


def error(parent, exc):
    messagebox.showerror("Finance", str(exc), parent=parent)


def safe_receipt_name(receipt):
    # Use a known, non-executable extension regardless of imported filename.
    stem = Path(receipt.name.replace("\\", "/")).stem
    stem = "".join(c if c.isalnum() or c in " -_" else "_" for c in stem).strip(" .")[:90] or "Beleg"
    return "Beleg_" + stem + EXTENSIONS[receipt.type]


class FinanceApp:
    def __init__(self, root, ledger):
        self.root, self.ledger = root, ledger
        self.preview_temp = tempfile.TemporaryDirectory(prefix="Finance-Belege-", ignore_cleanup_errors=True)
        self.current = None
        self.rows = []
        self.filter = tk.StringVar(value="Alle Buchungen")
        self.search = tk.StringVar()
        self.month = tk.StringVar(value="Alle Monate")
        self.status = tk.StringVar(value="Bereit · Daten werden lokal gespeichert")
        root.title("Finance – Mein Haushaltsbuch")
        root.geometry("1160x740")
        root.minsize(910, 650)
        configure_style(root)
        self.set_icon()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.refresh()
        root.bind("<Control-n>", lambda _: self.edit(False))
        root.bind("<Control-f>", lambda _: self.search_entry.focus_set())
        root.bind("<F5>", lambda _: self.refresh())

    def set_icon(self):
        paths = [Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icon-192.png",
                 Path(__file__).resolve().parent.parent / "docs" / "icons" / "icon-192.png"]
        for path in paths:
            if path.exists():
                try:
                    self.icon = tk.PhotoImage(file=str(path))
                    self.root.iconphoto(True, self.icon)
                    break
                except tk.TclError:
                    pass

    def build(self):
        outer = ttk.Frame(self.root, padding=(23, 18, 23, 12))
        outer.pack(fill="both", expand=True)
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 18))
        ttk.Label(header, text="Finanzen", style="Title.TLabel").pack(side="left")
        ttk.Button(header, text="+  Neue Buchung", style="Primary.TButton", command=lambda: self.edit(False)).pack(side="right")
        ttk.Button(header, text="Backup importieren", command=self.import_backup).pack(side="right", padx=(0, 8))
        ttk.Button(header, text="Backup exportieren", command=self.export_backup).pack(side="right", padx=(0, 8))
        cards = ttk.Frame(outer)
        cards.pack(fill="x", pady=(0, 18))
        self.total_labels = []
        for i, (name, color, background) in enumerate((("Gesamtsaldo", WHITE, NAVY), ("Einnahmen", GREEN, WHITE), ("Ausgaben", RED, WHITE))):
            cards.columnconfigure(i, weight=1, uniform="cards")
            card = tk.Frame(cards, bg=background, padx=18, pady=14, highlightthickness=1, highlightbackground=background if i == 0 else LINE)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == 2 else 6))
            tk.Label(card, text=name, bg=background, fg="#b8d5d4" if i == 0 else MUTED, font=(FONT, 10)).pack(anchor="w")
            label = tk.Label(card, text="0,00 €", bg=background, fg=color, font=(FONT, 23, "bold"), anchor="w")
            label.pack(anchor="w", pady=(5, 0))
            self.total_labels.append(label)
        body = ttk.Frame(outer)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3, minsize=490)
        body.columnconfigure(1, weight=2, minsize=300)
        body.rowconfigure(0, weight=1)
        left = ttk.Frame(body, style="Panel.TFrame", padding=14)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        ttk.Label(left, text="Buchungen", style="Heading.TLabel").pack(anchor="w", pady=(0, 12))
        filters = ttk.Frame(left, style="Panel.TFrame")
        filters.pack(fill="x", pady=(0, 10))
        self.search_entry = ttk.Entry(filters, textvariable=self.search, width=16)
        self.search_entry.pack(side="left", fill="x", expand=True)
        ttk.Combobox(filters, textvariable=self.filter, values=("Alle Buchungen", "Einnahmen", "Ausgaben"), state="readonly", width=15).pack(side="left", padx=(8, 0))
        self.month_picker = ttk.Combobox(filters, textvariable=self.month, values=("Alle Monate",), state="readonly", width=12)
        self.month_picker.pack(side="left", padx=(8, 0))
        ttk.Label(left, text="Suche nach Beschreibung, ID oder Betrag", style="Muted.TLabel").pack(anchor="w", pady=(0, 7))
        self.search.trace_add("write", self.render_rows)
        self.filter.trace_add("write", self.render_rows)
        self.month.trace_add("write", self.render_rows)
        table_box = ttk.Frame(left, style="Panel.TFrame")
        table_box.pack(fill="both", expand=True)
        columns = ("date", "note", "amount", "receipt")
        self.tree = ttk.Treeview(table_box, columns=columns, show="headings", selectmode="browse")
        for field, title, width, minimum, anchor, stretch in (("date", "Datum", 92, 83, "w", False), ("note", "Beschreibung", 220, 100, "w", True), ("amount", "Betrag", 120, 110, "e", False), ("receipt", "Belege", 65, 53, "center", False)):
            self.tree.heading(field, text=title)
            self.tree.column(field, width=width, minwidth=minimum, anchor=anchor, stretch=stretch)
        self.tree.tag_configure("income", foreground=GREEN)
        self.tree.tag_configure("expense", foreground=RED)
        self.tree.tag_configure("alt", background="#f4f8f8")
        scroll = ttk.Scrollbar(table_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.select_row)
        self.tree.bind("<Double-1>", lambda _: self.edit(True) if self.tree.selection() else None)
        self.count = ttk.Label(left, text="", style="Muted.TLabel")
        self.count.pack(anchor="w", pady=(10, 0))
        self.build_detail(body)
        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.status, foreground=MUTED).pack(side="left")
        ttk.Button(footer, text="Datenordner öffnen", command=self.open_data_folder).pack(side="right")

    def build_detail(self, body):
        panel = ttk.Frame(body, style="Panel.TFrame", padding=16)
        panel.grid(row=0, column=1, sticky="nsew")
        # Reserve space for actions first, so they remain visible at smaller window sizes.
        actions = ttk.Frame(panel, style="Panel.TFrame")
        actions.pack(fill="x", side="bottom")
        self.delete_btn = ttk.Button(actions, text="Löschen", style="Danger.TButton", command=self.delete)
        self.delete_btn.pack(side="left")
        self.edit_btn = ttk.Button(actions, text="Bearbeiten", style="Primary.TButton", command=lambda: self.edit(True))
        self.edit_btn.pack(side="right", fill="x", expand=True, padx=(8, 0))
        controls = ttk.Frame(panel, style="Panel.TFrame")
        controls.pack(fill="x", side="bottom", pady=(6, 12))
        self.open_btn = ttk.Button(controls, text="Öffnen", command=self.open_selected_receipt)
        self.open_btn.pack(side="left", fill="x", expand=True)
        self.save_btn = ttk.Button(controls, text="Speichern unter…", command=self.save_selected_receipt)
        self.save_btn.pack(side="left", fill="x", expand=True, padx=(6, 0))
        ttk.Label(panel, text="Buchungsdetails", style="Heading.TLabel").pack(anchor="w")
        self.detail_amount = tk.Label(panel, text="—", bg=WHITE, fg=INK, font=(FONT, 25, "bold"), anchor="w")
        self.detail_amount.pack(anchor="w", pady=(12, 1))
        self.detail_date = ttk.Label(panel, text="Wähle eine Buchung aus.", style="Muted.TLabel")
        self.detail_date.pack(anchor="w", pady=(0, 16))
        ttk.Label(panel, text="Beschreibung", style="Panel.TLabel", font=(FONT, 10, "bold")).pack(anchor="w")
        self.detail_note = tk.Text(panel, font=(FONT, 10), height=3, wrap="word", bg="#f4f7f8", fg=INK, relief="flat", padx=8, pady=8, state="disabled")
        self.detail_note.pack(fill="x", pady=(5, 12))
        ttk.Label(panel, text="Buchungs-ID", style="Panel.TLabel", font=(FONT, 10, "bold")).pack(anchor="w")
        idbox = ttk.Frame(panel, style="Panel.TFrame")
        idbox.pack(fill="x", pady=(5, 14))
        self.detail_id = tk.StringVar()
        ttk.Entry(idbox, textvariable=self.detail_id, state="readonly", font=(FONT, 9)).pack(side="left", fill="x", expand=True)
        self.copy_btn = ttk.Button(idbox, text="Kopieren", command=self.copy_id)
        self.copy_btn.pack(side="right", padx=(6, 0))
        ttk.Label(panel, text="Belege", style="Panel.TLabel", font=(FONT, 10, "bold")).pack(anchor="w")
        box, self.receipt_list = list_widget(panel, height=4)
        box.pack(fill="both", expand=True, pady=(5, 8))
        self.receipt_list.bind("<<ListboxSelect>>", lambda _: self.update_receipt_buttons())
        self.receipt_list.bind("<Double-1>", lambda _: self.open_selected_receipt())
        self.show_details(None)

    def refresh(self, selected=None):
        try:
            self.rows = self.ledger.summaries()
            income = sum(r.cents for r in self.rows if r.flow == "income")
            expense = sum(r.cents for r in self.rows if r.flow == "expense")
            for label, amount in zip(self.total_labels, (income - expense, income, expense)):
                label.configure(text=money(amount))
            months = ["Alle Monate"] + [f"{m[5:7]}.{m[:4]}" for m in sorted({r.date[:7] for r in self.rows}, reverse=True)]
            self.month_picker.configure(values=months)
            if self.month.get() not in months:
                self.month.set("Alle Monate")
            self.render_rows(select_id=selected or (self.current.id if self.current else None))
        except (sqlite3.Error, ValueError, OSError) as exc:
            error(self.root, exc)

    def render_rows(self, *_args, select_id=None):
        if not hasattr(self, "tree"):
            return
        if select_id is None and self.current:
            select_id = self.current.id
        self.tree.delete(*self.tree.get_children())
        query = self.search.get().strip().casefold()
        filter_flow = {"Einnahmen": "income", "Ausgaben": "expense"}.get(self.filter.get())
        month = self.month.get()
        count = 0
        for row in self.rows:
            if filter_flow and row.flow != filter_flow:
                continue
            if month != "Alle Monate" and f"{row.date[5:7]}.{row.date[:4]}" != month:
                continue
            if query and query not in f"{row.note} {row.id} {money(row.cents)} {amount_input(row.cents)} {display_date(row.date)}".casefold():
                continue
            note = " ".join(row.note.split()) or ("Einnahme" if row.flow == "income" else "Ausgabe")
            signed = ("+ " if row.flow == "income" else "− ") + money(row.cents)
            tags = (row.flow, "alt") if count % 2 else (row.flow,)
            self.tree.insert("", "end", iid=row.id, values=(display_date(row.date), note, signed, row.receipt_count), tags=tags)
            count += 1
        self.count.configure(text=f"{count} von {len(self.rows)} Buchungen")
        if select_id and self.tree.exists(select_id):
            self.tree.selection_set(select_id)
            self.tree.focus(select_id)
            self.tree.see(select_id)
            self.select_row()
        else:
            self.show_details(None)

    def select_row(self, _event=None):
        selection = self.tree.selection()
        try:
            self.show_details(self.ledger.get(selection[0]) if selection else None)
        except (sqlite3.Error, ValueError, OSError) as exc:
            error(self.root, exc)

    def show_details(self, booking):
        self.current = booking
        if booking:
            income = booking.flow == "income"
            self.detail_amount.configure(text=("+ " if income else "− ") + money(booking.cents), fg=GREEN if income else RED)
            self.detail_date.configure(text=f"{'Einnahme' if income else 'Ausgabe'} · {display_date(booking.date)}")
            self.detail_id.set(booking.id)
        else:
            self.detail_amount.configure(text="—", fg=INK)
            self.detail_date.configure(text="Wähle eine Buchung aus.")
            self.detail_id.set("")
        self.detail_note.configure(state="normal")
        self.detail_note.delete("1.0", "end")
        if booking:
            self.detail_note.insert("1.0", booking.note or "Keine Beschreibung")
        self.detail_note.configure(state="disabled")
        self.receipt_list.delete(0, "end")
        if booking:
            for item in booking.receipts:
                self.receipt_list.insert("end", f"{item.name}  ·  {len(item.data)/1024:.0f} KB")
        for button in (self.edit_btn, self.delete_btn, self.copy_btn):
            set_enabled(button, booking is not None)
        self.update_receipt_buttons()

    def update_receipt_buttons(self):
        enabled = bool(self.current and self.receipt_list.curselection())
        for button in (self.open_btn, self.save_btn):
            set_enabled(button, enabled)

    def selected_receipt(self):
        selection = self.receipt_list.curselection()
        return self.current.receipts[selection[0]] if self.current and selection else None

    def copy_id(self):
        if self.current:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.current.id)
            self.status.set("Buchungs-ID kopiert")

    def edit(self, existing):
        if existing and not self.current:
            return
        Editor(self, self.current if existing else None)

    def delete(self):
        booking = self.current
        if not booking or not messagebox.askyesno("Buchung löschen", "Diese Buchung und alle zugehörigen Belege unwiderruflich löschen?", parent=self.root):
            return
        try:
            self.ledger.delete(booking)
            self.current = None
            self.refresh()
            self.status.set("Buchung gelöscht")
        except (ValueError, sqlite3.Error) as exc:
            error(self.root, exc)
            self.refresh()

    def open_receipt(self, receipt, parent):
        try:
            receipt = validate_receipt(receipt)
            folder = Path(self.preview_temp.name) / new_id()
            folder.mkdir()
            path = folder / safe_receipt_name(receipt)
            path.write_bytes(receipt.data)
            self.open_path(path)
        except (OSError, ValueError) as exc:
            error(parent, exc)

    def open_selected_receipt(self):
        item = self.selected_receipt()
        if item:
            self.open_receipt(item, self.root)

    def save_selected_receipt(self):
        item = self.selected_receipt()
        if not item:
            return
        path = filedialog.asksaveasfilename(parent=self.root, initialfile=safe_receipt_name(item), defaultextension=EXTENSIONS[item.type])
        if path:
            try:
                self.ledger.export_receipt(path, item)
                self.status.set("Beleg gespeichert")
            except (OSError, ValueError) as exc:
                error(self.root, exc)

    def export_backup(self):
        if not messagebox.askokcancel("Backup exportieren", "Das Backup enthält alle Buchungen und Belege unverschlüsselt. Wähle einen privaten Speicherort.", parent=self.root):
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Finance-Backup exportieren", defaultextension=".json", filetypes=[("Finance-Backup", "*.json")], initialfile=f"finance-backup-{date.today().isoformat()}.json")
        if path:
            try:
                self.ledger.export_backup(path)
                self.status.set("Backup gespeichert")
                messagebox.showinfo("Backup", "Alle Buchungen und Belege wurden exportiert.", parent=self.root)
            except (OSError, ValueError, sqlite3.Error) as exc:
                error(self.root, exc)

    def import_backup(self):
        path = filedialog.askopenfilename(parent=self.root, title="Finance-Backup importieren", filetypes=[("Finance-Backup", "*.json"), ("Alle Dateien", "*.*")])
        if not path:
            return
        if not messagebox.askokcancel("Backup importieren", "Buchungen und Belege aus diesem Backup übernehmen? Vorhandene Buchungs-IDs werden nicht überschrieben.", parent=self.root):
            return
        try:
            added, skipped = self.ledger.import_backup(path)
            self.refresh()
            self.status.set(f"Import: {added} neu · {skipped} bereits vorhanden")
            messagebox.showinfo("Backup", f"{added} Buchungen übernommen.\n{skipped} vorhandene Buchungen übersprungen.", parent=self.root)
        except (OSError, ValueError, sqlite3.Error) as exc:
            error(self.root, exc)

    @staticmethod
    def open_path(path):
        if os.name == "nt":
            os.startfile(str(path))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])

    def open_data_folder(self):
        try:
            self.open_path(self.ledger.path.parent)
        except OSError as exc:
            error(self.root, exc)

    def close(self):
        self.ledger.close()
        self.preview_temp.cleanup()
        self.root.destroy()


class Editor:
    def __init__(self, app, original):
        self.app, self.original = app, original
        self.receipts = list(original.receipts) if original else []
        self.window = tk.Toplevel(app.root)
        self.window.title("Buchung bearbeiten" if original else "Neue Buchung")
        self.window.transient(app.root)
        self.window.configure(bg=WHITE)
        self.window.geometry("560x650")
        self.window.minsize(490, 550)
        self.flow = tk.StringVar(value=original.flow if original else "expense")
        self.amount = tk.StringVar(value=amount_input(original.cents) if original else "")
        self.day = tk.StringVar(value=display_date(original.date) if original else display_date(date.today().isoformat()))
        container = ttk.Frame(self.window, style="Panel.TFrame", padding=20)
        container.pack(fill="both", expand=True)
        buttons = ttk.Frame(container, style="Panel.TFrame")
        buttons.pack(fill="x", side="bottom", pady=(16, 0))
        ttk.Button(buttons, text="Abbrechen", command=self.window.destroy).pack(side="left")
        ttk.Button(buttons, text="Speichern", style="Primary.TButton", command=self.save).pack(side="right")
        attachments = ttk.Frame(container, style="Panel.TFrame")
        attachments.pack(fill="x", side="bottom", pady=(8, 0))
        ttk.Button(attachments, text="+ Datei hinzufügen", command=self.add_files).pack(side="left")
        ttk.Button(attachments, text="Öffnen", command=self.open_file).pack(side="left", padx=5)
        ttk.Button(attachments, text="Entfernen", command=self.remove_file).pack(side="left")
        ttk.Label(container, text="Buchung bearbeiten" if original else "Neue Buchung", style="Heading.TLabel").pack(anchor="w", pady=(0, 12))
        radio = ttk.Frame(container, style="Panel.TFrame")
        radio.pack(fill="x", pady=(0, 10))
        ttk.Radiobutton(radio, text="Ausgabe", variable=self.flow, value="expense").pack(side="left", padx=(0, 24))
        ttk.Radiobutton(radio, text="Einnahme", variable=self.flow, value="income").pack(side="left")
        fields = ttk.Frame(container, style="Panel.TFrame")
        fields.pack(fill="x", pady=(0, 14))
        fields.columnconfigure((0, 1), weight=1)
        ttk.Label(fields, text="Betrag in €", style="Panel.TLabel", font=(FONT, 10, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(fields, text="Datum (TT.MM.JJJJ)", style="Panel.TLabel", font=(FONT, 10, "bold")).grid(row=0, column=1, sticky="w", padx=(12, 0))
        amount_entry = ttk.Entry(fields, textvariable=self.amount)
        amount_entry.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        ttk.Entry(fields, textvariable=self.day).grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=(5, 0))
        ttk.Label(container, text="Beschreibung", style="Panel.TLabel", font=(FONT, 10, "bold")).pack(anchor="w")
        self.note = tk.Text(container, height=4, wrap="word", font=(FONT, 10), bg="#f4f7f8", fg=INK, relief="flat", padx=8, pady=6, highlightthickness=1, highlightbackground=LINE)
        self.note.pack(fill="x", pady=(5, 14))
        if original:
            self.note.insert("1.0", original.note)
        ttk.Label(container, text="Belege und Bilder", style="Panel.TLabel", font=(FONT, 10, "bold")).pack(anchor="w")
        ttk.Label(container, text="Bilder und PDFs · je 20 MB, insgesamt 100 MB", style="Muted.TLabel").pack(anchor="w", pady=(3, 5))
        box, self.files = list_widget(container, height=5)
        box.pack(fill="both", expand=True)
        self.files.bind("<Double-1>", lambda _: self.open_file())
        self.draw_files()
        self.window.bind("<Escape>", lambda _: self.window.destroy())
        self.window.bind("<Control-Return>", lambda _: self.save())
        self.window.wait_visibility()
        self.window.grab_set()
        amount_entry.focus_set()

    def draw_files(self):
        self.files.delete(0, "end")
        for receipt in self.receipts:
            self.files.insert("end", f"{receipt.name}  ·  {len(receipt.data)/1024:.0f} KB")

    def add_files(self):
        paths = filedialog.askopenfilenames(parent=self.window, title="Belege hinzufügen", filetypes=[("Bilder und PDFs", " ".join(f"*{ext}" for ext in sorted(set(EXTENSIONS.values()) | {'.jpg', '.tiff'}))), ("Alle Dateien", "*.*")])
        problems = []
        for path in paths:
            try:
                receipt = Receipt.from_file(path)
                if sum(len(r.data) for r in self.receipts) + len(receipt.data) > MAX_BOOKING_RECEIPT_BYTES:
                    raise ValueError("Pro Buchung sind insgesamt höchstens 100 MB an Belegen erlaubt.")
                self.receipts.append(receipt)
            except (OSError, ValueError) as exc:
                problems.append(str(exc))
        self.draw_files()
        if problems:
            error(self.window, "\n".join(problems))

    def open_file(self):
        selected = self.files.curselection()
        if selected:
            self.app.open_receipt(self.receipts[selected[0]], self.window)

    def remove_file(self):
        selected = self.files.curselection()
        if selected:
            del self.receipts[selected[0]]
            self.draw_files()

    def save(self):
        try:
            booking = Booking(self.original.id if self.original else new_id(), self.flow.get(),
                parse_cents(self.amount.get()), parse_date(self.day.get()), self.note.get("1.0", "end-1c"), tuple(self.receipts))
            result = self.app.ledger.save(booking, self.original.revision if self.original else None)
        except (ValueError, sqlite3.Error, OSError) as exc:
            error(self.window, exc)
            return
        self.window.destroy()
        self.app.search.set("")
        self.app.filter.set("Alle Buchungen")
        self.app.month.set("Alle Monate")
        self.app.refresh(result.id)
        self.app.status.set("Buchung gespeichert")


def self_test(output):
    """Exercise the packaged program without touching the actual user's database."""
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            ledger = Ledger(path / "temp.sqlite3")
            booking = ledger.save(Booking(new_id(), "income", 1250, "2026-01-02", "Test", (Receipt(new_id(), "test.pdf", "application/pdf", b"%PDF-test"),)))
            assert ledger.get(booking.id).receipts[0].data == b"%PDF-test"
            ledger.export_backup(path / "backup.json")
            ledger.close()
            ledger = Ledger(path / "other.sqlite3")
            assert ledger.import_backup(path / "backup.json") == (1, 0)
            assert ledger.get(booking.id).cents == 1250
            ledger.close()
        Path(output).write_text(f"ok; Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}; SQLite {sqlite3.sqlite_version}", encoding="utf-8")
        return 0
    except Exception as exc:
        Path(output).write_text(f"error: {exc!r}", encoding="utf-8")
        return 1


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        return self_test(sys.argv[2])
    root = tk.Tk()
    try:
        ledger = Ledger(default_database())
    except (OSError, sqlite3.Error) as exc:
        root.withdraw()
        error(root, exc)
        root.destroy()
        return 1
    FinanceApp(root, ledger)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

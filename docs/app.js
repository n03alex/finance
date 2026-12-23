import { openLedger, getBookings, saveBooking, deleteBooking, parseCents, money, amountInput,
  formatDate, localDate, makeReceipt, receiptBlob, exportBackup, importBackup } from './ledger.js';

const $ = id => document.getElementById(id);
const editor = $('editor');
const detail = $('detail');
const settings = $('settings');
const preview = $('preview');
let db;
let entries = [];
let selected = null;
let editing = null;
let draftReceipts = [];
let previewURL = null;
let busy = false;
let toastTimer;
const changes = typeof BroadcastChannel === 'function' ? new BroadcastChannel('n03alex-finance-updates') : null;

function node(tag, className = '', value = '') {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = value;
  return element;
}

function status(element, message, error = false) {
  element.textContent = message;
  element.hidden = !message;
  element.classList.toggle('error', error);
}

function toast(message) {
  status($('toast'), message);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 3500);
}

function flowName(entry) { return entry.flow === 'income' ? 'Einnahme' : 'Ausgabe'; }
function signed(entry) { return (entry.flow === 'income' ? '+' : '−') + money(entry.cents); }
function flowClass(entry) { return entry.flow === 'income' ? 'income-text' : 'expense-text'; }

async function refresh() {
  entries = await getBookings(db);
  entries.sort((a, b) => b.date.localeCompare(a.date) || b.id.localeCompare(a.id));
  let income = 0n, expense = 0n;
  for (const entry of entries) {
    if (entry.flow === 'income') income += BigInt(entry.cents);
    else expense += BigInt(entry.cents);
  }
  $('income').textContent = money(income);
  $('expense').textContent = money(expense);
  $('balance').textContent = money(income - expense);
  renderList();
}

function renderList() {
  const list = $('bookings');
  const query = $('search').value.trim().toLocaleLowerCase('de');
  const type = $('type-filter').value;
  const filtered = entries.filter(entry => (type === 'all' || entry.flow === type) &&
    (!query || [entry.note, entry.id, ...entry.receipts.map(receipt => receipt.name)].some(value => value.toLocaleLowerCase('de').includes(query))));
  $('count').textContent = filtered.length === 1 ? '1 Buchung' : `${filtered.length} Buchungen`;
  list.replaceChildren();
  if (!filtered.length) {
    const empty = node('div', 'empty');
    const icon = node('span', 'empty-icon', '＋');
    icon.setAttribute('aria-hidden', 'true');
    empty.append(icon, node('strong', '', entries.length ? 'Keine passenden Buchungen' : 'Noch keine Buchungen'),
      node('p', '', entries.length ? 'Ändere deine Suche oder den Filter.' : 'Erfasse deine erste Einnahme oder Ausgabe und behalte den Überblick.'));
    list.append(empty);
    return;
  }
  let date = '';
  for (const entry of filtered) {
    if (entry.date !== date) {
      date = entry.date;
      list.append(node('h3', 'group-date', formatDate(date)));
    }
    const row = node('button', 'booking-row');
    row.type = 'button';
    const icon = node('span', 'flow-icon' + (entry.flow === 'expense' ? ' expense' : ''), entry.flow === 'income' ? '↙' : '↗');
    icon.setAttribute('aria-hidden', 'true');
    const description = node('div', 'booking-description');
    const receipts = entry.receipts.length;
    description.append(node('span', 'booking-title', entry.note || flowName(entry)),
      node('span', 'booking-meta', flowName(entry) + (receipts ? ` · ${receipts} ${receipts === 1 ? 'Beleg' : 'Belege'}` : '')));
    const chevron = node('span', 'chevron', '›');
    chevron.setAttribute('aria-hidden', 'true');
    row.append(icon, description, node('span', 'booking-amount ' + flowClass(entry), signed(entry)), chevron);
    row.addEventListener('click', () => showDetail(entry));
    list.append(row);
  }
}

function renderAttachments(container, receipts, removable) {
  container.replaceChildren();
  if (!receipts.length && !removable) container.append(node('p', 'subtitle', 'Keine Belege vorhanden.'));
  for (const receipt of receipts) {
    const row = node('div', 'attachment');
    const label = node(removable ? 'span' : 'button', 'attachment-name', receipt.name);
    if (!removable) {
      label.type = 'button';
      label.addEventListener('click', () => showReceipt(receipt));
    }
    const glyph = node('span', '', receipt.type === 'application/pdf' ? 'PDF' : '▧');
    glyph.setAttribute('aria-hidden', 'true');
    row.append(glyph, label);
    if (removable) {
      const remove = node('button', 'icon-button', '−');
      remove.type = 'button';
      remove.setAttribute('aria-label', receipt.name + ' entfernen');
      remove.addEventListener('click', () => {
        if (busy) return;
        draftReceipts = draftReceipts.filter(item => item.id !== receipt.id);
        renderAttachments(container, draftReceipts, true);
      });
      row.append(remove);
    }
    container.append(row);
  }
}

function showEditor(entry = null) {
  editing = entry;
  draftReceipts = entry ? [...entry.receipts] : [];
  $('booking-form').reset();
  $('editor-heading').textContent = entry ? 'Buchung bearbeiten' : 'Neue Buchung';
  $('amount').value = entry ? amountInput(entry.cents) : '';
  $('date').value = entry?.date ?? localDate();
  $('note').value = entry?.note ?? '';
  $('booking-form').elements.flow.value = entry?.flow ?? 'expense';
  $('delete-button').hidden = !entry;
  status($('editor-error'), '');
  renderAttachments($('draft-receipts'), draftReceipts, true);
  editor.showModal();
}

function showDetail(entry) {
  selected = entry;
  $('detail-type').textContent = flowName(entry);
  $('detail-amount').textContent = signed(entry);
  $('detail-amount').className = 'detail-amount ' + flowClass(entry);
  $('detail-date').textContent = formatDate(entry.date);
  $('detail-note').textContent = entry.note || 'Keine Beschreibung';
  $('detail-id').textContent = entry.id;
  $('copy-id').textContent = 'ID kopieren';
  renderAttachments($('detail-receipts'), entry.receipts, false);
  detail.showModal();
}

function showReceipt(receipt) {
  if (previewURL) URL.revokeObjectURL(previewURL);
  previewURL = URL.createObjectURL(receiptBlob(receipt));
  $('preview-title').textContent = receipt.name;
  const content = $('preview-content');
  content.replaceChildren();
  if (receipt.type.startsWith('image/')) {
    const image = node('img');
    image.alt = receipt.name;
    image.src = previewURL;
    image.addEventListener('error', () => content.replaceChildren(node('p', 'hint', 'Dieses Bildformat kann hier nicht angezeigt werden. Sichere die Originaldatei über den Button.')));
    content.append(image);
  } else {
    const link = node('a', 'secondary', 'PDF öffnen');
    link.href = previewURL;
    link.target = '_blank';
    link.rel = 'noopener';
    content.append(link);
  }
  $('download-receipt').href = previewURL;
  $('download-receipt').download = receipt.name;
  preview.showModal();
}

preview.addEventListener('close', () => {
  if (previewURL) URL.revokeObjectURL(previewURL);
  previewURL = null;
  $('preview-content').replaceChildren();
  $('download-receipt').removeAttribute('href');
});

function setBusy(value) {
  busy = value;
  for (const element of editor.querySelectorAll('button, input, textarea')) element.disabled = value;
  $('export-button').disabled = value || !db;
  $('backup-input').disabled = value || !db;
  $('new-button').disabled = value || !db;
}

async function updated() {
  await refresh();
  changes?.postMessage('changed');
}

$('new-button').addEventListener('click', () => showEditor());
$('search').addEventListener('input', renderList);
$('type-filter').addEventListener('change', renderList);
$('settings-button').addEventListener('click', () => settings.showModal());
document.querySelectorAll('.close-dialog').forEach(button => button.addEventListener('click', () => {
  if (!busy) button.closest('dialog').close();
}));
editor.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
settings.addEventListener('cancel', event => { if (busy) event.preventDefault(); });

$('receipt-input').addEventListener('change', async event => {
  const files = Array.from(event.target.files);
  event.target.value = '';
  if (busy || !files.length) return;
  setBusy(true);
  const errors = [];
  try {
    for (const file of files) {
      try { draftReceipts.push(await makeReceipt(file)); }
      catch (error) { errors.push(error.message); }
    }
    renderAttachments($('draft-receipts'), draftReceipts, true);
    status($('editor-error'), errors.join(' '), true);
  } finally { setBusy(false); }
});

async function saveEntry(event) {
  event.preventDefault();
  if (busy) return;
  const cents = parseCents($('amount').value);
  if (!cents) {
    status($('editor-error'), 'Bitte einen positiven Betrag mit maximal zwei Nachkommastellen ohne Tausendertrennzeichen eingeben.', true);
    $('amount').focus();
    return;
  }
  const date = $('date').value;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) {
    status($('editor-error'), 'Bitte ein gültiges Datum eingeben.', true);
    return;
  }
  setBusy(true);
  try {
    const entry = {
      id: editing?.id ?? crypto.randomUUID(),
      revision: crypto.randomUUID(),
      flow: $('booking-form').querySelector('input[name="flow"]:checked').value,
      cents, date, note: $('note').value.trim(), receipts: draftReceipts
    };
    await saveBooking(db, entry, editing?.revision ?? null);
    editor.close();
    toast('Buchung gespeichert.');
    await updated();
  } catch (error) {
    if (editor.open) status($('editor-error'), error.message || 'Speichern fehlgeschlagen.', true);
    else status($('storage-error'), 'Buchung gespeichert. Bitte lade die Übersicht erneut.', true);
  } finally { setBusy(false); }
}
$('save-button').addEventListener('click', saveEntry);
$('booking-form').addEventListener('submit', saveEntry);

$('edit-button').addEventListener('click', () => {
  const entry = selected;
  detail.close();
  showEditor(entry);
});

$('delete-button').addEventListener('click', async () => {
  if (busy || !editing || !confirm('Diese Buchung und alle zugehörigen Belege endgültig löschen?')) return;
  setBusy(true);
  try {
    await deleteBooking(db, editing);
    editor.close();
    toast('Buchung gelöscht.');
    await updated();
  } catch (error) {
    if (editor.open) status($('editor-error'), error.message || 'Löschen fehlgeschlagen.', true);
    else status($('storage-error'), 'Buchung gelöscht. Bitte lade die Übersicht erneut.', true);
  } finally { setBusy(false); }
});

$('copy-id').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(selected.id);
    $('copy-id').textContent = 'ID kopiert ✓';
  } catch {
    const range = document.createRange();
    range.selectNodeContents($('detail-id'));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    $('copy-id').textContent = 'ID markiert';
  }
});

$('export-button').addEventListener('click', async () => {
  if (busy || !db) return;
  setBusy(true);
  status($('backup-status'), 'Backup wird erstellt …');
  try {
    const blob = await exportBackup(db);
    const url = URL.createObjectURL(blob);
    const link = node('a');
    link.href = url;
    link.download = `Finance-Backup-${localDate()}.json`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    status($('backup-status'), 'Backup zum Sichern geöffnet.');
  } catch (error) { status($('backup-status'), error.message || 'Backup fehlgeschlagen.', true); }
  finally { setBusy(false); }
});

$('backup-input').addEventListener('change', async event => {
  const file = event.target.files[0];
  event.target.value = '';
  if (!file || busy || !db) return;
  setBusy(true);
  status($('backup-status'), 'Backup wird geprüft und importiert …');
  try {
    const { added, skipped } = await importBackup(db, file);
    status($('backup-status'), `${added} Buchungen importiert. ${skipped} bereits vorhandene IDs übersprungen.`);
    await updated();
  } catch (error) { status($('backup-status'), error.message || 'Import fehlgeschlagen.', true); }
  finally { setBusy(false); }
});

function refreshSilently() {
  if (db) refresh().catch(error => status($('storage-error'), error.message, true));
}
changes?.addEventListener('message', refreshSilently);
window.addEventListener('focus', refreshSilently);

function connectionStatus() {
  $('connection-status').textContent = navigator.onLine ? 'Lokal gespeichert' : 'Offline';
}
window.addEventListener('online', connectionStatus);
window.addEventListener('offline', connectionStatus);
connectionStatus();

async function start() {
  try {
    db = await openLedger();
    db.onversionchange = () => { db.close(); db = null; setBusy(false); status($('storage-error'), 'Bitte lade die App erneut.', true); };
    await refresh();
    setBusy(false);
    navigator.storage?.persist?.().catch(() => {});
  } catch (error) {
    db = null;
    setBusy(false);
    status($('storage-error'), 'Lokaler Speicher nicht verfügbar. ' + (error.message ?? ''), true);
  }
  if ('serviceWorker' in navigator) {
    try {
      await navigator.serviceWorker.register('./sw.js');
      await navigator.serviceWorker.ready;
      $('offline-status').textContent = 'Offline verfügbar. Du kannst auch ohne Internet Buchungen erfassen.';
    } catch { $('offline-status').textContent = 'Offline-Cache konnte nicht eingerichtet werden.'; }
  } else {
    $('offline-status').textContent = 'Offline-Cache wird von diesem Browser nicht unterstützt.';
  }
}
start();

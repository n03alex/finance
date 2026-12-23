const DATABASE = 'n03alex-finance-ledger';
const STORE = 'bookings';
export const MAX_RECEIPT_BYTES = 20_000_000;
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const mimeTypes = {
  jpeg: 'image/jpeg', jpg: 'image/jpeg', png: 'image/png', gif: 'image/gif',
  webp: 'image/webp', heic: 'image/heic', heif: 'image/heif',
  avif: 'image/avif', tiff: 'image/tiff', tif: 'image/tiff',
  bmp: 'image/bmp', pdf: 'application/pdf'
};

export function parseCents(input) {
  const match = input.trim().match(/^(\d{1,10})(?:[,.](\d{1,2}))?$/);
  if (!match) return null;
  const cents = Number(match[1]) * 100 + Number((match[2] || '').padEnd(2, '0'));
  return cents > 0 ? cents : null;
}

export function amountInput(cents) {
  return `${Math.floor(cents / 100)},${String(cents % 100).padStart(2, '0')}`;
}

export function money(value) {
  const cents = BigInt(value);
  const absolute = cents < 0n ? -cents : cents;
  const whole = (absolute / 100n).toLocaleString('de-AT');
  return `${cents < 0n ? '−' : ''}${whole},${String(absolute % 100n).padStart(2, '0')} €`;
}

export function localDate() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function validDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + 'T12:00:00Z');
  return !Number.isNaN(date.valueOf()) && date.toISOString().slice(0, 10) === value;
}

export function formatDate(value) {
  return new Intl.DateTimeFormat('de-AT', { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date(value + 'T12:00:00Z'));
}

function receiptType(name, type) {
  const known = Object.values(mimeTypes);
  if (known.includes(type)) return type;
  if (type && type !== 'application/octet-stream') return undefined;
  return mimeTypes[name.split('.').at(-1).toLowerCase()];
}

export async function makeReceipt(file) {
  const type = receiptType(file.name, file.type);
  if (!type) throw new Error(`${file.name}: Bitte ein Bild oder PDF auswählen.`);
  if (file.size === 0 || file.size > MAX_RECEIPT_BYTES) throw new Error(`${file.name}: Belege müssen zwischen 1 Byte und 20 MB groß sein.`);
  return { id: crypto.randomUUID(), name: file.name, type, data: await file.arrayBuffer() };
}

export function receiptBlob(receipt) {
  return new Blob([receipt.data], { type: receipt.type });
}

function requestResult(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function completed(transaction) {
  return new Promise((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    transaction.onabort = () => reject(transaction.error || new Error('Datenbankänderung abgebrochen.'));
  });
}

export async function openLedger() {
  const request = indexedDB.open(DATABASE, 1);
  request.onupgradeneeded = () => request.result.createObjectStore(STORE, { keyPath: 'id' });
  return requestResult(request);
}

export async function getBookings(db) {
  return requestResult(db.transaction(STORE).objectStore(STORE).getAll());
}

export async function saveBooking(db, booking, expectedRevision = null) {
  const transaction = db.transaction(STORE, 'readwrite');
  const done = completed(transaction);
  const store = transaction.objectStore(STORE);
  let conflict = false;
  if (expectedRevision === null) {
    store.add(booking);
  } else {
    const request = store.get(booking.id);
    request.onsuccess = () => {
      if (request.result?.revision !== expectedRevision) {
        conflict = true;
        transaction.abort();
      } else {
        store.put(booking);
      }
    };
  }
  try {
    await done;
  } catch (error) {
    if (conflict) throw new Error('Die Buchung wurde in einer anderen Ansicht geändert. Öffne sie erneut.');
    throw error;
  }
}

export async function deleteBooking(db, booking) {
  const transaction = db.transaction(STORE, 'readwrite');
  const done = completed(transaction);
  const store = transaction.objectStore(STORE);
  const request = store.get(booking.id);
  let conflict = false;
  request.onsuccess = () => {
    if (request.result?.revision !== booking.revision) {
      conflict = true;
      transaction.abort();
    } else {
      store.delete(booking.id);
    }
  };
  try { await done; }
  catch (error) {
    if (conflict) throw new Error('Die Buchung wurde inzwischen geändert. Öffne sie erneut.');
    throw error;
  }
}

function blobBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1]);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

export async function exportBackup(db) {
  const entries = await getBookings(db);
  const bookings = [];
  for (const entry of entries) {
    const receipts = [];
    for (const receipt of entry.receipts) {
      const { data, ...metadata } = receipt;
      receipts.push({ ...metadata, base64: await blobBase64(receiptBlob(receipt)) });
    }
    bookings.push({ ...entry, receipts });
  }
  return new Blob([JSON.stringify({ format: 'finance-backup', version: 1, bookings })], { type: 'application/json' });
}

function decodeBackup(document) {
  if (document?.format !== 'finance-backup' || document.version !== 1 || !Array.isArray(document.bookings)) {
    throw new Error('Dies ist kein unterstütztes Finance-Backup.');
  }
  const ids = new Set();
  return document.bookings.map(entry => {
    if (!entry || typeof entry.id !== 'string' || !uuidPattern.test(entry.id) || ids.has(entry.id.toLowerCase()) ||
        !['income', 'expense'].includes(entry.flow) || !Number.isSafeInteger(entry.cents) ||
        entry.cents <= 0 || entry.cents > 999999999999 || !validDate(entry.date) ||
        typeof entry.note !== 'string' || entry.note.length > 2000 ||
        !Array.isArray(entry.receipts)) throw new Error('Das Backup enthält ungültige oder doppelte Buchungen.');
    ids.add(entry.id.toLowerCase());
    const receiptIds = new Set();
    const receipts = entry.receipts.map(receipt => {
      if (!receipt || typeof receipt.id !== 'string' || !uuidPattern.test(receipt.id) || receiptIds.has(receipt.id.toLowerCase()) ||
          typeof receipt.name !== 'string' || !receipt.name || receipt.name.length > 1024 ||
          !Object.values(mimeTypes).includes(receipt.type) || typeof receipt.base64 !== 'string' ||
          receipt.base64.length > Math.ceil(MAX_RECEIPT_BYTES / 3) * 4) throw new Error('Das Backup enthält einen ungültigen Beleg.');
      receiptIds.add(receipt.id.toLowerCase());
      let bytes;
      try { bytes = Uint8Array.from(atob(receipt.base64), char => char.charCodeAt(0)); }
      catch { throw new Error('Das Backup enthält beschädigte Belegdaten.'); }
      if (!bytes.length || bytes.length > MAX_RECEIPT_BYTES) throw new Error('Ungültige Beleggröße im Backup.');
      return { id: receipt.id.toLowerCase(), name: receipt.name, type: receipt.type, data: bytes.buffer };
    });
    return { id: entry.id.toLowerCase(), flow: entry.flow, cents: entry.cents, date: entry.date,
      note: entry.note, receipts, revision: crypto.randomUUID() };
  });
}

// Merge all validated records in one transaction. Existing IDs are preserved.
export async function importBackup(db, file) {
  let parsed;
  try { parsed = JSON.parse(await file.text()); }
  catch { throw new Error('Die Backup-Datei konnte nicht gelesen werden.'); }
  const entries = decodeBackup(parsed);
  const transaction = db.transaction(STORE, 'readwrite');
  const done = completed(transaction);
  const store = transaction.objectStore(STORE);
  let added = 0;
  let skipped = 0;
  for (const entry of entries) {
    const request = store.get(entry.id);
    request.onsuccess = () => {
      if (request.result) {
        skipped += 1;
      } else {
        store.add(entry);
        added += 1;
      }
    };
  }
  await done;
  return { added, skipped };
}

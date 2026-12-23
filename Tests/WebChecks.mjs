import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { setTimeout } from 'node:timers/promises';
import { chromium, webkit } from 'playwright';
import { parseCents, money, amountInput } from '../docs/ledger.js';

for (const [input, expected] of [['1,25', 125], [' 12.5 ', 1250], ['0,01', 1], ['100', 10000]]) {
  assert.equal(parseCents(input), expected);
}
for (const input of ['0', '1,234', '-2', '1.000,00', '10000000000', 'abc', '']) {
  assert.equal(parseCents(input), null);
}
assert.equal(money(-1250n), '−12,50 €');
assert.equal(amountInput(12345), '123,45');

const url = 'http://127.0.0.1:8000/docs/';
for (const [name, engine] of [['Chromium', chromium], ['WebKit', webkit]]) {
  const server = spawn('python3', ['-m', 'http.server', '8000', '--bind', '127.0.0.1'], { stdio: 'ignore' });
  let browser;
  try {
    let ready = false;
    for (let i = 0; i < 30; i++) {
      try { if ((await fetch(url)).ok) { ready = true; break; } }
      catch { await setTimeout(200); }
    }
    assert(ready, 'Test server did not start');
    browser = await engine.launch();
    const context = await browser.newContext({
      viewport: { width: 390, height: 844 },
      deviceScaleFactor: 2,
      isMobile: true,
      hasTouch: true,
      acceptDownloads: true
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(url);
    const newBooking = () => page.locator('#new-button').click();
    const save = () => page.locator('#save-button').click();
    const supermarket = page.getByRole('button', { name: /Supermarkt/ });
    const close = id => page.locator('#' + id + ' .close-dialog').click();
    const balance = async expected => {
      await page.waitForFunction(value => document.querySelector('#balance').textContent === value, expected);
    };

    await newBooking();
    await page.locator('#amount').fill('12,50');
    await page.locator('#note').fill('Supermarkt');
    await page.locator('#receipt-input').setInputFiles([
      { name: 'icon-192.png', mimeType: 'image/png', buffer: await readFile('docs/icons/icon-192.png') },
      { name: 'Beleg.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 Testbeleg') }
    ]);
    await save();
    try {
      await supermarket.waitFor({ timeout: 10000 });
      await balance('−12,50 €');
    } catch (error) {
      console.error(name, 'First save diagnostics', await page.locator('body').innerText(), errors);
      console.error(await page.evaluate(() => ({
        formValid: document.querySelector('#booking-form').checkValidity(),
        date: document.querySelector('#date').value,
        amount: document.querySelector('#amount').value,
        editorOpen: document.querySelector('#editor').open,
        editorError: document.querySelector('#editor-error').textContent
      })));
      throw error;
    }

    await newBooking();
    await page.locator('input[value="income"]').check();
    await page.locator('#amount').fill('250');
    await page.locator('#note').fill('Gehalt');
    await save();
    await balance('237,50 €');

    await supermarket.click();
    const id = await page.locator('#detail-id').innerText();
    await page.getByRole('button', { name: 'icon-192.png' }).click();
    await page.waitForFunction(() => document.querySelector('#preview-content img')?.naturalWidth > 0);
    await close('preview');
    await page.getByRole('button', { name: 'Beleg.pdf' }).click();
    assert.match(await page.getByRole('link', { name: 'PDF öffnen' }).getAttribute('href'), /^blob:/);
    await close('preview');
    await page.locator('#edit-button').click();
    await page.locator('#amount').fill('10,00');
    await save();
    await balance('240,00 €');
    await supermarket.click();
    assert.equal(await page.locator('#detail-id').innerText(), id);
    assert.equal(await page.locator('#detail-amount').innerText(), '−10,00 €');
    await close('detail');

    await page.locator('#settings-button').click();
    await page.getByText('Offline verfügbar.', { exact: false }).waitFor();
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.locator('#export-button').click()
    ]);
    const backup = await readFile(await download.path());
    const parsed = JSON.parse(backup);
    assert.equal(parsed.bookings.length, 2);
    assert.equal(parsed.bookings.find(item => item.id === id).receipts.length, 2);
    await close('settings');

    // The app shell must reload from the service worker and the records from IndexedDB.
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
    // WebKit's Playwright offline emulation also blocks service-worker responses.
    // Instead stop the actual origin server, so both browsers must use their offline cache.
    const stopped = once(server, 'exit');
    server.kill();
    await stopped;
    await assert.rejects(fetch(url));
    if (name === 'Chromium') await context.setOffline(true);
    await page.reload();
    await supermarket.waitFor();
    await balance('240,00 €');
    await supermarket.click();
    assert.equal(await page.locator('#detail-id').innerText(), id);
    await page.locator('#edit-button').click();
    page.once('dialog', dialog => dialog.accept());
    await page.locator('#delete-button').click();
    await supermarket.waitFor({ state: 'detached' });
    await balance('250,00 €');

    await page.locator('#settings-button').click();
    await page.locator('#backup-input').setInputFiles({
      name: 'backup.json', mimeType: 'application/json', buffer: backup
    });
    await page.getByText('1 Buchungen importiert. 1 bereits vorhandene IDs übersprungen.').waitFor();
    await close('settings');
    await balance('240,00 €');
    await supermarket.click();
    assert.equal(await page.locator('#detail-id').innerText(), id);
    assert.equal(await page.getByRole('button', { name: 'Beleg.pdf' }).count(), 1);
    await close('detail');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
    assert.deepEqual(errors, []);
    console.log(name + ': Buchungen, Saldo, IDs, Belege, Offline-Modus und Backup geprüft.');
    await context.close();
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null && server.signalCode === null) {
      const stopped = once(server, 'exit');
      server.kill();
      await stopped;
    }
  }
}

import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { chromium } from 'playwright';
import { strFromU8, unzipSync } from 'fflate';

import { writeWorkbook } from '../src/xlsx.js';

const files = new Map([
  ['/index.html', 'text/html'], ['/styles.css', 'text/css'], ['/app.js', 'text/javascript'],
]);
const server = createServer(async (request, response) => {
  const path = request.url === '/' ? '/index.html' : request.url;
  if (!files.has(path)) return response.writeHead(404).end();
  response.writeHead(200, { 'content-type': files.get(path) });
  response.end(await readFile('dist' + path));
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const url = `http://127.0.0.1:${server.address().port}`;
let browser;

function consumerIds(xml) {
  return Array.from(xml.matchAll(/<ConsumerNo>([A-Za-z0-9]+)<\/ConsumerNo>/gu), match => match[1]);
}

async function save(page, button) {
  const [file] = await Promise.all([page.waitForEvent('download'), page.locator(button).click()]);
  return { name: file.suggestedFilename(), bytes: await readFile(await file.path()) };
}

async function generateSr(page, workbook, upload, period, expectedCount) {
  await page.locator('#upload-date').fill(upload);
  await page.locator('#workbook').setInputFiles(workbook);
  await page.locator('#regenerate').waitFor();
  await page.locator('#reading-period').fill(period);
  await page.locator('#regenerate').click();
  assert.equal(await page.locator('#total').textContent(), String(expectedCount),
    await page.locator('#conversion-status').textContent());
  return save(page, '#original');
}

async function applyExclusions(page, ids, expectedRemaining) {
  await page.locator('#ids').fill(ids);
  await page.locator('#review-button').click();
  await page.locator('#confirm').check();
  await page.locator('#apply').click();
  assert.equal(await page.locator('#remaining').textContent(), String(expectedRemaining));
}

try {
  browser = await chromium.launch({ executablePath: process.env.PED_CHROMIUM || undefined });
  const page = await browser.newPage({ viewport: { width: 1330, height: 1000 } });
  const requests = [];
  const errors = [];
  page.on('request', request => requests.push(request.url()));
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(url);

  const synthetic = writeWorkbook([{ name: 'Synthetic', rows: [
    ['Date', 'Name', 'Consumer Number', 'Active Energy Import(kWh_Imp)', 'Active Energy Export(kWh_Exp)', 'Note'],
    ['2030-12-22', 'Meter A', '00-1201', '8.5', '1.5', '=1+1'],
    ['2030-12-22', 'Meter B', '00-1202', '11.2', '0', 'later rejected'],
    ['2030-12-22', 'Meter A', '00-1201', '12', '2', 'second reading'],
    ['2030-12-22', 'Meter C', '00-1203', '3', '0', 'retained'],
    ['2030-12-22', 'Meter D', '00-1204', '0.49', '4', 'filtered'],
    ['2030-12-22', 'Meter E', '00-1205', '', '1', 'filtered'],
  ] }]);
  const sr = await generateSr(page, {
    name: 'synthetic 00-12.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from(synthetic),
  }, '2030-12-23', '2030-11', 4);
  assert.equal(sr.name, 'SR231230-0012.xml');
  const fullSr = sr.bytes.toString();
  assert.deepEqual(consumerIds(fullSr), ['001201', '001202', '001201', '001203']);
  assert.match(fullSr, /<ActiveImport>9<\/ActiveImport>/u);
  assert.match(fullSr, /<ActiveExport>2<\/ActiveExport>/u);
  await page.locator('#update-ids').fill('001202 001201, 001201\n9999');
  await page.locator('#review-updates').click();
  assert.equal(await page.locator('#update-unmatched').textContent(), '9999');
  assert.equal(await page.locator('#download-csu').isDisabled(), true);
  await page.locator('#update-ids').fill('001202 001201, 001201');
  await page.locator('#review-updates').click();
  const csu = await save(page, '#download-csu');
  assert.equal(csu.name, 'CSU231230-0012.xml');
  assert.match(csu.bytes.toString(), /COUNT="2"/u);
  assert.deepEqual(consumerIds(csu.bytes.toString()), ['001201', '001202']);
  assert.equal(await page.locator('#removed').textContent(), '0');
  const retry = await save(page, '#retry-sr');
  assert.equal(retry.name, sr.name);
  assert.deepEqual(retry.bytes, sr.bytes);

  await page.locator('#ids').fill('001201 001202 001203');
  await page.locator('#review-button').click();
  await page.locator('#confirm').check();
  assert.equal(await page.locator('#apply').isDisabled(), true);
  await applyExclusions(page, '001202', 3);
  const firstCorrected = await save(page, '#download-current');
  assert.deepEqual(consumerIds(firstCorrected.bytes.toString()), ['001201', '001201', '001203']);
  await applyExclusions(page, '001201', 1);
  assert.equal(await page.locator('#removed').textContent(), '3');
  const corrected = await save(page, '#download-current');
  assert.equal(corrected.name, sr.name);
  assert.match(corrected.bytes.toString(), /COUNT="1"/u);
  assert.deepEqual(consumerIds(corrected.bytes.toString()), ['001203']);
  const report = await save(page, '#download-report');
  assert.equal(report.name, 'SR231230-0012-removed.xlsx');
  const parts = unzipSync(report.bytes);
  assert.match(strFromU8(parts['xl/worksheets/sheet1.xml']), /001201/u);
  assert.match(strFromU8(parts['xl/worksheets/sheet2.xml']), /second reading/u);
  assert.match(strFromU8(parts['xl/worksheets/sheet2.xml']), /<t xml:space="preserve">=1\+1<\/t>/u);
  if (process.env.PED_SCREENSHOT) await page.screenshot({ path: process.env.PED_SCREENSHOT, fullPage: true });

  await page.reload();
  await page.locator('#xml-file').setInputFiles({ name: csu.name, mimeType: 'application/xml', buffer: csu.bytes });
  await page.waitForFunction(() => Boolean(document.querySelector('#conversion-status.error')));
  assert.equal(await page.locator('#total').textContent(), '—');
  await page.locator('#xml-file').setInputFiles({ name: sr.name, mimeType: 'application/xml', buffer: sr.bytes });
  await page.waitForFunction(() => document.querySelector('#total').textContent === '4');
  await page.locator('#update-ids').fill('001203');
  await page.locator('#review-updates').click();
  assert.deepEqual(consumerIds((await save(page, '#download-csu')).bytes.toString()), ['001203']);

  const dualWorkbook = process.env.PED_DUAL_WORKBOOK;
  const exampleCsu = process.env.PED_DUAL_CSU;
  const exampleSr = process.env.PED_DUAL_SR;
  if (dualWorkbook && exampleCsu && exampleSr) {
    await page.reload();
    const full = await generateSr(page, dualWorkbook, '2026-12-23', '2026-11', 530);
    const expectedCsu = await readFile(exampleCsu);
    await page.locator('#update-ids').fill(consumerIds(expectedCsu.toString()).join('\n'));
    await page.locator('#review-updates').click();
    assert.ok((await save(page, '#download-csu')).bytes.equals(expectedCsu), '76-consumer CSU must match the portal sample');
    assert.ok((await save(page, '#retry-sr')).bytes.equals(full.bytes), 'The 530-reading retry must be unchanged');
    const expectedSr = await readFile(exampleSr);
    const retained = new Set(consumerIds(expectedSr.toString()));
    const simulatedRejections = consumerIds(full.bytes.toString()).filter(id => !retained.has(id));
    assert.equal(simulatedRejections.length, 62);
    await applyExclusions(page, simulatedRejections.join('\n'), 468);
    const final = await save(page, '#download-current');
    assert.ok(final.bytes.equals(expectedSr), 'Corrected SR must match the supplied 468-reading example');
    console.log('Sample replay verified 530 full SR readings, a matching 76-consumer CSU, an unchanged SR retry, and a matching 468-reading corrected SR.');
  }
  assert.ok(requests.every(request => request.startsWith(url + '/')));
  assert.deepEqual(errors, []);
  console.log('Browser workflow passed for full SR, CSU updates, unchanged retry, final exclusions and report.');
} finally {
  await browser?.close();
  server.close();
}

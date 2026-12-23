import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { chromium } from 'playwright';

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

try {
  browser = await chromium.launch({ executablePath: process.env.PED_CHROMIUM || undefined });
  const page = await browser.newPage({ viewport: { width: 1330, height: 1000 } });
  const requests = [];
  const errors = [];
  page.on('request', request => requests.push(request.url()));
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(url);
  const synthetic = writeWorkbook([{ name: 'Synthetic', rows: [
    ['Date', 'MP Name', 'Reference Code', 'Active Import(kWh)', 'Note'],
    ['2030-11-30', 'Meter A', '00-1201', '8', '=1+1'],
    ['2030-11-30', 'Meter B', '00-1202', '10', 'retained'],
    ['2030-11-30', 'Meter C', '00-1201', '12', 'second reading'],
    ['2030-11-30', 'Meter D', '00-1203', '0.4', 'filtered'],
    ['2030-11-30', 'Meter E', '00-1204', '3', 'later attempt'],
  ] }]);
  const sampleWorkbook = process.env.PED_SAMPLE_WORKBOOK;
  const sampleXml = process.env.PED_SAMPLE_XML;
  if (sampleWorkbook && sampleXml) {
    await page.locator('#upload-date').fill('2026-12-01');
    const start = performance.now();
    await page.locator('#workbook').setInputFiles(sampleWorkbook);
    await page.waitForFunction(() => document.querySelector('#total').textContent === '582' || document.querySelector('#conversion-status.error'));
    assert.equal(await page.locator('#total').textContent(), '582', await page.locator('#conversion-status').textContent());
    const [file] = await Promise.all([page.waitForEvent('download'), page.locator('#original').click()]);
    const output = await readFile(await file.path(), 'utf8');
    const expected = await readFile(sampleXml, 'utf8');
    assert.ok(output === expected, 'The generated XML must match the portal example byte for byte');
    console.log(`Supplied sample matched byte for byte. ${Math.round(performance.now() - start)} ms including browser test and download.`);
  }
  await page.locator('#upload-date').fill('2030-12-01');
  await page.locator('#workbook').setInputFiles({
    name: 'synthetic 00-12.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from(synthetic),
  });
  await page.waitForFunction(() => document.querySelector('#total').textContent === '4');
  await page.locator('#ids').fill('001201, 001201\n999999');
  await page.locator('#review-button').click();
  assert.equal(await page.locator('#matched-list').textContent(), '001201  (2)');
  assert.equal(await page.locator('#unmatched-list').textContent(), '999999');
  assert.equal(await page.locator('#apply').isDisabled(), true);
  await page.locator('#confirm').check();
  await page.locator('#apply').click();
  assert.equal(await page.locator('#remaining').textContent(), '2');
  await page.locator('#ids').fill('001204');
  await page.locator('#review-button').click();
  await page.locator('#confirm').check();
  await page.locator('#apply').click();
  assert.equal(await page.locator('#removed').textContent(), '3');
  const [corrected] = await Promise.all([page.waitForEvent('download'), page.locator('#download-current').click()]);
  const xml = await readFile(await corrected.path(), 'utf8');
  assert.ok(xml.includes('COUNT="1"'));
  assert.ok(xml.includes('<ConsumerNo>001202</ConsumerNo>'));
  assert.ok(!xml.includes('001201') && !xml.includes('001204'));
  assert.equal(corrected.suggestedFilename(), 'CSU011230-0012.xml');
  const [report] = await Promise.all([page.waitForEvent('download'), page.locator('#download-report').click()]);
  assert.match(report.suggestedFilename(), /-removed\.xlsx$/u);
  const reportBytes = await readFile(await report.path());
  const { strFromU8, unzipSync } = await import('fflate');
  const parts = unzipSync(reportBytes);
  assert.match(strFromU8(parts['xl/worksheets/sheet1.xml']), /001201/u);
  assert.match(strFromU8(parts['xl/worksheets/sheet2.xml']), /second reading/u);
  assert.match(strFromU8(parts['xl/worksheets/sheet2.xml']), /<t xml:space="preserve">=1\+1<\/t>/u);
  if (process.env.PED_SCREENSHOT) await page.screenshot({ path: process.env.PED_SCREENSHOT, fullPage: true });
  await page.reload();
  await page.locator('#xml-file').setInputFiles({
    name: 'original.xml', mimeType: 'application/xml',
    buffer: Buffer.from('<SMARTCONSUMERS REFERENCE="CSU011230-0012" UPLOAD_DATE="01122030" COUNT="2"><SMARTCONSUMER><ConsumerNo>0002</ConsumerNo><IsSmart>1</IsSmart></SMARTCONSUMER><SMARTCONSUMER><ConsumerNo>0003</ConsumerNo><IsSmart>1</IsSmart></SMARTCONSUMER></SMARTCONSUMERS>'),
  });
  await page.waitForFunction(() => document.querySelector('#total').textContent === '2');
  await page.locator('#ids').fill('0002');
  await page.locator('#review-button').click();
  await page.locator('#confirm').check();
  await page.locator('#apply').click();
  assert.equal(await page.locator('#remaining').textContent(), '1');

  await page.reload();
  const billingWorkbook = writeWorkbook([{ name: 'Synthetic', rows: [
    ['Date', 'Name', 'Consumer Number', 'Active Energy Import(kWh_Imp)', 'Active Energy Export(kWh_Exp)'],
    ['2030-12-22', 'Meter A', '00-1201', '8.5', '1.5'],
    ['2030-12-22', 'Meter B', '00-1202', '11.2', '0'],
    ['2030-12-22', 'Meter C', '00-1203', '3', '0'],
    ['2030-12-22', 'Meter D', '00-1204', '0.49', '4'],
    ['2030-12-22', 'Meter E', '00-1205', '', '1'],
  ] }]);
  await page.locator('#upload-date').fill('2030-12-23');
  await page.locator('#workbook').setInputFiles({
    name: 'synthetic 00-12.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from(billingWorkbook),
  });
  await page.waitForFunction(() => document.querySelector('#total').textContent === '3');
  const [csuFile] = await Promise.all([page.waitForEvent('download'), page.locator('#original').click()]);
  const originalCsu = await readFile(await csuFile.path(), 'utf8');
  await page.locator('#xml-format').selectOption('SR');
  await page.locator('#reading-period').fill('2030-11');
  await page.locator('#regenerate').click();
  const [srFile] = await Promise.all([page.waitForEvent('download'), page.locator('#original').click()]);
  const originalSr = await readFile(await srFile.path(), 'utf8');
  const xmlIds = xml => Array.from(xml.matchAll(/<ConsumerNo>([A-Za-z0-9]+)<\/ConsumerNo>/gu), match => match[1]);
  assert.deepEqual(xmlIds(originalCsu), ['001201', '001202', '001203']);
  assert.deepEqual(xmlIds(originalSr), xmlIds(originalCsu));
  assert.equal(srFile.suggestedFilename(), 'SR231230-0012.xml');
  assert.match(originalSr, /<ActiveImport>9<\/ActiveImport>/u);
  assert.match(originalSr, /<ActiveExport>2<\/ActiveExport>/u);
  await page.locator('#ids').fill('001201,001202,001203');
  await page.locator('#review-button').click();
  await page.locator('#confirm').check();
  assert.equal(await page.locator('#apply').isDisabled(), true);
  await page.locator('#ids').fill('001201');
  await page.locator('#review-button').click();
  await page.locator('#confirm').check();
  await page.locator('#apply').click();
  assert.equal(await page.locator('#remaining').textContent(), '2');
  const [srReport] = await Promise.all([page.waitForEvent('download'), page.locator('#download-report').click()]);
  assert.match(srReport.suggestedFilename(), /^SR.*-removed\.xlsx$/u);
  const reportSheet = strFromU8(unzipSync(await readFile(await srReport.path()))['xl/worksheets/sheet1.xml']);
  assert.match(reportSheet, /ActiveExport/u);
  assert.match(reportSheet, /001201/u);
  await page.locator('#xml-format').selectOption('CSU');
  assert.equal(await page.locator('#remaining').textContent(), '3');
  await page.locator('#xml-format').selectOption('SR');
  assert.equal(await page.locator('#remaining').textContent(), '2');
  await page.reload();
  await page.locator('#xml-file').setInputFiles({
    name: 'original-sr.xml', mimeType: 'application/xml', buffer: Buffer.from(originalSr),
  });
  await page.waitForFunction(() => document.querySelector('#xml-format').value === 'SR');
  assert.equal(await page.locator('#total').textContent(), '3');

  const dualWorkbook = process.env.PED_DUAL_WORKBOOK;
  if (dualWorkbook) {
    await page.reload();
    await page.locator('#upload-date').fill('2026-12-23');
    await page.locator('#workbook').setInputFiles(dualWorkbook);
    await page.waitForFunction(() => document.querySelector('#total').textContent === '530' || document.querySelector('#conversion-status.error'));
    const actual = [];
    for (const kind of ['CSU', 'SR']) {
      await page.locator('#xml-format').selectOption(kind);
      if (kind === 'SR') await page.locator('#reading-period').fill('2026-11');
      await page.locator('#regenerate').click();
      assert.equal(await page.locator('#total').textContent(), '530', await page.locator('#conversion-status').textContent());
      const [exported] = await Promise.all([page.waitForEvent('download'), page.locator('#original').click()]);
      const output = await readFile(await exported.path(), 'utf8');
      actual.push(xmlIds(output));
      assert.match(output, /COUNT="530"/u);
      assert.equal(actual.at(-1).length, 530);
      if (kind === 'SR' && process.env.PED_DUAL_SR) {
        const expected = await readFile(process.env.PED_DUAL_SR, 'utf8');
        const readings = text => Array.from(text.matchAll(/<SMART_METER_READING>[\s\S]*?<\/SMART_METER_READING>/gu),
          match => match[0]);
        const outputReadings = new Set(readings(output));
        assert.equal(outputReadings.size, 530);
        assert.ok(readings(expected).every(reading => outputReadings.has(reading)));
      }
    }
    assert.ok(actual[0].every((id, index) => id === actual[1][index]), 'Both formats must use the same consumer rows in order');
    console.log('The supplied workbook produced 530 eligible rows in both formats, in the same order.');
  }
  assert.ok(requests.every(request => request.startsWith(url + '/')));
  assert.deepEqual(errors, []);
  console.log('Browser workflow passed, including conversion, reviewed exclusions, XML/report downloads and XML import.');
} finally {
  await browser?.close();
  server.close();
}

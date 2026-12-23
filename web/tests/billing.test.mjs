import assert from 'node:assert/strict';
import test from 'node:test';

import {
  csuMetadataForSr, encodeXml, portalMetadata, reviewCsuUpdates, reviewIds, roundedReading, suggestCycle, todayInPuducherry,
} from '../src/billing.js';

test('uses the portal filename and upload date pattern', () => {
  const format = portalMetadata('2030-12-01', '00-12');
  assert.deepEqual(format, { reference: 'CSU011230-0012', date: '01122030' });
  const xml = encodeXml([{ id: '00120005', smart: '1' }], format);
  assert.equal(xml, [
    '<SMARTCONSUMERS REFERENCE="CSU011230-0012" UPLOAD_DATE="01122030" COUNT="1">',
    '\t<SMARTCONSUMER>', '\t\t<ConsumerNo>00120005</ConsumerNo>', '\t\t<IsSmart>1</IsSmart>',
    '\t</SMARTCONSUMER>', '</SMARTCONSUMERS>',
  ].join('\r\n'));
  assert.throws(() => portalMetadata('2030-02-31', '0012'));
});

test('keeps leading zeros while removing all records for duplicate consumer IDs', () => {
  const selection = reviewIds('0002AB, 0002AB\t0005 2', [{ id: '0002AB' }, { id: '2' }, { id: '0002AB' }, { id: '4' }]);
  assert.deepEqual(selection.matched, [['0002AB', 2], ['2', 1]]);
  assert.deepEqual(selection.unmatched, ['0005']);
  assert.deepEqual(selection.positions, [0, 1, 2]);
  assert.equal(selection.remaining, 1);
  assert.equal(selection.duplicates, 1);
});

test('suggests metadata without requiring a schema upload', () => {
  assert.equal(suggestCycle('billing 42-11 30112026.xlsx', [{ id: '42110010' }]), '4211');
  assert.equal(suggestCycle('billing.xlsx', [{ id: '00120010' }, { id: '00120011' }]), '0012');
  assert.equal(suggestCycle('billing.xlsx', [{ id: '00120010' }, { id: '00130011' }]), '');
  assert.equal(todayInPuducherry(new Date('2030-11-30T23:30:00Z')), '2030-12-01');
});

test('writes SR metadata and integer readings in the schema order', () => {
  const metadata = portalMetadata('2030-12-23', '00-12', 'SR', '2030-11');
  const xml = encodeXml([{ id: '0012AB', importReading: '2.5', exportReading: '-1.5', row: 2 }], metadata);
  assert.equal(xml, [
    '<SMART_METER_READINGS REFERENCE="SR231230-0012" UPLOAD_DATE="23122030" COUNT="1" BILL_MONTH="11" BILL_YEAR="2030">',
    '\t<SMART_METER_READING>', '\t\t<ConsumerNo>0012AB</ConsumerNo>', '\t\t<MeterReadingMonth>11</MeterReadingMonth>',
    '\t\t<MeterReadingYear>2030</MeterReadingYear>', '\t\t<ActiveImport>3</ActiveImport>',
    '\t\t<ActiveExport>-2</ActiveExport>', '\t</SMART_METER_READING>', '</SMART_METER_READINGS>',
  ].join('\r\n'));
  assert.equal(roundedReading('.49'), '0');
  assert.equal(roundedReading('-0.50'), '-1');
  assert.equal(roundedReading('9223372036854775807'), '9223372036854775807');
  assert.throws(() => roundedReading('9223372036854775807.5'), /integer range/u);
  assert.throws(() => roundedReading(''), /numeric/u);
});

test('CSU includes each portal update ID once and leaves the SR readings intact', () => {
  const sr = {
    kind: 'SR', reference: 'SR231230-0012', uploadDate: '23122030',
    records: [{ id: '001203' }, { id: '001201' }, { id: '001203' }, { id: '001202' }],
  };
  const review = reviewCsuUpdates('001201 001203 001203 unknown', sr.records);
  assert.deepEqual(review.updates, [{ id: '001203', smart: '1' }, { id: '001201', smart: '1' }]);
  assert.deepEqual(review.unmatched, ['unknown']);
  assert.equal(review.duplicates, 1);
  assert.equal(sr.records.length, 4);
  assert.deepEqual(csuMetadataForSr(sr), { reference: 'CSU231230-0012', date: '23122030' });
});

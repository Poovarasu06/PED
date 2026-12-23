import assert from 'node:assert/strict';
import test from 'node:test';

import { encodeXml, portalMetadata, reviewIds, suggestCycle, todayInPuducherry } from '../src/billing.js';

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

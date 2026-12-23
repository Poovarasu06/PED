import { MAX_FILE_BYTES, workbookRows, writeWorkbook } from './xlsx.js';

export { MAX_FILE_BYTES };

const HEADERS = {
  reference: ['Date', 'MP Name', 'Reference Code', 'Active Import(kWh)'],
  consumer: ['Date', 'Name', 'Consumer Number', 'Active Energy Import(kWh_Imp)', 'Active Energy Export(kWh_Exp)'],
};
const FORMATS = {
  CSU: {
    root: 'SMARTCONSUMERS', record: 'SMARTCONSUMER',
    fields: [['id', 'ConsumerNo'], ['smart', 'IsSmart']],
  },
  SR: {
    root: 'SMART_METER_READINGS', record: 'SMART_METER_READING',
    fields: [['id', 'ConsumerNo'], ['month', 'MeterReadingMonth'], ['year', 'MeterReadingYear'],
      ['imported', 'ActiveImport'], ['exported', 'ActiveExport']],
  },
};
const LONG_LIMIT = 2n ** 63n;
const ID = /^[A-Za-z0-9]+$/u;
function consumerNumber(cell) {
  const value = cell?.value;
  if (typeof value === 'string') return value.trim().replaceAll('-', '');
  if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value < 10 ** 15) {
    const plain = String(value);
    return /^0+$/u.test(cell.format ?? '') ? plain.padStart(cell.format.length, '0') : plain;
  }
  return '';
}

function nonzeroImport(value, location) {
  if (value == null || (typeof value === 'string' && value.trim() === '')) return false;
  if (typeof value !== 'string' && typeof value !== 'number') {
    throw new Error(`Expected a numeric Active Import at ${location}.`);
  }
  const number = Number(value);
  if (!Number.isFinite(number) || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/iu.test(String(value).trim())) {
    throw new Error(`Expected a numeric Active Import at ${location}.`);
  }
  return Math.abs(number) >= 0.5;
}

export function parseWorkbook(contents) {
  const records = [];
  const sources = new Map();
  const headersBySheet = new Map();
  let filtered = 0;
  let layout;
  for (const { sheet, row, cells } of workbookRows(contents)) {
    const found = Object.entries(HEADERS).find(([, names]) =>
      names.every((value, index) => value === cells[index]?.value));
    if (found) {
      if (layout && layout !== found[0]) throw new Error('Use a workbook with one billing layout.');
      layout = found[0];
      headersBySheet.set(sheet, cells.map(cell => cell?.value));
      continue;
    }
    const headers = headersBySheet.get(sheet);
    if (!headers || !cells.some(cell => cell?.value || cell?.unsupported)) continue;
    const location = `row ${row} of the billing sheet`;
    if (layout === 'reference' && cells[3]?.unsupported) {
      throw new Error(`Expected a numeric Active Import at ${location}.`);
    }
    const id = consumerNumber(cells[2]);
    const keep = layout === 'reference' ? nonzeroImport(cells[3]?.value, location) : Boolean(id);
    if (keep && !ID.test(id)) throw new Error(`Expected an alphanumeric consumer ID at ${location}.`);
    if (ID.test(id)) {
      const fields = Object.create(null);
      for (let index = 0; index < Math.max(headers.length, cells.length); index += 1) {
        const base = String(headers[index] ?? ('Column ' + (index + 1)));
        let name = base;
        while (Object.hasOwn(fields, name)) name += ` [${index + 1}]`;
        fields[name] = cells[index]?.original ?? '';
      }
      if (!sources.has(id)) sources.set(id, []);
      sources.get(id).push({ sheet, row, fields });
    }
    if (keep) {
      const importReading = cells[3]?.unsupported ? '' : cells[3]?.original;
      const exportColumn = layout === 'consumer' ? 4 : headers.indexOf('Active Export(kWh)');
      const exportCell = cells[exportColumn];
      const exportReading = exportCell?.unsupported ? '' : exportCell?.original;
      records.push({ id, smart: '1', importReading, exportReading, row });
    } else if (layout === 'reference') {
      filtered += 1;
    }
  }
  if (!layout) throw new Error('No sheet has the expected Reference Code or Consumer Number billing headers.');
  if (!records.length) throw new Error('The workbook has no eligible consumer records.');
  return { records, sources, filtered, layout };
}

export function todayInPuducherry(date = new Date()) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(date);
  const { year, month, day } = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${year}-${month}-${day}`;
}

export function suggestCycle(filename, records) {
  const fromName = filename.match(/(?:^|[^\d])(\d{2})-(\d{2})(?!\d)/u);
  const prefix = records[0]?.id.slice(0, 4);
  if (fromName) return fromName[1] + fromName[2];
  return /^\d{4}$/u.test(prefix ?? '') && records.every(record => record.id.startsWith(prefix)) ? prefix : '';
}

export function portalMetadata(date, cycle, kind = 'CSU', period = '') {
  if (!/^\d{4}-\d{2}-\d{2}$/u.test(date) || Number.isNaN(Date.parse(date)) ||
      new Date(date).toISOString().slice(0, 10) !== date) {
    throw new Error('Choose a valid upload date.');
  }
  const digits = cycle.trim().replace('-', '');
  if (!/^\d{4}$/u.test(digits)) throw new Error('Enter a 4-digit billing cycle code, such as 1234.');
  const [year, month, day] = date.split('-');
  if (!Object.hasOwn(FORMATS, kind)) throw new Error('Choose CSU or SR.');
  const metadata = { reference: `${kind}${day}${month}${year.slice(2)}-${digits}`, date: day + month + year };
  if (kind === 'SR') {
    if (!/^[1-9]\d{3}-(?:0[1-9]|1[0-2])$/u.test(period)) throw new Error('Choose the SR reading month and year.');
    const [billYear, billMonth] = period.split('-').map(Number);
    Object.assign(metadata, { billMonth, billYear });
  }
  return metadata;
}

function validPeriod(month, year) {
  return /^(?:[1-9]|1[0-2])$/u.test(String(month)) && /^[1-9]\d{3}$/u.test(String(year));
}

function validLong(value) {
  if (!/^[+-]?\d{1,19}$/u.test(value ?? '')) return false;
  const number = BigInt(value);
  return number >= -LONG_LIMIT && number < LONG_LIMIT;
}

export function roundedReading(value, label = 'reading') {
  const input = String(value ?? '').trim();
  const match = /^([+-]?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/iu.exec(input);
  if (!match || !(match[2] || match[3])) throw new Error(`Enter a numeric ${label}.`);
  const [, sign, whole, fraction = '', exponent = '0'] = match;
  const combined = whole + fraction;
  const first = combined.search(/[1-9]/u);
  if (first === -1) return '0';
  const point = whole.length + Number(exponent) - first;
  if (point < 0) return '0';
  if (point > 19) throw new Error(`The ${label} is outside the supported integer range.`);
  const digits = combined.slice(first);
  let number = BigInt(digits.slice(0, point).padEnd(point, '0') || '0');
  if ((digits[point] ?? '0') >= '5') number += 1n;
  if (sign === '-') number = -number;
  if (number < -LONG_LIMIT || number >= LONG_LIMIT) {
    throw new Error(`The ${label} is outside the supported integer range.`);
  }
  return String(number);
}

export function needsApprovedIds(source, kind) {
  return kind === 'SR' || source.layout === 'consumer';
}

export function chooseRecords(source, kind, approved) {
  if (!needsApprovedIds(source, kind)) return source.records;
  if (!approved.trim()) {
    throw new Error(`Paste the approved ConsumerNo values for ${kind} before generating the XML.`);
  }
  const selection = reviewIds(approved, source.records);
  if (selection.unmatched.length) {
    throw new Error(`${selection.unmatched.length} approved ID(s) are missing from the eligible workbook rows. Check the list before exporting.`);
  }
  return selection.positions.map(index => source.records[index]);
}

function validateRecord(kind, record) {
  if (typeof record.id !== 'string' || !ID.test(record.id)) return false;
  if (kind === 'CSU') return ['0', '1'].includes(record.smart);
  return validPeriod(record.month, record.year) && validLong(record.imported) && validLong(record.exported);
}

export function encodeXml(records, metadata) {
  const { reference, date, billMonth, billYear } = metadata;
  const kind = /^(CSU|SR)\d{6}-\d{4}$/u.exec(reference)?.[1];
  if (!kind || !/^\d{8}$/u.test(date)) throw new Error('The upload date or XML reference is invalid.');
  if (kind === 'SR' && !validPeriod(billMonth, billYear)) throw new Error('Choose the SR reading month and year.');
  if (!records.length) throw new Error('There are no records to export.');
  const { root, record: item, fields } = FORMATS[kind];
  const period = kind === 'SR' ? ` BILL_MONTH="${billMonth}" BILL_YEAR="${billYear}"` : '';
  const lines = [`<${root} REFERENCE="${reference}" UPLOAD_DATE="${date}" COUNT="${records.length}"${period}>`];
  for (const source of records) {
    const record = kind === 'CSU' ? source : {
      id: source.id, month: billMonth, year: billYear,
      imported: roundedReading(source.importReading, `Active Import at row ${source.row}`),
      exported: roundedReading(source.exportReading, `Active Export at row ${source.row}`),
    };
    if (!validateRecord(kind, record)) throw new Error('The XML contains an invalid consumer record.');
    lines.push(`\t<${item}>`);
    for (const [key, tag] of fields) lines.push(`\t\t<${tag}>${record[key]}</${tag}>`);
    lines.push(`\t</${item}>`);
  }
  lines.push(`</${root}>`);
  return lines.join('\r\n');
}

export function readXml(text) {
  if (/<!\s*(?:DOCTYPE|ENTITY)/iu.test(text)) throw new Error('XML declarations for DTDs and entities are unsupported.');
  const document = new DOMParser().parseFromString(text, 'application/xml');
  const root = document.documentElement;
  if (root.localName === 'parsererror' || document.querySelector('parsererror')) {
    throw new Error('The file could not be parsed as XML.');
  }
  const kind = Object.keys(FORMATS).find(key => FORMATS[key].root === root.tagName);
  if (!kind || root.namespaceURI) throw new Error('Choose a CSU or SR portal XML.');
  const { record: item, fields } = FORMATS[kind];
  const reference = root.getAttribute('REFERENCE');
  const count = root.getAttribute('COUNT');
  const date = root.getAttribute('UPLOAD_DATE');
  const records = Array.from(root.children, (node, index) => {
    const elements = Array.from(node.children);
    const record = Object.fromEntries(fields.map(([key], field) => [key, elements[field]?.textContent]));
    if (node.tagName !== item || node.namespaceURI || elements.length !== fields.length ||
        fields.some(([, tag], field) => elements[field].tagName !== tag || elements[field].namespaceURI ||
          elements[field].childElementCount) || !validateRecord(kind, record)) {
      throw new Error(`Record ${index + 1} does not match the ${kind} XML format.`);
    }
    return record;
  });
  if (!reference || !/^\d{8}$/u.test(date ?? '') || !/^\d+$/u.test(count ?? '') || Number(count) !== records.length) {
    throw new Error('The portal XML is missing valid REFERENCE, UPLOAD_DATE or COUNT metadata.');
  }
  if (kind === 'SR') {
    const month = root.getAttribute('BILL_MONTH');
    const year = root.getAttribute('BILL_YEAR');
    if (!records.length || (month !== null && !validPeriod(month, 2000)) ||
        (year !== null && !validPeriod(1, year))) throw new Error('The SR XML needs at least one reading and a valid billing period.');
  }
  return { document, kind, reference, records };
}

export function reviewIds(pasted, records) {
  const items = pasted.split(/[\s,]+/u).filter(Boolean);
  if (!items.length) throw new Error('Paste at least one ConsumerNo.');
  const invalid = items.filter(id => !ID.test(id));
  if (invalid.length) throw new Error('Paste ConsumerNo values using letters and numbers, separated by spaces, commas or newlines.');
  const ids = new Set(items);
  const tally = new Map();
  const positions = [];
  records.forEach((record, index) => {
    if (!ids.has(record.id)) return;
    tally.set(record.id, (tally.get(record.id) ?? 0) + 1);
    positions.push(index);
  });
  return {
    entered: items.length, duplicates: items.length - ids.size,
    matched: Array.from(ids).filter(id => tally.has(id)).map(id => [id, tally.get(id)]),
    unmatched: Array.from(ids).filter(id => !tally.has(id)),
    positions, remaining: records.length - positions.length,
  };
}

export function reconcileXml(base, review) {
  if (base.kind === 'SR' && !review.remaining) {
    throw new Error('The SR schema requires at least one reading. These exclusions would empty the file.');
  }
  const document = base.document.cloneNode(true);
  const root = document.documentElement;
  const nodes = Array.from(root.children);
  const removed = [];
  for (const position of review.positions) {
    removed.push({ ...base.records[position], position: position + 1 });
    const node = nodes[position];
    const preceding = node.previousSibling;
    if (preceding?.nodeType === 3 && !preceding.textContent.trim()) preceding.remove();
    node.remove();
  }
  root.setAttribute('COUNT', String(root.children.length));
  const xml = new XMLSerializer().serializeToString(document).replace(/\r?\n/gu, '\r\n');
  return { xml, remaining: readXml(xml), removed };
}

export function createRemovedReport(removed, sources, kind = 'CSU') {
  const fields = FORMATS[kind].fields;
  const rows = [[...fields.map(([, tag]) => tag), 'Position in prior XML', 'Attempt', 'Removed at', 'Processing reference']];
  for (const item of removed) {
    rows.push([...fields.map(([key]) => item[key]), item.position, item.attempt, item.date, item.reference]);
  }
  const sheets = [{ name: 'Removed XML records', rows }];
  const consumerIds = new Set(removed.map(item => item.id));
  const originals = Array.from(consumerIds).flatMap(id => (sources.get(id) ?? []).map(row => ({ ...row, id })));
  if (originals.length) {
    const columns = Array.from(new Set(originals.flatMap(row => Object.keys(row.fields))));
    const billing = [['ConsumerNo', 'Source worksheet', 'Source row', ...columns]];
    for (const original of originals) {
      billing.push([original.id, original.sheet, original.row, ...columns.map(field => original.fields[field] ?? '')]);
    }
    sheets.push({ name: 'Original billing rows', rows: billing });
  }
  return writeWorkbook(sheets);
}

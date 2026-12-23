import { MAX_FILE_BYTES, workbookRows, writeWorkbook } from './xlsx.js';

export { MAX_FILE_BYTES };

const HEADERS = ['Date', 'MP Name', 'Reference Code', 'Active Import(kWh)'];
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
  for (const { sheet, row, cells } of workbookRows(contents)) {
    if (HEADERS.every((value, index) => value === cells[index]?.value)) {
      headersBySheet.set(sheet, cells.map(cell => cell?.value));
      continue;
    }
    const headers = headersBySheet.get(sheet);
    if (!headers || !cells.some(cell => cell?.value || cell?.unsupported)) continue;
    const location = `row ${row} of the billing sheet`;
    if (cells[3]?.unsupported) throw new Error(`Expected a numeric Active Import at ${location}.`);
    const keep = nonzeroImport(cells[3]?.value, location);
    const id = consumerNumber(cells[2]);
    if (keep && !ID.test(id)) throw new Error(`Expected an alphanumeric Reference Code at ${location} after removing hyphens.`);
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
    if (keep) records.push({ id, smart: '1' });
    else filtered += 1;
  }
  if (!headersBySheet.size) throw new Error('No sheet has the expected Date, MP Name, Reference Code and Active Import(kWh) headers.');
  if (!records.length) throw new Error('No consumer records remain after filtering zero Active Import.');
  return { records, sources, filtered };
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

export function portalMetadata(date, cycle) {
  if (!/^\d{4}-\d{2}-\d{2}$/u.test(date) || Number.isNaN(Date.parse(date)) ||
      new Date(date).toISOString().slice(0, 10) !== date) {
    throw new Error('Choose a valid upload date.');
  }
  const digits = cycle.trim().replace('-', '');
  if (!/^\d{4}$/u.test(digits)) throw new Error('Enter a 4-digit billing cycle code, such as 1234.');
  const [year, month, day] = date.split('-');
  return { reference: `CSU${day}${month}${year.slice(2)}-${digits}`, date: day + month + year };
}

export function encodeXml(records, metadata) {
  const { reference, date } = metadata;
  if (!/^CSU\d{6}-\d{4}$/u.test(reference) || !/^\d{8}$/u.test(date)) {
    throw new Error('The upload date or XML reference is invalid.');
  }
  const lines = [`<SMARTCONSUMERS REFERENCE="${reference}" UPLOAD_DATE="${date}" COUNT="${records.length}">`];
  for (const { id, smart } of records) {
    if (!ID.test(id) || !['0', '1'].includes(smart)) throw new Error('The XML contains an invalid consumer record.');
    lines.push('\t<SMARTCONSUMER>', `\t\t<ConsumerNo>${id}</ConsumerNo>`,
      `\t\t<IsSmart>${smart}</IsSmart>`, '\t</SMARTCONSUMER>');
  }
  lines.push('</SMARTCONSUMERS>');
  return lines.join('\r\n');
}

export function readXml(text) {
  if (/<!\s*(?:DOCTYPE|ENTITY)/iu.test(text)) throw new Error('XML declarations for DTDs and entities are unsupported.');
  const document = new DOMParser().parseFromString(text, 'application/xml');
  const root = document.documentElement;
  if (root.localName === 'parsererror' || document.querySelector('parsererror')) {
    throw new Error('The file could not be parsed as XML.');
  }
  if (root.tagName !== 'SMARTCONSUMERS' || root.namespaceURI) {
    throw new Error('Choose a portal XML with a SMARTCONSUMERS root.');
  }
  const reference = root.getAttribute('REFERENCE');
  const date = root.getAttribute('UPLOAD_DATE');
  const count = root.getAttribute('COUNT');
  const records = Array.from(root.children, (node, index) => {
    const [consumer, flag, ...extra] = node.children;
    if (node.tagName !== 'SMARTCONSUMER' || node.namespaceURI || !consumer || !flag || extra.length ||
        consumer.tagName !== 'ConsumerNo' || consumer.namespaceURI || consumer.children.length ||
        flag.tagName !== 'IsSmart' || flag.namespaceURI || flag.children.length ||
        !ID.test(consumer.textContent) || !['0', '1'].includes(flag.textContent)) {
      throw new Error(`Record ${index + 1} does not match the portal XML format.`);
    }
    return { id: consumer.textContent, smart: flag.textContent, node, position: index + 1 };
  });
  if (!reference || !/^\d{8}$/u.test(date ?? '') || !/^\d+$/u.test(count ?? '') || Number(count) !== records.length) {
    throw new Error('The portal XML is missing valid REFERENCE, UPLOAD_DATE or COUNT metadata.');
  }
  return { document, root, reference, records };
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
  const document = base.document.cloneNode(true);
  const root = document.documentElement;
  const nodes = Array.from(root.children);
  const removed = [];
  for (const position of review.positions) {
    const { id, smart } = base.records[position];
    removed.push({ id, smart, position: position + 1 });
    const node = nodes[position];
    const preceding = node.previousSibling;
    if (preceding?.nodeType === 3 && !preceding.textContent.trim()) preceding.remove();
    node.remove();
  }
  root.setAttribute('COUNT', String(root.children.length));
  const xml = new XMLSerializer().serializeToString(document).replace(/\r?\n/gu, '\r\n');
  return { xml, remaining: readXml(xml), removed };
}

export function createRemovedReport(removed, sources) {
  const rows = [['ConsumerNo', 'IsSmart', 'Position in prior XML', 'Attempt', 'Removed at', 'Processing reference']];
  for (const item of removed) {
    rows.push([item.id, item.smart, item.position, item.attempt, item.date, item.reference]);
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

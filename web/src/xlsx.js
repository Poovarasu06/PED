import { strFromU8, strToU8, unzipSync, zipSync } from 'fflate';

const SHEET_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const PACKAGE_NS = 'http://schemas.openxmlformats.org/package/2006/relationships';
const XML_DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
export const MAX_FILE_BYTES = 32 * 1024 * 1024;
const MAX_EXPANDED = 128 * 1024 * 1024;
const MAX_ROWS = 200_000;

function xml(bytes) {
  const text = strFromU8(bytes);
  if (/<!\s*(?:DOCTYPE|ENTITY)/iu.test(text)) throw new Error('The workbook contains an unsupported XML declaration.');
  const parsed = new DOMParser().parseFromString(text, 'application/xml');
  if (parsed.querySelector('parsererror')) throw new Error('The workbook contains invalid XML.');
  return parsed;
}

function children(node, name) {
  return Array.from(node?.children ?? []).filter(element => element.localName === name && element.namespaceURI === SHEET_NS);
}

function flattenedText(node) {
  return children(node, 't').map(text => text.textContent).concat(
    children(node, 'r').flatMap(run => children(run, 't').map(text => text.textContent))
  ).join('');
}

function lookup(parts, filename) {
  if (!Object.hasOwn(parts, filename)) throw new Error('The workbook is missing required spreadsheet data.');
  return xml(parts[filename]);
}

function unpack(bytes) {
  if (!bytes.byteLength || bytes.byteLength > MAX_FILE_BYTES) throw new Error('Choose a workbook smaller than 32 MiB.');
  let expanded = 0;
  let entries = 0;
  try {
    return unzipSync(new Uint8Array(bytes), { filter: entry => {
      expanded += entry.originalSize;
      entries += 1;
      if (entries > 4000 || expanded > MAX_EXPANDED) throw new Error('Archive size limit');
      return /^xl\/(?:workbook\.xml|_rels\/workbook\.xml\.rels|styles\.xml|sharedStrings\.xml|worksheets\/[\w.-]+\.xml)$/u.test(entry.name);
    } });
  } catch {
    throw new Error('Could not read the workbook. Choose a valid .xlsx or .xlsm within the size limit.');
  }
}

function columnIndex(reference) {
  const letters = reference?.match(/^([A-Z]+)[1-9]\d*$/u)?.[1] ?? '';
  let index = 0;
  for (const letter of letters) index = index * 26 + letter.charCodeAt(0) - 64;
  if (!index || index > 256) throw new Error('The workbook contains an unsupported column reference.');
  return index - 1;
}

function formatCodes(parts) {
  if (!Object.hasOwn(parts, 'xl/styles.xml')) return [];
  const styles = lookup(parts, 'xl/styles.xml').documentElement;
  const custom = new Map(children(children(styles, 'numFmts')[0], 'numFmt')
    .map(node => [node.getAttribute('numFmtId'), node.getAttribute('formatCode')]));
  return children(children(styles, 'cellXfs')[0], 'xf').map(node => {
    const id = node.getAttribute('numFmtId');
    return custom.get(id) ?? (Number(id) >= 14 && Number(id) <= 22 ? 'dd/mm/yyyy' : '');
  });
}

function decodeCell(node, strings, formats, date1904) {
  const type = node.getAttribute('t');
  const raw = children(node, 'v')[0]?.textContent ?? '';
  const formula = children(node, 'f')[0];
  const format = formats[Number(node.getAttribute('s'))] ?? '';
  if (formula) return { value: null, format, unsupported: true, original: '=' + formula.textContent };
  if (type === 'e' || type === 'b') return { value: null, format, unsupported: true, original: raw };
  if (type === 'inlineStr') {
    const value = flattenedText(children(node, 'is')[0]);
    return { value, format, original: value };
  }
  if (type === 's') {
    const value = strings[Number(raw)];
    if (value === undefined) throw new Error('The workbook refers to missing shared text.');
    return { value, format, original: value };
  }
  if (!raw || type === 'str' || type === 'd') return { value: raw, format, original: raw };
  const value = Number(raw);
  const original = Number.isFinite(value) && /(?:yy+|dd+)[\s/-]/iu.test(format) && value >= 0 && value < 3_000_000
    ? new Date(Math.round((value - (date1904 ? 24107 : 25569)) * 86400000)).toISOString().slice(0, 10)
    : raw;
  return { value, format, original };
}

export function* workbookRows(bytes) {
  const parts = unpack(bytes);
  const workbook = lookup(parts, 'xl/workbook.xml').documentElement;
  const rels = lookup(parts, 'xl/_rels/workbook.xml.rels');
  const strings = Object.hasOwn(parts, 'xl/sharedStrings.xml')
    ? children(lookup(parts, 'xl/sharedStrings.xml').documentElement, 'si').map(flattenedText) : [];
  const formats = formatCodes(parts);
  const date1904 = ['1', 'true'].includes(children(workbook, 'workbookPr')[0]?.getAttribute('date1904'));
  const targets = new Map();
  for (const link of rels.getElementsByTagNameNS(PACKAGE_NS, 'Relationship')) {
    if (link.getAttribute('TargetMode') === 'External' || !link.getAttribute('Type')?.endsWith('/worksheet')) continue;
    const resolved = new URL(link.getAttribute('Target'), 'https://invalid.test/xl/workbook.xml');
    if (resolved.origin !== 'https://invalid.test' || !/^\/xl\/worksheets\/[\w.-]+\.xml$/u.test(resolved.pathname)) continue;
    targets.set(link.getAttribute('Id'), resolved.pathname.slice(1));
  }
  let seen = 0;
  for (const sheet of children(children(workbook, 'sheets')[0], 'sheet')) {
    const target = targets.get(sheet.getAttributeNS(REL_NS, 'id'));
    if (!target) continue;
    const data = lookup(parts, target).documentElement;
    const sheetName = sheet.getAttribute('name') ?? 'Worksheet';
    for (const row of children(children(data, 'sheetData')[0], 'row')) {
      seen += 1;
      if (seen > MAX_ROWS) throw new Error('The workbook exceeds the supported 200,000-row limit.');
      const cells = [];
      for (const cell of children(row, 'c')) {
        cells[columnIndex(cell.getAttribute('r'))] = decodeCell(cell, strings, formats, date1904);
      }
      yield { sheet: sheetName, row: Number(row.getAttribute('r')) || seen, cells };
    }
  }
}

function escapeText(value) {
  return String(value ?? '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/gu, '')
    .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

function columnName(index) {
  let name = '';
  let number = index + 1;
  while (number) {
    number -= 1;
    name = String.fromCharCode(65 + number % 26) + name;
    number = Math.floor(number / 26);
  }
  return name;
}

export function writeWorkbook(sheets) {
  const contents = {};
  const links = [];
  const entries = [];
  const overrides = [];
  sheets.forEach(({ name, rows }, index) => {
    const number = index + 1;
    const target = `worksheets/sheet${number}.xml`;
    links.push(`<Relationship Id="rId${number}" Type="${REL_NS}/worksheet" Target="${target}"/>`);
    entries.push(`<sheet name="${escapeText(name)}" sheetId="${number}" r:id="rId${number}"/>`);
    overrides.push(`<Override PartName="/xl/${target}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`);
    const body = rows.map((row, rowIndex) => {
      const line = rowIndex + 1;
      const cells = row.map((value, col) => {
        const ref = columnName(col) + line;
        return `<c r="${ref}" t="inlineStr"><is><t xml:space="preserve">${escapeText(value)}</t></is></c>`;
      }).join('');
      return `<row r="${line}">${cells}</row>`;
    }).join('');
    contents['xl/' + target] = strToU8(`${XML_DECLARATION}<worksheet xmlns="${SHEET_NS}"><sheetData>${body}</sheetData></worksheet>`);
  });
  contents['[Content_Types].xml'] = strToU8(`${XML_DECLARATION}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>${overrides.join('')}</Types>`);
  contents['_rels/.rels'] = strToU8(`${XML_DECLARATION}<Relationships xmlns="${PACKAGE_NS}"><Relationship Id="rId1" Type="${REL_NS}/officeDocument" Target="xl/workbook.xml"/></Relationships>`);
  contents['xl/workbook.xml'] = strToU8(`${XML_DECLARATION}<workbook xmlns="${SHEET_NS}" xmlns:r="${REL_NS}"><sheets>${entries.join('')}</sheets></workbook>`);
  contents['xl/_rels/workbook.xml.rels'] = strToU8(`${XML_DECLARATION}<Relationships xmlns="${PACKAGE_NS}">${links.join('')}</Relationships>`);
  return zipSync(contents, { level: 1 });
}

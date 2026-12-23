import {
  MAX_FILE_BYTES, createRemovedReport, encodeXml, parseWorkbook, portalMetadata, readXml,
  reconcileXml, reviewIds, suggestCycle, todayInPuducherry,
} from './billing.js';

const el = id => document.getElementById(id);
const format = new Intl.NumberFormat('en-IN');
const state = {
  source: null, initial: null, active: null, xml: '', original: '', review: null,
  removed: [], total: 0, version: 0, busy: false,
};
el('upload-date').value = todayInPuducherry();

function status(id, message = '', error = false) {
  const node = el(id);
  node.textContent = message;
  node.classList.toggle('error', error);
}

function safeFilename(reference) {
  const clean = reference.replace(/[^a-z0-9_-]/giu, '-').slice(0, 80);
  return clean || 'portal-consumers';
}

function update() {
  const active = state.active;
  el('batch-name').textContent = active
    ? `${safeFilename(active.reference)}.xml · ${state.version ? 'Corrected version ' + state.version : 'Original'}`
    : 'A workbook or XML will appear here after processing.';
  el('total').textContent = active ? format.format(state.total) : '—';
  el('remaining').textContent = active ? format.format(active.records.length) : '—';
  el('removed').textContent = active ? format.format(state.removed.length) : '—';
  el('regenerate').disabled = state.busy || !state.source || state.version > 0;
  el('original').disabled = state.busy || !active;
  el('download-current').disabled = state.busy || !state.version;
  el('download-report').disabled = state.busy || !state.removed.length;
  el('review-button').disabled = state.busy || !active;
  el('workbook').disabled = state.busy;
  el('xml-file').disabled = state.busy;
  el('upload-date').disabled = state.busy || state.version > 0;
  el('cycle').disabled = state.busy || state.version > 0;
  el('apply').disabled = state.busy || !el('confirm').checked || !state.review?.positions.length;
}

function clearReview() {
  state.review = null;
  el('review').hidden = true;
  el('confirm').checked = false;
  update();
}

function startBatch(xml, parsed) {
  state.initial = parsed;
  state.active = parsed;
  state.original = xml;
  state.xml = xml;
  state.total = parsed.records.length;
  state.removed = [];
  state.version = 0;
  el('ids').value = '';
  status('download-status');
  status('review-status');
  clearReview();
}

function generate() {
  const metadata = portalMetadata(el('upload-date').value, el('cycle').value);
  const xml = encodeXml(state.source.records, metadata);
  startBatch(xml, readXml(xml));
  status('conversion-status',
    `${format.format(state.total)} consumers ready · ${format.format(state.source.filtered)} zero-import rows filtered.`);
}

async function run(statusId, action, workingMessage) {
  if (state.busy) return;
  state.busy = true;
  update();
  status(statusId, workingMessage);
  try {
    await action();
  } catch (error) {
    status(statusId, error.message || 'The file could not be processed.', true);
  } finally {
    state.busy = false;
    update();
  }
}

function selectedFile(event) {
  const input = event.target;
  const file = input.files?.[0];
  input.value = '';
  if (file && state.removed.length &&
      !window.confirm('Start a new batch? Download the current corrected XML and report first if you still need them.')) return;
  return file;
}

function download(bytes, name, mime) {
  const url = URL.createObjectURL(new Blob([bytes], { type: mime }));
  const a = document.createElement('a');
  a.download = name;
  a.href = url;
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

el('workbook').addEventListener('change', event => {
  const file = selectedFile(event);
  if (!file) return;
  run('conversion-status', async () => {
    if (!/\.xls[xm]$/iu.test(file.name) || !file.size || file.size > MAX_FILE_BYTES) {
      throw new Error('Choose a non-empty .xlsx or .xlsm workbook smaller than 32 MiB.');
    }
    const source = await parseWorkbook(await file.arrayBuffer());
    const cycle = suggestCycle(file.name, source.records);
    state.source = source;
    el('workbook-name').textContent = file.name;
    el('cycle').value = cycle;
    if (!cycle) {
      state.active = null;
      state.initial = null;
      state.original = '';
      state.xml = '';
      state.removed = [];
      state.version = 0;
      clearReview();
      status('conversion-status', 'Workbook loaded. Enter its billing cycle and click Generate XML.');
      return;
    }
    generate();
  }, 'Reading the workbook…');
});

el('regenerate').addEventListener('click', () => run('conversion-status', generate, 'Generating XML…'));

el('xml-file').addEventListener('change', event => {
  const file = selectedFile(event);
  if (!file) return;
  run('review-status', async () => {
    if (!/\.xml$/iu.test(file.name) || !file.size || file.size > MAX_FILE_BYTES) {
      throw new Error('Choose a non-empty portal XML smaller than 32 MiB.');
    }
    const text = await file.text();
    const parsed = readXml(text);
    state.source = null;
    el('workbook-name').textContent = 'Excel .xlsx or .xlsm';
    status('conversion-status');
    startBatch(text, parsed);
    status('review-status', `Loaded ${format.format(parsed.records.length)} records from the portal XML.`);
  }, 'Checking the portal XML…');
});

el('ids').addEventListener('input', () => {
  clearReview();
  status('review-status');
});
el('confirm').addEventListener('change', update);

el('review-button').addEventListener('click', () => {
  clearReview();
  try {
    if (!state.active) throw new Error('Generate or open a portal XML before reviewing IDs.');
    const review = reviewIds(el('ids').value, state.active.records);
    state.review = review;
    el('review-summary').textContent =
      `${format.format(review.positions.length)} records to remove · ${format.format(review.remaining)} will remain`;
    el('matched-list').textContent = review.matched.map(([id, count]) => `${id}  (${count})`).join('\n') || 'None';
    el('unmatched-list').textContent = review.unmatched.join('\n') || 'None';
    el('review').hidden = false;
    status('review-status', `${format.format(review.matched.length)} matched IDs · ${format.format(review.unmatched.length)} unmatched · ${format.format(review.duplicates)} duplicate entries ignored.`);
    update();
  } catch (error) {
    status('review-status', error.message, true);
  }
});

el('apply').addEventListener('click', () => {
  if (!el('confirm').checked || !state.review?.positions.length) return;
  run('review-status', () => {
    const result = reconcileXml(state.active, state.review);
    state.version += 1;
    const date = new Date().toISOString();
    for (const item of result.removed) {
      state.removed.push({ ...item, attempt: state.version, date, reference: state.active.reference });
    }
    state.active = result.remaining;
    state.xml = result.xml;
    el('ids').value = '';
    clearReview();
    status('review-status', `Removed ${format.format(result.removed.length)} record${result.removed.length === 1 ? '' : 's'}. Remaining records: ${format.format(result.remaining.records.length)}.`);
  }, 'Rebuilding the XML…');
});

el('original').addEventListener('click', () => {
  download(state.original, `${safeFilename(state.initial.reference)}.xml`, 'application/xml;charset=utf-8');
});

el('download-current').addEventListener('click', () => {
  download(state.xml, `${safeFilename(state.active.reference)}.xml`, 'application/xml;charset=utf-8');
});

el('download-report').addEventListener('click', () => {
  run('download-status', async () => {
    const bytes = await createRemovedReport(state.removed, state.source?.sources ?? new Map());
    download(bytes, `${safeFilename(state.active.reference)}-removed.xlsx`,
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    status('download-status', 'Removed records report ready.');
  }, 'Creating the Excel report…');
});

update();

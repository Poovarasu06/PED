import {
  MAX_FILE_BYTES, chooseRecords, createRemovedReport, encodeXml, needsApprovedIds, parseWorkbook,
  portalMetadata, readXml, reconcileXml, reviewIds, suggestCycle, todayInPuducherry,
} from './billing.js';

const el = id => document.getElementById(id);
const format = new Intl.NumberFormat('en-IN');
const state = { source: null, batches: new Map(), approved: new Map(), review: null, busy: false };
const kind = () => el('xml-format').value;
const current = () => state.batches.get(kind());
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
  const batch = current();
  const locked = state.busy || Boolean(batch?.version);
  el('batch-name').textContent = batch
    ? `${safeFilename(batch.active.reference)}.xml · ${batch.version ? 'Corrected version ' + batch.version : 'Original'}`
    : `No ${kind()} XML loaded.`;
  for (const [id, count] of [['total', batch?.initial.records.length],
    ['remaining', batch?.active.records.length], ['removed', batch?.removed.length]]) {
    el(id).textContent = count === undefined ? '—' : format.format(count);
  }
  el('period-field').hidden = kind() !== 'SR';
  el('approved-field').hidden = !state.source || !needsApprovedIds(state.source, kind());
  el('approved-format').textContent = kind();
  el('approved-ids').disabled = locked;
  el('regenerate').disabled = locked || !state.source;
  el('original').disabled = state.busy || !batch;
  el('download-current').disabled = state.busy || !batch?.version;
  el('download-report').disabled = state.busy || !batch?.removed.length;
  el('review-button').disabled = state.busy || !batch;
  el('workbook').disabled = state.busy;
  el('xml-file').disabled = state.busy;
  el('xml-format').disabled = state.busy;
  el('upload-date').disabled = locked;
  el('cycle').disabled = locked;
  el('reading-period').disabled = locked;
  el('apply').disabled = state.busy || !el('confirm').checked || !state.review?.positions.length ||
    (kind() === 'SR' && state.review.remaining === 0);
}

function clearReview() {
  state.review = null;
  el('review').hidden = true;
  el('confirm').checked = false;
  update();
}

function resetReview() {
  el('ids').value = '';
  status('download-status');
  status('review-status');
  clearReview();
}

function startBatch(xml, parsed, sources = new Map()) {
  state.batches.set(parsed.kind, {
    initial: parsed, active: parsed, original: xml, xml, sources, removed: [], version: 0,
  });
  resetReview();
}

function generate() {
  const selected = kind();
  const metadata = portalMetadata(el('upload-date').value, el('cycle').value, selected, el('reading-period').value);
  const records = chooseRecords(state.source, selected, state.approved.get(selected) ?? '');
  const xml = encodeXml(records, metadata);
  startBatch(xml, readXml(xml), state.source.sources);
  const filtered = state.source.filtered;
  const summary = `${format.format(records.length)} ${selected} records ready.`;
  status('conversion-status', filtered
    ? `${summary} ${format.format(filtered)} zero-import rows filtered.` : summary);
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

el('xml-format').addEventListener('change', () => {
  el('approved-ids').value = state.approved.get(kind()) ?? '';
  status('conversion-status');
  resetReview();
});

el('approved-ids').addEventListener('input', () => {
  state.approved.set(kind(), el('approved-ids').value);
});

el('workbook').addEventListener('change', event => {
  const file = selectedFile(event);
  if (!file) return;
  if (Array.from(state.batches.values()).some(batch => batch.removed.length) &&
      !window.confirm('Start a new workbook? Download any corrected XML files and reports you still need first.')) return;
  run('conversion-status', async () => {
    if (!/\.xls[xm]$/iu.test(file.name) || !file.size || file.size > MAX_FILE_BYTES) {
      throw new Error('Choose a non-empty .xlsx or .xlsm workbook smaller than 32 MiB.');
    }
    state.source = parseWorkbook(await file.arrayBuffer());
    state.batches.clear();
    state.approved.clear();
    el('approved-ids').value = '';
    el('reading-period').value = '';
    el('workbook-name').textContent = file.name;
    el('cycle').value = suggestCycle(file.name, state.source.records);
    resetReview();
    if (needsApprovedIds(state.source, kind())) {
      status('conversion-status', `Workbook loaded. Paste your approved ${kind()} IDs and click Generate XML.`);
    } else if (!el('cycle').value) {
      status('conversion-status', 'Workbook loaded. Enter its billing cycle and click Generate XML.');
    } else {
      generate();
    }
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
    if (state.batches.get(parsed.kind)?.removed.length &&
        !window.confirm(`Replace the current ${parsed.kind} batch? Download its results first if you still need them.`)) {
      status('review-status');
      return;
    }
    el('xml-format').value = parsed.kind;
    el('approved-ids').value = state.approved.get(kind()) ?? '';
    status('conversion-status');
    startBatch(text, parsed);
    status('review-status', `Loaded ${format.format(parsed.records.length)} records from the ${parsed.kind} XML.`);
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
    const batch = current();
    if (!batch) throw new Error('Generate or open a portal XML before reviewing IDs.');
    const review = reviewIds(el('ids').value, batch.active.records);
    state.review = review;
    el('review-summary').textContent =
      `${format.format(review.positions.length)} records to remove · ${format.format(review.remaining)} will remain`;
    el('matched-list').textContent = review.matched.map(([id, count]) => `${id}  (${count})`).join('\n') || 'None';
    el('unmatched-list').textContent = review.unmatched.join('\n') || 'None';
    el('review').hidden = false;
    if (kind() === 'SR' && !review.remaining) {
      status('review-status', 'The SR schema requires at least one reading. These exclusions would empty the file.', true);
    } else {
      status('review-status', `${format.format(review.matched.length)} matched IDs · ${format.format(review.unmatched.length)} unmatched · ${format.format(review.duplicates)} duplicate entries ignored.`);
    }
    update();
  } catch (error) {
    status('review-status', error.message, true);
  }
});

el('apply').addEventListener('click', () => {
  if (el('apply').disabled) return;
  run('review-status', () => {
    const batch = current();
    const result = reconcileXml(batch.active, state.review);
    batch.version += 1;
    const date = new Date().toISOString();
    for (const item of result.removed) {
      batch.removed.push({ ...item, attempt: batch.version, date, reference: batch.active.reference });
    }
    batch.active = result.remaining;
    batch.xml = result.xml;
    resetReview();
    status('review-status', `Removed ${format.format(result.removed.length)} record${result.removed.length === 1 ? '' : 's'}. Remaining records: ${format.format(result.remaining.records.length)}.`);
  }, 'Rebuilding the XML…');
});

el('original').addEventListener('click', () => {
  const batch = current();
  download(batch.original, `${safeFilename(batch.initial.reference)}.xml`, 'application/xml;charset=utf-8');
});

el('download-current').addEventListener('click', () => {
  const batch = current();
  download(batch.xml, `${safeFilename(batch.active.reference)}.xml`, 'application/xml;charset=utf-8');
});

el('download-report').addEventListener('click', () => {
  run('download-status', () => {
    const batch = current();
    const bytes = createRemovedReport(batch.removed, batch.sources, kind());
    download(bytes, `${safeFilename(batch.active.reference)}-removed.xlsx`,
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    status('download-status', 'Removed records report ready.');
  }, 'Creating the Excel report…');
});

update();

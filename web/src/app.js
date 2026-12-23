import {
  MAX_FILE_BYTES, createRemovedReport, csuMetadataForSr, encodeXml, parseWorkbook,
  portalMetadata, readXml, reconcileXml, reviewCsuUpdates, reviewIds, suggestCycle, todayInPuducherry,
} from './billing.js';

const el = id => document.getElementById(id);
const format = new Intl.NumberFormat('en-IN');
const state = { source: null, batch: null, updates: null, review: null, busy: false };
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
  const batch = state.batch;
  const locked = state.busy || Boolean(batch?.version);
  el('batch-name').textContent = batch
    ? `${safeFilename(batch.active.reference)}.xml · ${batch.version ? 'Corrected version ' + batch.version : 'Original'}`
    : 'No SR XML loaded.';
  for (const [id, count] of [['total', batch?.initial.records.length],
    ['remaining', batch?.active.records.length], ['removed', batch?.removed.length]]) {
    el(id).textContent = count === undefined ? '—' : format.format(count);
  }
  el('regenerate').disabled = locked || !state.source;
  el('original').disabled = state.busy || !batch;
  el('retry-sr').disabled = state.busy || !batch;
  el('review-updates').disabled = state.busy || !batch;
  el('download-csu').disabled = state.busy || !state.updates?.updates.length || Boolean(state.updates.unmatched.length);
  el('download-current').disabled = state.busy || !batch?.version;
  el('download-report').disabled = state.busy || !batch?.removed.length;
  el('review-button').disabled = state.busy || !batch;
  el('workbook').disabled = state.busy;
  el('xml-file').disabled = state.busy;
  el('upload-date').disabled = locked;
  el('cycle').disabled = locked;
  el('reading-period').disabled = locked;
  el('apply').disabled = state.busy || !el('confirm').checked || !state.review?.positions.length ||
    state.review.remaining === 0;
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

function resetUpdates() {
  state.updates = null;
  el('update-ids').value = '';
  el('updates-review').hidden = true;
  status('updates-status');
}

function startBatch(xml, parsed, sources = new Map()) {
  state.batch = { initial: parsed, active: parsed, original: xml, xml, sources, removed: [], version: 0 };
  resetUpdates();
  resetReview();
}

function generate() {
  const metadata = portalMetadata(el('upload-date').value, el('cycle').value, 'SR', el('reading-period').value);
  const { records, filtered } = state.source;
  const xml = encodeXml(records, metadata);
  startBatch(xml, readXml(xml), state.source.sources);
  const summary = `${format.format(records.length)} SR records ready.`;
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

function confirmNewBatch() {
  return !(state.batch?.removed.length || state.updates?.updates.length) ||
    window.confirm('Start a new SR batch? Download any current CSU, corrected SR and reports you still need first.');
}

el('workbook').addEventListener('change', event => {
  const file = selectedFile(event);
  if (!file) return;
  if (!confirmNewBatch()) return;
  run('conversion-status', async () => {
    if (!/\.xls[xm]$/iu.test(file.name) || !file.size || file.size > MAX_FILE_BYTES) {
      throw new Error('Choose a non-empty .xlsx or .xlsm workbook smaller than 32 MiB.');
    }
    state.source = parseWorkbook(await file.arrayBuffer());
    state.batch = null;
    resetUpdates();
    el('reading-period').value = '';
    el('workbook-name').textContent = file.name;
    el('cycle').value = suggestCycle(file.name, state.source.records);
    resetReview();
    if (!el('cycle').value) {
      status('conversion-status', 'Workbook loaded. Enter its cycle and reading period, then click Generate full SR.');
    } else {
      status('conversion-status', 'Workbook loaded. Set the reading month and year, then click Generate full SR.');
    }
  }, 'Reading the workbook…');
});

el('regenerate').addEventListener('click', () => {
  if (confirmNewBatch()) run('conversion-status', generate, 'Generating full SR…');
});

el('xml-file').addEventListener('change', event => {
  const file = selectedFile(event);
  if (!file || !confirmNewBatch()) return;
  run('conversion-status', async () => {
    if (!/\.xml$/iu.test(file.name) || !file.size || file.size > MAX_FILE_BYTES) {
      throw new Error('Choose a non-empty SR XML smaller than 32 MiB.');
    }
    const text = await file.text();
    const parsed = readXml(text);
    if (parsed.kind !== 'SR') throw new Error('Choose the full SR file from the billing tab.');
    state.source = null;
    el('workbook-name').textContent = 'Excel .xlsx or .xlsm';
    startBatch(text, parsed);
    status('conversion-status', `Loaded ${format.format(parsed.records.length)} records from the SR file.`);
  }, 'Checking the SR XML…');
});

el('update-ids').addEventListener('input', () => {
  state.updates = null;
  el('updates-review').hidden = true;
  status('updates-status');
  update();
});

el('review-updates').addEventListener('click', () => {
  state.updates = null;
  el('updates-review').hidden = true;
  run('updates-status', () => {
    const original = state.batch.initial;
    const review = reviewCsuUpdates(el('update-ids').value, original.records);
    const metadata = csuMetadataForSr(original);
    state.updates = { ...review, metadata };
    el('update-matches').textContent = review.updates.map(({ id }) => id).join('\n') || 'None';
    el('update-unmatched').textContent = review.unmatched.join('\n') || 'None';
    el('updates-review').hidden = false;
    if (review.unmatched.length) {
      status('updates-status', 'Check the IDs that are missing from the full SR before downloading CSU.', true);
    } else {
      status('updates-status', `${format.format(review.updates.length)} consumers ready for CSU. The full SR still has ${format.format(original.records.length)} readings.`);
    }
  }, 'Checking IDs against the full SR…');
});

el('download-csu').addEventListener('click', () => {
  run('updates-status', () => {
    const { updates, metadata } = state.updates;
    const xml = encodeXml(updates, metadata);
    download(xml, `${metadata.reference}.xml`, 'application/xml;charset=utf-8');
    status('updates-status', 'Upload the CSU in the consumer-update tab. After the update, resubmit the same full SR.');
  }, 'Preparing CSU…');
});

el('ids').addEventListener('input', () => {
  clearReview();
  status('review-status');
});
el('confirm').addEventListener('change', update);

el('review-button').addEventListener('click', () => {
  clearReview();
  try {
    const batch = state.batch;
    if (!batch) throw new Error('Generate or open an SR file before reviewing IDs.');
    const review = reviewIds(el('ids').value, batch.active.records);
    state.review = review;
    el('review-summary').textContent =
      `${format.format(review.positions.length)} records to remove · ${format.format(review.remaining)} will remain`;
    el('matched-list').textContent = review.matched.map(([id, count]) => `${id}  (${count})`).join('\n') || 'None';
    el('unmatched-list').textContent = review.unmatched.join('\n') || 'None';
    el('review').hidden = false;
    if (!review.remaining) {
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
    const batch = state.batch;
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

function downloadOriginalSr() {
  const batch = state.batch;
  download(batch.original, `${safeFilename(batch.initial.reference)}.xml`, 'application/xml;charset=utf-8');
}

el('original').addEventListener('click', downloadOriginalSr);
el('retry-sr').addEventListener('click', downloadOriginalSr);

el('download-current').addEventListener('click', () => {
  const batch = state.batch;
  download(batch.xml, `${safeFilename(batch.active.reference)}.xml`, 'application/xml;charset=utf-8');
});

el('download-report').addEventListener('click', () => {
  run('download-status', () => {
    const batch = state.batch;
    const bytes = createRemovedReport(batch.removed, batch.sources, 'SR');
    download(bytes, `${safeFilename(batch.active.reference)}-removed.xlsx`,
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
    status('download-status', 'Removed records report ready.');
  }, 'Creating the Excel report…');
});

update();

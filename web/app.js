// Search front end. All data is text from government documents: it only ever goes in through textContent.
import { isInEffect, matchCounties, narrowRows } from './filters.js';
import { fringeText, money, rateText, totalText } from './format.js';
import { expandRecords, toCsv, toJsonLines } from './records.js';

const RESULT_CAP = 200;
const ROW_CHUNK = 100;
const LOCATION_INLINE = 4;
const VERIFICATION = {
  validated: 'Flat-layout document parsed with no flags.',
  parsed: 'Parsed but not independently checked.',
  reviewed: 'Legacy document checked against its source by review.',
};

const MODEL_REPO = 'https://github.com/grey-flannel/usdol-wage-determination-model';
const TITLE = document.title;

const $ = (id) => document.getElementById(id);
const fields = { s: $('state'), c: $('county'), t: $('type'), on: $('date'), k: $('classification'), d: $('decision') };
const historyBox = $('history');

const indexes = {};      // 'active' | 'all' -> prepared index
const documents = {};    // file -> document
let current = null;      // prepared index in use
let openKey = null;
let showAllRows = false;
let wantedState = '';   // the URL's state, kept until the select has its options

function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (name === 'text') node.textContent = value;
    else if (name === 'class') node.className = value;
    else if (name === 'on') for (const [event, handler] of Object.entries(value)) node.addEventListener(event, handler);
    else node.setAttribute(name, value);
  }
  for (const child of children) if (child != null) node.append(child);
  return node;
}

function link(text, href) {
  return el('a', { href, text, rel: 'noopener' });
}

function samUrl(key) {
  const [decision, modification] = key.split('.');
  return `https://sam.gov/wage-determination/${decision}/${modification}`;
}

function setStatus(text, isError) {
  const status = $('status');
  status.textContent = text;
  status.hidden = !text;
  status.classList.toggle('error', !!isError);
}

async function fetchJson(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const error = new Error(`${path}: ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

// ---- Index ----

function prepare(raw) {
  const lower = (list) => list.map((value) => value.toLowerCase());
  const index = { raw, counties: lower(raw.counties), classifications: lower(raw.classifications) };
  index.docs = raw.documents.map((doc) => {
    const parts = /^(.*)\.(\d+)$/.exec(doc.key) || [null, doc.key, '0'];
    return { ...doc, lowerKey: doc.key.toLowerCase(), decision: parts[1], mod: Number(parts[2]) };
  });
  index.docs.sort((a, b) => (a.decision < b.decision ? -1 : a.decision > b.decision ? 1 : b.mod - a.mod));
  index.states = [...new Set(index.docs.map((doc) => doc.state))].sort();
  index.countiesByState = {};
  for (const doc of index.docs) {
    const set = (index.countiesByState[doc.state] ||= new Set());
    for (const position of doc.counties || []) set.add(position);
  }
  return index;
}

async function loadIndex(name) {
  if (!indexes[name]) indexes[name] = prepare(await fetchJson(`data/${name}.json`));
  return indexes[name];
}

function inNameOrder(states) {
  return [...states].sort((a, b) => stateName(a).localeCompare(stateName(b)));
}

function stateName(state) {
  return current.raw.states?.[state] || state;
}

// ---- Query state and URL ----

function readForm() {
  return { s: fields.s.value || wantedState, c: fields.c.value.trim(), t: fields.t.value, on: fields.on.value,
    k: fields.k.value.trim(), d: fields.d.value.trim(), h: historyBox.checked };
}

function buildUrl() {
  const params = new URLSearchParams();
  const query = readForm();
  for (const name of ['s', 'c', 't', 'on', 'k', 'd']) if (query[name]) params.set(name, query[name]);
  if (query.h) params.set('h', '1');
  if (openKey) params.set('doc', openKey);
  if (openKey && showAllRows) params.set('all', '1');
  const text = params.toString();
  return location.pathname + (text ? `?${text}` : '');
}

function syncUrl(push) {
  const url = buildUrl();
  if (url === location.pathname + location.search) return;
  history[push ? 'pushState' : 'replaceState'](null, '', url);
}

function applyUrl() {
  const params = new URLSearchParams(location.search);
  wantedState = params.get('s') || '';
  fields.s.value = wantedState;
  fields.c.value = params.get('c') || '';
  fields.t.value = params.get('t') || '';
  fields.on.value = params.get('on') || '';
  fields.k.value = params.get('k') || '';
  fields.d.value = params.get('d') || '';
  historyBox.checked = params.get('h') === '1';
  openKey = params.get('doc');
  showAllRows = params.get('all') === '1';
}

// ---- Search ----

function words(text) {
  return text.toLowerCase().split(/\s+/).filter(Boolean);
}

function search(index, query) {
  const counties = matchCounties(countyNames(index, query.s), query.c);
  const countyOk = counties ? index.counties.map((name) => counties.has(name)) : null;
  const terms = words(query.k);
  let classificationOk = null;
  if (terms.length) classificationOk = index.classifications.map((name) => terms.every((term) => name.includes(term)));
  const decision = query.d.toLowerCase();
  const results = [];
  for (const doc of index.docs) {
    if (query.s && doc.state !== query.s) continue;
    if (decision && !doc.lowerKey.startsWith(decision)) continue;
    if (query.on && !isInEffect(doc, query.on)) continue;
    let matched = 0;
    if (countyOk || classificationOk || query.t) {
      if (!doc.records) continue;
      if (query.t && !doc.types.includes(query.t)) continue;
      if (countyOk && !doc.counties.some((position) => countyOk[position])) continue;
      if (classificationOk) {
        matched = doc.classifications.reduce((total, position) => total + (classificationOk[position] ? 1 : 0), 0);
        if (!matched) continue;
      }
    }
    results.push({ doc, matched });
  }
  return results;
}

function cell(text, className) {
  return el('td', { text: text ?? '', class: className || '' });
}

function verificationNode(level) {
  return level ? el('span', { class: 'badge', title: VERIFICATION[level] || level, text: level }) : '';
}

function renderResults(results, query) {
  const body = $('result-table').tBodies[0];
  body.replaceChildren();
  const showMatches = !!words(query.k).length;
  $('match-head').hidden = !showMatches;
  for (const { doc, matched } of results.slice(0, RESULT_CAP)) {
    const row = el('tr', { class: doc.active ? '' : 'superseded' });
    row.append(el('td', {}, documentLink(doc.key)), cell(doc.state), cell(doc.published, 'nowrap'));
    if (doc.records) {
      row.append(cell(doc.end || (doc.active ? 'current' : 'unknown'), 'nowrap'), el('td', {}, verificationNode(doc.verification)),
        cell((doc.types || []).join(', ')), cell(doc.records.toLocaleString(), 'num'));
    } else {
      const text = doc.outcome === 'failed' ? 'Could not be parsed' : 'Not available from SAM.gov';
      row.append(el('td', { colspan: '4' }, `${text}; `, link('view on SAM.gov', samUrl(doc.key))));
    }
    if (showMatches) row.append(cell(String(matched)));
    body.append(row);
  }
  const total = results.length;
  $('count').textContent = `${total.toLocaleString()} ${total === 1 ? 'modification' : 'modifications'}`;
  $('more').textContent = total > RESULT_CAP ? `${(total - RESULT_CAP).toLocaleString()} more not shown. Narrow the search to see them.` : '';
  $('result-table').hidden = total === 0;
}

let searchToken = 0;
async function runSearch() {
  const token = ++searchToken;
  const query = readForm();
  let index;
  try {
    const name = query.h || query.on ? 'all' : 'active';
    if (name === 'all' && !indexes.all) setStatus('Loading all modifications...');
    index = await loadIndex(name);
  } catch (error) {
    setStatus(`Could not load the index: ${error.message}`, true);
    return;
  }
  if (token !== searchToken) return;
  setStatus('');
  if (index !== current) {
    current = index;
    fillStates();
  }
  fillCounties();
  $('results').hidden = !!openKey;
  historyBox.disabled = !!query.on;
  const results = search(index, query);
  renderResults(results, query);
  renderDownloads(query);
  await renderRates(results, query, token);
}

function fillStates() {
  const selected = fields.s.value || wantedState;
  fields.s.replaceChildren(el('option', { value: '', text: 'Any' }),
    ...inNameOrder(current.states).map((state) => el('option', { value: state, text: stateName(state) })));
  fields.s.value = current.states.includes(selected) ? selected : '';
  wantedState = '';
}

let countyState = null;
let countyIndex = null;
// The counties of a state, or of them all, in lowercase
function countyNames(index, state) {
  return state ? [...(index.countiesByState[state] || [])].map((position) => index.counties[position]) : index.counties;
}

function fillCounties() {
  const state = fields.s.value;
  if (state === countyState && current === countyIndex) return;
  countyState = state;
  countyIndex = current;
  const positions = state ? [...(current.countiesByState[state] || [])] : current.raw.counties.map((_, i) => i);
  const names = positions.map((position) => current.raw.counties[position]).sort();
  $('county-list').replaceChildren(...names.map((name) => el('option', { value: name })));
}

let timer = null;
function onInput() {
  clearTimeout(timer);
  timer = setTimeout(() => {
    closeDocument(false);
    syncUrl(false);
    runSearch();
  }, 200);
}

// ---- Document view ----

// Codes from 510 up are the independent cities of Maryland, Missouri and Virginia, some of which share a county's name
function isIndependentCity(location) {
  return ['MD', 'MO', 'VA'].includes(location.state) && Number((location.county_fips || '').slice(2)) >= 510;
}

function locationLabel(location) {
  let text = location.county;
  if (isIndependentCity(location)) text += ' (independent city)';
  if (location.area) text += ` (${location.area})`;
  if (location.zone) {
    const zone = location.zone;
    text += ` (${zone.radius_min ?? 0}-${zone.radius_max ?? ''} miles from ${zone.center.latitude}, ${zone.center.longitude})`;
  }
  return text;
}

function whereNode(row) {
  const wrap = el('div', { class: 'where' });
  for (const scope of row.scopes) {
    const places = scope.locations;
    const types = (scope.construction_types || []).join(', ');
    const fill = (list) => list.append(...places.map((place) => el('li', { text: locationLabel(place) })));
    const block = el('div');
    if (places.length <= LOCATION_INLINE) {
      block.append(`${types}: ${places.map(locationLabel).join('; ')}`);
    } else {
      const details = el('details', {}, el('summary', { text: `${types}: ${places.length.toLocaleString()} locations` }));
      const list = el('ul');
      details.addEventListener('toggle', () => { if (details.open && !list.firstChild) fill(list); });
      details.append(list);
      block.append(details);
    }
    wrap.append(block);
  }
  return wrap;
}

function detailsNode(row) {
  const items = [];
  const holidays = row.wage && row.wage.fringe && row.wage.fringe.holidays;
  if (holidays && holidays.length) items.push(el('div', {}, el('strong', { text: 'Paid holidays: ' }), holidays.join(', ')));
  if (row.job.subclassification) items.push(el('div', {}, el('strong', { text: 'Subclassification: ' }), row.job.subclassification));
  if (row.survey_date) items.push(el('div', {}, el('strong', { text: 'Survey date: ' }), row.survey_date));
  if (row.source_lines) items.push(el('div', {}, el('strong', { text: 'Source lines: ' }), row.source_lines.join('-')));
  if (row.notes) items.push(el('div', { class: 'notes', text: row.notes }));
  if (!items.length) return '';
  const details = el('details', {}, el('summary', { text: 'Details' }));
  details.append(...items);
  return details;
}

const TOTAL_NOTE = 'Total is the hourly rate plus fringe, and names any fringe it leaves out.';

// A row's cells, with its decision when the table mixes them
function rowNode(row, key) {
  const source = key ? el('td', { class: 'nowrap' }, documentLink(key), el('div', { class: 'where', text: row.rate_identifier || '' }))
    : cell(row.rate_identifier || '');
  return el('tr', {},
    cell(row.job.classification), source, cell(rateText(row.wage), 'nowrap'), cell(fringeText(row.wage)),
    cell(totalText(row.wage)), el('td', {}, whereNode(row)), el('td', {}, detailsNode(row)));
}

function documentLink(key) {
  return el('a', { href: `?doc=${encodeURIComponent(key)}`, text: key, on: { click: (event) => {
    event.preventDefault();
    openDocument(key, true);
  } } });
}

// A table of rows, given as [row, key], a chunk at a time
function rowsTable(source, rows) {
  const body = el('tbody');
  const names = ['Classification', source, 'Rate', 'Fringe', 'Total', 'Applies to', 'More'];
  const table = el('table', {}, el('thead', {}, el('tr', {}, ...names.map((name) => el('th', { text: name })))), body);
  const more = el('button', { type: 'button' });
  let shown = 0;
  const showMore = () => {
    body.append(...rows.slice(shown, shown + ROW_CHUNK).map(([row, key]) => rowNode(row, key)));
    shown = Math.min(rows.length, shown + ROW_CHUNK);
    more.hidden = shown >= rows.length;
    more.textContent = `Show ${Math.min(ROW_CHUNK, rows.length - shown)} more rows (${(rows.length - shown).toLocaleString()} left)`;
  };
  more.addEventListener('click', showMore);
  showMore();
  return [el('div', { class: 'scroll' }, table), more];
}

// ---- Rates of one county ----

// The rates of the decisions found, once the search names one county: the active ones, or those in effect on the date
async function renderRates(results, query, token) {
  const root = $('rates');
  const counties = query.s ? matchCounties(countyNames(current, query.s), query.c) : null;
  root.hidden = !!openKey || counties?.size !== 1;
  root.replaceChildren();
  if (root.hidden) return;
  const found = results.map(({ doc }) => doc).filter((doc) => doc.file && (query.on || doc.active));
  root.append(el('p', { class: 'muted', text: 'Loading rates...' }));
  let loaded;
  try {
    loaded = await Promise.all(found.map((doc) => loadDocument(doc.key)));
  } catch (error) {
    if (token === searchToken) root.replaceChildren(el('p', { class: 'error', text: `Could not load the rates: ${error.message}` }));
    return;
  }
  if (token !== searchToken) return;
  const filter = { counties, type: query.t, terms: words(query.k) };
  const parts = loaded.map(({ doc }) => ({ ...doc, rows: narrowRows(doc.rows, filter) }));
  const rows = parts.flatMap((doc) => doc.rows.map((row) => [row, doc.key]));
  const [county] = current.raw.counties.filter((name) => counties.has(name.toLowerCase()));
  const title = `Rates for ${county}, ${stateName(query.s)}${query.on ? ` on ${query.on}` : ''}`;
  root.replaceChildren(el('h2', { text: title }));
  if (query.on) root.append(el('p', { text: 'These were the latest rates published by that date. The modification that applies to a contract is the one it incorporates.' }));
  if (!rows.length) {
    const first = current.docs.reduce((date, doc) => (doc.published && doc.published < date ? doc.published : date), '9999');
    root.append(el('p', { text: query.on && query.on < first ? `The earliest modification here was published ${first}.` : 'No rates match.' }));
    return;
  }
  const restricted = parts.filter((doc) => doc.rows.length && doc.restrictions);
  if (restricted.length) {
    root.append(el('p', { text: 'Some of these decisions cover only certain work or places:' }),
      el('ul', {}, ...restricted.map((doc) => el('li', {}, documentLink(doc.key), `: ${doc.restrictions}`))));
  }
  const name = ['rates', query.s, county, query.t, query.on].filter(Boolean).join('-').replace(/[^\w-]+/g, '-');
  root.append(el('p', { class: 'muted', text: TOTAL_NOTE }),
    el('div', { class: 'toolbar' }, el('span', { class: 'muted', text: `${rows.length.toLocaleString()} ${rows.length === 1 ? 'rate' : 'rates'}` }),
      ...downloadButtons(name, 'these rates', () => parts.flatMap(expandRecords))),
    ...rowsTable('Decision', rows));
}

// ---- Downloads ----

function sizeText(bytes) {
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1e3))} KB`;
}

function stateDownloads(state) {
  const files = current.raw.downloads[state];
  const parts = [['jsonl.gz', 'JSON Lines'], ['parquet', 'Parquet']].filter(([suffix]) => files[suffix])
    .map(([suffix, name]) => el('a', { href: `downloads/${files[suffix].file}`, download: `${state}.${suffix}`,
      text: `${name} (${sizeText(files[suffix].size)})` }));
  return parts.flatMap((part, i) => (i ? [' · ', part] : [part]));
}

function renderDownloads(query) {
  const downloads = (current && current.raw.downloads) || {};
  const states = inNameOrder(Object.keys(downloads));
  const chosen = $('state-downloads');
  chosen.replaceChildren();
  if (query.s && downloads[query.s]) chosen.append(`Every ${stateName(query.s)} record: `, ...stateDownloads(query.s));
  chosen.hidden = !chosen.firstChild;
  $('bulk-list').replaceChildren(...states.map((state) => el('li', {}, `${stateName(state)}: `, ...stateDownloads(state))));
}

function saveFile(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const anchor = el('a', { href: url, download: name });
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

function downloadButtons(name, label, getRecords) {
  return [['CSV', 'csv', toCsv, 'text/csv'], ['JSON Lines', 'jsonl', toJsonLines, 'application/x-ndjson']]
    .map(([format, suffix, write, type]) => el('button', { type: 'button', text: `Download ${label} (${format})`,
      on: { click: () => saveFile(`${name}.${suffix}`, write(getRecords()), type) } }));
}

function definition(list, name, value) {
  if (value == null || value === '') return;
  list.append(el('dt', { text: name }), el('dd', {}, value));
}

function renderDocument(doc, summary) {
  const root = $('document');
  const query = readForm();
  const filter = { counties: matchCounties(countyNames(current, summary.state), query.c), type: query.t, terms: words(query.k) };
  const filtering = !!(filter.counties || filter.type || filter.terms.length);

  const back = el('button', { type: 'button', text: 'Back to results', on: { click: () => closeDocument(true) } });
  const head = el('div', { class: 'head' }, back, el('h2', { text: doc.key }),
    link('View on SAM.gov', `https://sam.gov/wage-determination/${doc.decision_number}/${doc.modification_number}`));
  const list = el('dl', { class: 'fields' });
  definition(list, 'Decision', doc.decision_number);
  definition(list, 'Modification', String(doc.modification_number));
  definition(list, 'State', doc.state);
  definition(list, 'Published', doc.publication_date);
  const effective = doc.effective || {};
  const ended = effective.end_date && effective.end_date !== '9999-12-31' ? effective.end_date : null;
  definition(list, 'Effective', `${effective.start_date || ''} to ${ended || 'current'}${doc.active ? '' : ' (superseded)'}`);
  if (summary && summary.types) definition(list, 'Construction types', summary.types.join(', '));
  definition(list, 'Verification', doc.verification && `${doc.verification}: ${VERIFICATION[doc.verification] || ''}`);
  definition(list, 'Restrictions', doc.restrictions);
  if (doc.minimum_wages && doc.minimum_wages.length) {
    const minimums = el('ul', { class: 'chips' }, ...doc.minimum_wages.map((wage) => {
      const range = wage.effective ? `${wage.effective.start_date} to ${wage.effective.end_date && wage.effective.end_date !== '9999-12-31' ? wage.effective.end_date : 'open'}` : '';
      return el('li', { text: `${wage.order}: ${money(wage.rate)} per hour, ${range}` });
    }));
    definition(list, 'Minimum wages', minimums);
  }

  const narrow = filtering && !showAllRows;
  const rows = narrow ? narrowRows(doc.rows, filter) : doc.rows;
  const toolbar = el('div', { class: 'toolbar' });
  if (filtering) {
    const toggle = el('label', { class: 'check' });
    const box = el('input', { type: 'checkbox' });
    box.checked = showAllRows;
    box.addEventListener('change', () => { showAllRows = box.checked; syncUrl(false); renderDocument(doc, summary); });
    toggle.append(box, `Show all ${doc.rows.length.toLocaleString()} rows`);
    toolbar.append(toggle);
  }
  toolbar.append(el('span', { class: 'muted', text: `${rows.length.toLocaleString()} of ${doc.rows.length.toLocaleString()} rows shown` }));
  toolbar.append(...downloadButtons(`${doc.key}${narrow ? '-filtered' : ''}`, narrow ? 'shown rows' : 'all records',
    () => expandRecords({ ...doc, rows })));
  root.replaceChildren(head, list, ...changesNodes(doc), toolbar, el('p', { class: 'muted', text: TOTAL_NOTE }),
    ...rowsTable('Identifier', rows.map((row) => [row])));
}

// What the modification changed, in the words tools/website_pages.py uses for the same thing
function changesNodes(doc) {
  const { changes } = doc;
  if (!changes) return [];
  const [decision, modification] = changes.previous.split('.');
  const previous = documentLink(changes.previous);
  if (decision === doc.decision_number) previous.textContent = `modification ${modification}`;
  const heading = el('h3', {}, 'Changes since ', previous);
  if (!changes.repriced) return [heading, el('p', { text: 'Not compared, because SAM.gov changed the document layout in between.' })];
  const kinds = ['repriced', 'added', 'removed'].filter((kind) => changes[kind].length);
  if (!kinds.length) return [heading, el('p', { text: 'No job, rate or fringe changed.' })];
  const count = (kind) => `${changes[kind].length.toLocaleString()} ${changes[kind].length === 1 ? 'job' : 'jobs'} ${kind}`;
  const rows = kinds.flatMap((kind) => changes[kind].map((change) => el('tr', {},
    cell(kind[0].toUpperCase() + kind.slice(1)), cell(change.job), cell(change.rate_identifier),
    cell((change.before || []).join(', ')), cell((change.after || []).join(', ')))));
  const names = ['Change', 'Classification', 'Identifier', 'Before', 'After'];
  return [heading, el('details', {}, el('summary', { text: kinds.map(count).join(', ') }),
    el('p', { text: 'A job SAM.gov reworded can show as removed and added.' }),
    el('div', { class: 'scroll' }, el('table', {},
      el('thead', {}, el('tr', {}, ...names.map((name) => el('th', { text: name })))), el('tbody', {}, ...rows))))];
}

// A modification's document and its index entry, loading the index of every modification when the current one lacks it
async function loadDocument(key) {
  const find = () => current && current.docs.find((doc) => doc.key === key);
  let summary = find();
  if (!summary && !indexes.all) {
    historyBox.checked = true;
    current = await loadIndex('all');
    summary = find();
  }
  if (!summary) throw new Error(`${key} is not in the index`);
  if (!summary.file) return { summary };
  if (!documents[summary.file]) {
    try {
      documents[summary.file] = await fetchJson(`data/documents/${summary.file}`);
    } catch (error) {
      if (error.status !== 404) throw error;
      // A deploy can remove a file the cached index still names: refetch the index once and retry
      const name = current === indexes.all ? 'all' : 'active';
      indexes[name] = prepare(await fetchJson(`data/${name}.json`, { cache: 'no-store' }));
      current = indexes[name];
      renderFooter(current.raw);
      summary = find();
      if (!summary || !summary.file) throw new Error(`${key} is no longer in the index`);
      documents[summary.file] = await fetchJson(`data/documents/${summary.file}`);
    }
  }
  return { summary, doc: documents[summary.file] };
}

async function openDocument(key, push) {
  openKey = key;
  document.title = `${key} | ${TITLE}`;
  showAllRows = push ? false : showAllRows;
  $('results').hidden = true;
  $('rates').hidden = true;
  const root = $('document');
  root.hidden = false;
  root.replaceChildren(el('p', { text: `Loading ${key}...` }));
  syncUrl(push);
  try {
    const { summary, doc } = await loadDocument(key);
    if (openKey !== key) return;
    if (!doc) {
      root.replaceChildren(el('p', {}, `${key} has no records here. `, link('View on SAM.gov', samUrl(key))));
      return;
    }
    renderDocument(doc, summary);
  } catch (error) {
    root.replaceChildren(el('p', { class: 'error', text: `Could not load ${key}: ${error.message}` }));
  }
}

function closeDocument(push) {
  if (!openKey) return;
  openKey = null;
  document.title = TITLE;
  showAllRows = false;
  $('document').hidden = true;
  $('document').replaceChildren();
  syncUrl(push);
  runSearch();
}

// ---- Footer and startup ----

function renderFooter(raw) {
  $('index-info').replaceChildren(`Index generated ${raw.generated}. `,
    link(`Model version ${raw.model_version}`, MODEL_REPO), '.');
}

async function route() {
  applyUrl();
  closeTimerReset();
  await runSearch();
  if (current) renderFooter(current.raw);
  if (openKey) await openDocument(openKey, false);
  else { document.title = TITLE; $('document').hidden = true; $('document').replaceChildren(); }
}

function closeTimerReset() { clearTimeout(timer); }

for (const input of [fields.c, fields.k, fields.d]) input.addEventListener('input', onInput);
for (const input of [fields.s, fields.t, fields.on]) input.addEventListener('change', onInput);
historyBox.addEventListener('change', onInput);
$('search').addEventListener('submit', (event) => event.preventDefault());
window.addEventListener('popstate', route);
route();

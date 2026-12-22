// Search front end. All data is text from government documents: it only ever goes in through textContent.
import { expandRecords, toCsv, toJsonLines } from './records.js';

const RESULT_CAP = 200;
const ROW_CHUNK = 100;
const LOCATION_INLINE = 4;
const REPO = 'https://github.com/grey-flannel/usdol-wage-determination-data';
const VERIFICATION = {
  validated: 'Flat-layout document parsed with no flags.',
  parsed: 'Parsed but not independently checked.',
  reviewed: 'Legacy document checked against its source by review.',
};

const $ = (id) => document.getElementById(id);
const fields = { s: $('state'), c: $('county'), k: $('classification'), d: $('decision') };
const historyBox = $('history');

const indexes = {};      // 'active' | 'all' -> prepared index
const documents = {};    // file -> document
let current = null;      // prepared index in use
let openKey = null;
let showAllRows = false;
let renderToken = 0;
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

// ---- Query state and URL ----

function readForm() {
  return { s: fields.s.value || wantedState, c: fields.c.value.trim(), k: fields.k.value.trim(), d: fields.d.value.trim(), h: historyBox.checked };
}

function buildUrl() {
  const params = new URLSearchParams();
  const query = readForm();
  for (const name of ['s', 'c', 'k', 'd']) if (query[name]) params.set(name, query[name]);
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
  const county = query.c.toLowerCase();
  const countyOk = county ? index.counties.map((name) => name.startsWith(county)) : null;
  const terms = words(query.k);
  let classificationOk = null;
  if (terms.length) classificationOk = index.classifications.map((name) => terms.every((term) => name.includes(term)));
  const decision = query.d.toLowerCase();
  const results = [];
  for (const doc of index.docs) {
    if (query.s && doc.state !== query.s) continue;
    if (decision && !doc.lowerKey.startsWith(decision)) continue;
    let matched = 0;
    if (countyOk || classificationOk) {
      if (!doc.records) continue;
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
    const open = el('a', { href: `?doc=${encodeURIComponent(doc.key)}`, text: doc.key, on: { click: (event) => {
      event.preventDefault();
      openDocument(doc.key, true);
    } } });
    row.append(el('td', {}, open), cell(doc.state), cell(doc.published, 'nowrap'));
    if (doc.records) {
      row.append(cell(doc.end || 'current', 'nowrap'), el('td', {}, verificationNode(doc.verification)),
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
    if (query.h && !indexes.all) setStatus('Loading all modifications...');
    index = await loadIndex(query.h ? 'all' : 'active');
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
  $('results').hidden = false;
  renderResults(search(index, query), query);
  renderDownloads(query);
}

function fillStates() {
  const selected = fields.s.value || wantedState;
  fields.s.replaceChildren(el('option', { value: '', text: 'Any' }),
    ...current.states.map((state) => el('option', { value: state, text: state })));
  fields.s.value = current.states.includes(selected) ? selected : '';
  wantedState = '';
}

let countyState = null;
let countyIndex = null;
function fillCounties() {
  const state = fields.s.value;
  if (state === countyState && current === countyIndex) return;
  countyState = state;
  countyIndex = current;
  const positions = state ? [...(current.countiesByState[state] || [])] : current.raw.counties.map((_, i) => i);
  const names = [...new Set(positions.map((position) => current.raw.counties[position]))].sort();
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

function money(value) {
  const number = Number(value);
  return Number.isFinite(number) ? `$${number.toFixed(2)}` : String(value);
}

function rateText(wage) {
  if (!wage) return '';
  return money(wage.rate) + (wage.unit && wage.unit !== 'hour' ? ` / ${wage.unit}` : '');
}

function percentText(fraction) {
  return `${+(Number(fraction) * 100).toFixed(4)}%`;
}

// Months of service as whole years where they are, like '6 months to 5 years', 'under 5 years' and '5 years or more'
function serviceText(tier) {
  const min = tier.service_months_min;
  const max = tier.service_months_max;
  const count = (months) => (months % 12 ? months : months / 12);
  const unit = (months) => (months % 12 ? 'month' : 'year');
  const span = (months) => `${count(months)} ${unit(months)}${count(months) === 1 ? '' : 's'}`;
  if (max == null) return min ? `${span(min)} or more` : 'any service';
  if (!min) return `under ${span(max)}`;
  return unit(min) === unit(max) ? `${count(min)} to ${span(max)}` : `${span(min)} to ${span(max)}`;
}

function vacationText(tiers) {
  const benefit = (tier) => {
    if (tier.percentage != null) return percentText(tier.percentage);
    if (tier.fixed != null) return money(tier.fixed);
    return ['weeks', 'days'].filter((unit) => tier[unit] != null)
      .map((unit) => `${tier[unit]} ${tier[unit] === 1 ? unit.slice(0, -1) : unit}`).join(' ');
  };
  return `vacation: ${tiers.map((tier) => `${benefit(tier)} (${serviceText(tier)})`).join(', ')}`;
}

function fringeText(wage) {
  const fringe = wage && wage.fringe;
  if (!fringe) return '';
  const parts = [];
  if (fringe.fixed != null) parts.push(money(fringe.fixed));
  if (fringe.percentage != null) parts.push(percentText(fringe.percentage));
  for (const periodic of fringe.periodic || []) parts.push(`${money(periodic.amount)} / ${periodic.period}`);
  if (fringe.vacation) parts.push(vacationText(fringe.vacation));
  return parts.join(' + ');
}

function locationLabel(location) {
  let text = location.county;
  if (location.area) text += ` (${location.area})`;
  if (location.zone) {
    const zone = location.zone;
    text += ` (${zone.radius_min ?? 0}-${zone.radius_max ?? ''} miles from ${zone.center.latitude}, ${zone.center.longitude})`;
  }
  return text;
}

function whereNode(row, countyFilter) {
  const wrap = el('div', { class: 'where' });
  for (const scope of row.scopes) {
    const places = countyFilter ? scope.locations.filter((place) => place.county.toLowerCase().startsWith(countyFilter)) : scope.locations;
    if (!places.length) continue;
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

function rowNode(row, countyFilter) {
  const job = row.job.classification;
  return el('tr', {},
    cell(job), cell(row.rate_identifier || ''), cell(rateText(row.wage), 'nowrap'), cell(fringeText(row.wage)),
    el('td', {}, whereNode(row, countyFilter)), el('td', {}, detailsNode(row)));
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
  const states = Object.keys(downloads).sort();
  const chosen = $('state-downloads');
  chosen.replaceChildren();
  if (query.s && downloads[query.s]) chosen.append(`Every ${query.s} record: `, ...stateDownloads(query.s));
  chosen.hidden = !chosen.firstChild;
  $('bulk-list').replaceChildren(...states.map((state) => el('li', {}, `${state}: `, ...stateDownloads(state))));
}

function saveFile(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const anchor = el('a', { href: url, download: name });
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

// The records of the rows shown, and with a county filter only those in the matching counties
function shownRecords(doc, rows, countyFilter) {
  const matches = (place) => place.county.toLowerCase().startsWith(countyFilter);
  const filtered = countyFilter ? rows.map((row) => ({ ...row, scopes: row.scopes.map((scope) => (
    { ...scope, locations: scope.locations.filter(matches) })) })) : rows;
  return expandRecords({ ...doc, rows: filtered });
}

function downloadButtons(doc, rows, countyFilter, filtered) {
  const suffix = filtered ? '-filtered' : '';
  const label = filtered ? 'shown rows' : 'all records';
  return [
    el('button', { type: 'button', text: `Download ${label} (CSV)`, on: { click: () => {
      saveFile(`${doc.key}${suffix}.csv`, toCsv(shownRecords(doc, rows, countyFilter)), 'text/csv');
    } } }),
    el('button', { type: 'button', text: `Download ${label} (JSON Lines)`, on: { click: () => {
      saveFile(`${doc.key}${suffix}.jsonl`, toJsonLines(shownRecords(doc, rows, countyFilter)), 'application/x-ndjson');
    } } }),
  ];
}

function rowMatches(row, countyFilter, terms) {
  if (terms.length) {
    const text = `${row.job.classification} ${row.job.subclassification || ''}`.toLowerCase();
    if (!terms.every((term) => text.includes(term))) return false;
  }
  if (countyFilter) {
    return row.scopes.some((scope) => scope.locations.some((place) => place.county.toLowerCase().startsWith(countyFilter)));
  }
  return true;
}

function definition(list, name, value) {
  if (value == null || value === '') return;
  list.append(el('dt', { text: name }), el('dd', {}, value));
}

function renderDocument(doc, summary) {
  const root = $('document');
  const token = ++renderToken;
  const query = readForm();
  const countyFilter = query.c.toLowerCase();
  const terms = words(query.k);
  const filtering = !!(countyFilter || terms.length);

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

  const matching = doc.rows.filter((row) => rowMatches(row, countyFilter, terms));
  const rows = filtering && !showAllRows ? matching : doc.rows;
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
  const rowFilter = filtering && !showAllRows;
  toolbar.append(...downloadButtons(doc, rows, rowFilter ? countyFilter : '', rowFilter));

  const body = el('tbody');
  const table = el('table', {}, el('thead', {}, el('tr', {}, ...['Classification', 'Identifier', 'Rate', 'Fringe', 'Applies to', 'More'].map((name) => el('th', { text: name })))), body);
  const more = el('button', { type: 'button' });
  let shown = 0;
  const showMore = () => {
    if (token !== renderToken) return;
    for (const row of rows.slice(shown, shown + ROW_CHUNK)) body.append(rowNode(row, filtering && !showAllRows ? countyFilter : ''));
    shown = Math.min(rows.length, shown + ROW_CHUNK);
    more.hidden = shown >= rows.length;
    more.textContent = `Show ${Math.min(ROW_CHUNK, rows.length - shown)} more rows (${(rows.length - shown).toLocaleString()} left)`;
  };
  more.addEventListener('click', showMore);
  showMore();
  root.replaceChildren(head, list, toolbar, el('div', { class: 'scroll' }, table), more);
}

async function openDocument(key, push) {
  openKey = key;
  showAllRows = push ? false : showAllRows;
  $('results').hidden = true;
  const root = $('document');
  root.hidden = false;
  root.replaceChildren(el('p', { text: `Loading ${key}...` }));
  syncUrl(push);
  try {
    let summary = current && current.docs.find((doc) => doc.key === key);
    if (!summary && !indexes.all) {
      historyBox.checked = true;
      current = await loadIndex('all');
      summary = current.docs.find((doc) => doc.key === key);
    }
    if (!summary) throw new Error(`${key} is not in the index`);
    if (!summary.file) {
      root.replaceChildren(el('p', {}, `${key} has no records here. `, link('View on SAM.gov', samUrl(key))));
      return;
    }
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
        summary = current.docs.find((doc) => doc.key === key);
        if (!summary || !summary.file) throw new Error(`${key} is no longer in the index`);
        documents[summary.file] = await fetchJson(`data/documents/${summary.file}`);
      }
    }
    if (openKey === key) renderDocument(documents[summary.file], summary);
  } catch (error) {
    root.replaceChildren(el('p', { class: 'error', text: `Could not load ${key}: ${error.message}` }));
  }
}

function closeDocument(push) {
  if (!openKey) return;
  openKey = null;
  showAllRows = false;
  renderToken++;
  $('document').hidden = true;
  $('document').replaceChildren();
  syncUrl(push);
  runSearch();
}

// ---- Footer and startup ----

function renderFooter(raw) {
  const footer = $('footer');
  footer.replaceChildren();
  if (raw) footer.append(`Index generated ${raw.generated}. Model version ${raw.model_version}. `);
  footer.append(link('GitHub repository', REPO), ' · ', link('Data dictionary', `${REPO}/blob/main/docs/data-dictionary.md`),
    ' · ', link('Releases', `${REPO}/releases/latest`),
    '. Data is CC0 1.0; code is MIT.');
}

async function route() {
  applyUrl();
  closeTimerReset();
  await runSearch();
  if (current) renderFooter(current.raw);
  if (openKey) await openDocument(openKey, false);
  else { $('document').hidden = true; $('document').replaceChildren(); }
}

function closeTimerReset() { clearTimeout(timer); }

for (const input of [fields.c, fields.k, fields.d]) input.addEventListener('input', onInput);
fields.s.addEventListener('change', onInput);
historyBox.addEventListener('change', onInput);
$('search').addEventListener('submit', (event) => event.preventDefault());
window.addEventListener('popstate', route);
renderFooter(null);
route();

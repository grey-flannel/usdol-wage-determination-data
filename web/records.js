// A document file's rows expanded back into its records, written as the data releases write them: JSON Lines as
// refresh.py writes the state files, and CSV as the model's model_dump_tuple and write-to-csv.py give it.
// tests/test_website.py runs this module under node and compares both with the Python output byte for byte.

// The fields every record of the document shares, which the document file gives once (DOCUMENT_FIELDS)
const DOCUMENT_FIELDS = ['decision_number', 'modification_number', 'publication_date', 'effective', 'active',
  'restrictions', 'minimum_wages', 'verification'];
// WageDetermination's fields, in the order the model writes them
const RECORD_FIELDS = ['id', 'decision_number', 'modification_number', 'publication_date', 'effective', 'active',
  'construction_type', 'location', 'restrictions', 'rate_identifier', 'survey_date', 'job', 'wage', 'minimum_wages',
  'notes', 'verification', 'provenance'];
const PROVENANCE_FIELDS = ['source_sha256', 'source_url', 'source_lines', 'parser_version'];
const OPEN_END_DATE = '9999-12-31';  // the model's date.max

export function expandRecords(document) {
  const records = [];
  for (const row of document.rows) {
    const { scopes, source_lines: sourceLines, ...fields } = row;
    const provenance = { ...document.provenance };
    if (sourceLines !== undefined) provenance.source_lines = sourceLines;
    for (const scope of scopes) {
      const ids = scope.ids || [];
      let next = 0;
      for (const constructionType of scope.construction_types) {
        for (const location of scope.locations) {
          const id = ids[next++];
          const record = { ...fields, construction_type: constructionType, location };
          if (id !== undefined) record.id = `${document.key}-${id}`;
          for (const name of DOCUMENT_FIELDS) {
            if (document[name] !== undefined) record[name] = document[name];
          }
          record.provenance = Object.fromEntries(
            PROVENANCE_FIELDS.filter((name) => name in provenance).map((name) => [name, provenance[name]]));
          records.push(Object.fromEntries(
            RECORD_FIELDS.filter((name) => record[name] !== undefined).map((name) => [name, record[name]])));
        }
      }
    }
  }
  return records;
}

export function toJsonLines(records) {
  return records.map((record) => JSON.stringify(record) + '\n').join('');
}

const text = (value) => (value === undefined || value === null ? '' : String(value));
// Python's str() of a float, for zone coordinates and radii
const floatText = (value) => (value === undefined ? '' : Number.isInteger(value) ? value.toFixed(1) : String(value));
const zone = (get) => (record) => (record.location.zone ? floatText(get(record.location.zone)) : '');
const wage = (get) => (record) => (record.wage ? text(get(record.wage)) : '');
const lines = (index) => (record) => text(record.provenance?.source_lines?.[index]);

// Python's Decimal sum of decimal strings: exact, keeping the most decimal places of any term
function sumDecimals(values) {
  const places = Math.max(...values.map((value) => (value.split('.')[1] || '').length));
  const scaled = values.reduce((total, value) => {
    const [whole, fraction = ''] = value.split('.');
    return total + BigInt(whole + fraction.padEnd(places, '0'));
  }, 0n);
  const digits = scaled.toString().padStart(places + 1, '0');
  return places ? `${digits.slice(0, -places)}.${digits.slice(-places)}` : digits;
}

function periodic(period) {
  return wage((w) => {
    const amounts = (w.fringe?.periodic || []).filter((p) => p.period === period).map((p) => String(p.amount));
    return amounts.length ? sumDecimals(amounts) : undefined;
  });
}

// Python's repr() of a string, as str() of a list shows each item
function pythonRepr(value) {
  const quote = value.includes("'") && !value.includes('"') ? '"' : "'";
  const escaped = value.replace(/\\/g, '\\\\').replace(quote === "'" ? /'/g : /"/g, `\\${quote}`);
  return quote + escaped + quote;
}

function holidays(record) {
  const list = record.wage?.fringe?.holidays;
  if (!list) return '';
  return `[${[...list].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0)).map(pythonRepr).join(', ')}]`;
}

// Column name and getter, in the order of the model's TUPLE_COLUMNS
const COLUMNS = [
  ['id', (r) => text(r.id)],
  ['decision_number', (r) => r.decision_number],
  ['modification_number', (r) => String(r.modification_number)],
  ['publication_date', (r) => r.publication_date],
  ['effective.start_date', (r) => r.effective.start_date],
  ['effective.end_date', (r) => r.effective.end_date || OPEN_END_DATE],
  ['active', (r) => (r.active ? 'True' : 'False')],
  ['restrictions', (r) => text(r.restrictions)],
  ['construction_type', (r) => r.construction_type],
  ['location.state', (r) => r.location.state],
  ['location.county', (r) => r.location.county],
  ['location.county_fips', (r) => text(r.location.county_fips)],
  ['location.area', (r) => text(r.location.area)],
  ['location.zone.center.latitude', zone((z) => z.center.latitude)],
  ['location.zone.center.longitude', zone((z) => z.center.longitude)],
  ['location.zone.radius_min', zone((z) => z.radius_min)],
  ['location.zone.radius_max', zone((z) => z.radius_max)],
  ['rate_identifier', (r) => r.rate_identifier],
  ['survey_date', (r) => r.survey_date],
  ['job.classification', (r) => r.job.classification],
  ['job.subclassification', (r) => text(r.job.subclassification)],
  ['wage.currency', wage((w) => w.currency || 'USD')],
  ['wage.unit', wage((w) => w.unit || 'hour')],
  ['wage.rate', wage((w) => w.rate)],
  ['wage.fringe.fixed', wage((w) => w.fringe?.fixed)],
  ['wage.fringe.percentage', wage((w) => w.fringe?.percentage)],
  ['wage.fringe.periodic.day', periodic('day')],
  ['wage.fringe.periodic.week', periodic('week')],
  ['wage.fringe.periodic.month', periodic('month')],
  ['wage.fringe.holidays', holidays],
  ['wage.fringe.vacation', wage((w) => (w.fringe?.vacation ? JSON.stringify(w.fringe.vacation) : ''))],
  ['minimum_wages', (r) => (r.minimum_wages?.length ? JSON.stringify(r.minimum_wages) : '')],
  ['notes', (r) => text(r.notes)],
  ['verification', (r) => text(r.verification)],
  ['provenance.source_sha256', (r) => text(r.provenance?.source_sha256)],
  ['provenance.source_url', (r) => text(r.provenance?.source_url)],
  ['provenance.source_lines.first', lines(0)],
  ['provenance.source_lines.last', lines(1)],
  ['provenance.parser_version', (r) => text(r.provenance?.parser_version)],
];

// As Python's csv.writer: quoted only when needed, quotes doubled, CRLF line ends
function csvField(value) {
  return /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

export function toCsv(records) {
  const rows = [COLUMNS.map(([name]) => name), ...records.map((record) => COLUMNS.map(([, get]) => get(record)))];
  return rows.map((row) => row.map(csvField).join(',') + '\r\n').join('');
}

// What a search keeps, apart from the page so that tests/test_website.py can run it under node.

// The lowercase county names a search text means: the county of exactly that name, or every one it starts.
// Null means no filter.
export function matchCounties(names, text) {
  const wanted = text.trim().toLowerCase();
  if (!wanted) return null;
  const lower = names.map((name) => name.toLowerCase());
  return new Set(lower.includes(wanted) ? [wanted] : lower.filter((name) => name.startsWith(wanted)));
}

// Whether a modification was the latest published on a date. The next one takes over on its own publication date.
export function isInEffect(doc, date) {
  return !!doc.published && doc.published <= date && (!doc.end || date < doc.end);
}

// A document's rows that match, each with only the matching part of its scopes. A scope's ids run construction type
// by location, so they are cut down with it.
export function narrowRows(rows, { counties, type, terms }) {
  const narrowed = [];
  for (const row of rows) {
    const text = `${row.job.classification} ${row.job.subclassification || ''}`.toLowerCase();
    if (!terms.every((term) => text.includes(term))) continue;
    if (!counties && !type) {
      narrowed.push(row);
      continue;
    }
    const scopes = [];
    for (const scope of row.scopes) {
      const types = scope.construction_types.map((name) => !type || name === type);
      const places = scope.locations.map((place) => !counties || counties.has(place.county.toLowerCase()));
      if (!types.includes(true) || !places.includes(true)) continue;
      scopes.push({
        ...scope,
        construction_types: scope.construction_types.filter((_, i) => types[i]),
        locations: scope.locations.filter((_, i) => places[i]),
        ids: (scope.ids || []).filter((_, i) => types[Math.floor(i / places.length)] && places[i % places.length]),
      });
    }
    if (scopes.length) narrowed.push({ ...row, scopes });
  }
  return narrowed;
}

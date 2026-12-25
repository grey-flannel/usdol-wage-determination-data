# Data Dictionary

This repository publishes USDOL Davis-Bacon prevailing wage determinations, parsed from
the documents on [SAM.gov](https://sam.gov), as GitHub releases tagged `data-YYYY-MM-DD`
(`data-YYYY-MM-DD-2` and so on for a second release on the same day). A release is made
on each day the data changes. Each one is a complete data set, so you only need the
latest. Releases follow the record model of
[usdol-wage-determination-model](https://github.com/grey-flannel/usdol-wage-determination-model),
and `manifest.json` names the model version in use.

The parser reads fixed-width text, so every record is a reading of a document and not the
document itself. The `source_lines` of each record point back to the text it was read from
(see Provenance), and `verification` says how far to trust it.

## Release files

| File | Format | Contents |
| --- | --- | --- |
| `<STATE>.parquet`, one per state | Parquet, zstd compressed | One row per record, flattened into typed columns (see Columns). |
| `<STATE>.jsonl.gz`, one per state | Gzipped JSON Lines | The same records as nested JSON objects, one per line. |
| `manifest.json` | JSON | The state of every decision and document: outcome, hashes, flags, record counts. |
| `index.json` | JSON | The list of active decisions as the SAM.gov search API last returned it. |
| `changes.json` | JSON | What this release changed against the previous one, as lists of keys. |
| Release notes | Markdown | The same changes as readable text (`changes.md` in the pipeline). Not a file in the release: read them on the release page or with `gh release view`. |
| `failures.json` | JSON | Documents that failed to parse or were flagged by a check. |
| `documents.tar.gz` | Gzipped tar | The source text of every modification, under `documents/<STATE>/`. |

The state in a file name is the prefix of the decision numbers it holds,
which is SAM.gov's code: `CM` holds the Northern Mariana Islands, whose records have
`location.state` `MP`. A state with no records has no files. Download one state with the
GitHub CLI:

```bash
gh release download data-2026-12-12 --repo grey-flannel/usdol-wage-determination-data --pattern 'NM.*'
```

The Parquet and JSON Lines files hold the same records in the same order, sorted by
decision number and modification number. The Parquet file is easier for analysis. The JSON
Lines file keeps the nested shape and is the form checked against the model.

`manifest.json` has top-level keys `generated`, `model_version`, `parser_commit`,
`decisions` and `documents`:

- `decisions`, keyed by decision number such as `NM20260001`: `active`, and the latest
  `revision_number` (modification number) held. A decision still in the index also has
  `modified_date`, `construction_types` and `counties` as the index gave them.
- `documents`, keyed by `<decision>.<modification>` such as `NM20260001.1`: `outcome`
  (`parsed`, `failed` or `missing`), `decision_number`, `modification_number` and `state`.
  A `missing` document has nothing else, because SAM.gov did not have it. A `failed` one
  has `error`. A parsed one has `source_sha256`, `publication_date`, `active`, `end_date`,
  `layout` (`flat` or `legacy`, see Verification), `verification`, `flags`,
  `record_count`, `duplicate_records`, `records_sha256`, `published_sha256` and `corrections`.
- `duplicate_records` counts the records left out because they were identical in every
  field to another record of the document, where SAM.gov prints a rate row twice.
- `records_sha256` hashes a document's records without their `id`, `verification` and
  `provenance`, so it changes only when what the parser read from the document changes.
  `published_sha256` hashes them whole, as the lines of the state's JSON Lines file. A
  document is parsed once and its records carried forward from release to release, with only
  `active` and `effective.end_date` changing, unless a correction is published.

`failures.json` lists each document that failed (`outcome` `failed`, with `error`) or was
flagged (`outcome` `flagged`, with `flags`), with its SAM.gov URL and path under
`documents/`. A failed document has no records, so its decision is missing or out of date
in the record files until it is fixed. A flagged document does have records, with
`verification` `parsed`.

The checks that raise flags are `index-counties`, `index-construction-types`,
`classification-rate-text`, `classification-length`, `county-without-records`,
`construction-type-without-records`, `county-fips`, `zone-base-points` and `lost-footnotes`.
The README's Refresh Pipeline section describes each.

## Records

A record is one modification of one decision, for one construction type, one county and
one job row, with that row's wage. A document with 3 construction types, 20 counties and
50 job rows therefore gives up to 3,000 records, fewer where a row's own text limits it to
some counties or construction types. Decimals are strings in JSON, dates are ISO 8601
strings, and a field with no value is left out of the JSON. In Parquet the same field is
a null.

To get from a record to its place in SAM.gov:

- A decision is identified by `decision_number`, such as `NM20260001`: two letters for the
  state, the year and a four-digit sequence.
- A modification is `modification_number`, 0 for the original and counting up.
- A document is one modification, keyed `<decision_number>.<modification_number>`. Its
  text is `documents/<STATE>/<key>.txt` in `documents.tar.gz`, and `provenance.source_url`
  is its address in the SAM.gov API.

Every modification of every decision in the active index is published, not only the
latest, so one job in one county appears once for each modification that carries it.
To see only the wages now in force, keep `active` records.

### Active and effective dates

- `active` is true only for the latest modification of a decision that is still in the
  SAM.gov index. Every earlier modification is false, and so is every modification of a
  decision that has left the index.
- `publication_date` is the date the modification was published.
- `effective.start_date` is the publication date.
- `effective.end_date` is the publication date of the next modification held. It is
  inclusive, so on that day both modifications cover the date. For the latest modification
  of a decision that has left the index, it is the publication date of modification 0 of
  next year's decision when that is held. When no later document is held it is
  `9999-12-31`, meaning open-ended. This includes every active record.
- `survey_date` is not a date of this document. It is the effective date of the underlying
  rate: a collective bargaining agreement's date or a wage survey's completion date.

### Verification and provenance

`verification` is `validated` for a document in SAM.gov's flat layout (published from
2026-05-18 on) that passed every structural check, and `parsed`, the model's lowest level, for
any document a check flagged. A legacy-layout document, published before then, is `reviewed`,
unless a check flagged it: two independent readers checked every rate block of it against the
source, and its records carry their corrections. The model also defines
`sample_audited` and `hand_checked`, which no record in these releases carries. A
`parsed` record is published all the same, so filter on `verification` if you need only the
checked ones.

`provenance` says where a record came from:

- `source_sha256`: SHA-256 of the document text, as the repository holds it.
- `source_url`: the SAM.gov API address of the document.
- `source_lines`: the first and last line of the record's rate block in the document,
  counted from 1, from the rate identifier line through the block's last line, footnotes
  included.
- `parser_version`: the commit of this repository's parser that produced the record.

The README's Refresh Pipeline section has a short script that prints a record's lines
from `documents/`.

### Counties and areas

`location.county` is the county name as the document gives it, or the equivalent:
parish, borough, census area or independent city. `location.county_fips` is the five-digit
Census code, from the 2020 national county file. An area the Census Bureau dropped before
then has the code it used to have, which current Census tables lack: 02201, 02231, 02261 and
02280 in Alaska, 30113 (Yellowstone National Park) in Montana, and 51515, 51560 and 51780
(Bedford, Clifton Forge and South Boston cities) in Virginia. Records parsed before these
codes were added have none. The code is also empty for the Northern Mariana Islands'
`Mariana`, the whole territory, and for a name that maps to no single code, whose document is
flagged `county-fips`. Do not join on the FIPS code alone without keeping the rows that find
no match.

`location.area` is the part of the county the rate is limited to, in the document's
words, such as `City of Hartford` or `Extreme Southwest corner`. When it is empty, the
rate covers the county, though the classification text may still name smaller places.
`location.zone` (a center coordinate and a radius band) is in the model and its columns
exist, but the parser does not set it, so these columns are empty. The same goes for
`job.subclassification`, since the parser keeps a subclassification in the classification text.

### Rates, fringes, vacation and holidays

`wage.rate` is the base rate and `wage.unit` says per what, `hour` unless the document
says its rates are per day. `wage.fringe.fixed` is dollars per hour. `wage.fringe.percentage`
is a fraction of the base rate, so 0.0925 means 9.25%. Where a fringe lists several
amounts, they are added, so the figures are totals and not itemized.

`wage.fringe.periodic` holds amounts paid per day, week or month instead of per hour, in
source order. The Parquet file sums them by period into three columns. The parser takes
such an amount only where a footnote states it flatly, with no condition, so amounts
that apply to some work or some days stay in `notes`.

`wage.fringe.vacation` is vacation that depends on length of service, as a list of tiers in
order of service. It comes on top of the other fringe amounts. An employee gets the one
tier their service falls in, and its benefit is one of:

- `percentage`: a fraction of the base rate, so 0.08 means 8%
- `fixed`: dollars per hour
- `weeks` or `days`: paid time off per year

`service_months_min` is where a tier starts, inclusive, and `service_months_max` where it
ends, exclusive. A last tier with no upper limit has no `service_months_max`. An elevator
mechanic's 6% for 6 months to 5 years and 8% after that is:

```json
[{"service_months_min": 6, "service_months_max": 60, "percentage": "0.06"},
 {"service_months_min": 60, "percentage": "0.08"}]
```

How the wording is read:

- `Over 5 years`, `more than 5 years` and `5 years or more` all start at 60 months.
- `Under 5 years` starts at 0, and `6 months to 5 years` at 6.
- `1 to 4 years` followed by `5 to 11 years` (Minnesota's and Wisconsin's `PAIN0106`) ends
  at 60 months, since an employee in the fifth year has completed 4 years and not yet 5.
- Service the document gives no vacation for is left as a gap. New Jersey's `ELEV0001`
  gives 6% for `5 to 10 years` and 8% for `15 or more years`, and nothing in between.
  Massachusetts' `TEAM0379` and `TEAM0059` give half a day a month from 4 months to 1 year,
  which a tier can't hold, so their first tier starts at 12 months.

Vacation that also depends on hours or days worked (`900 straight time hours or more in 1
calendar year`) has no tiers, even where part of it goes by years. `notes` keeps the whole
footnote in every case, so an empty `wage.fringe.vacation` beside a vacation footnote
means the terms are there. (In NJ20260042.1 and NJ20260043.1 SAM.gov dropped the
footnote's headings, so `job.classification` holds it instead.) A vacation contribution paid on every hour whatever the length
of service is in `wage.fringe.percentage`, not here.

Legacy-layout documents (`layout` is `legacy` in the manifest) are final and have no tiers.
In 838 of them, 5,938 records keep an earlier form: two records per elevator rate, 6% and 8%
in `wage.fringe.percentage`, with the service in the classification (`ELEVATOR MECHANIC
(Under 5 years)` and `(Over 5 years)`). All of them are superseded, so no active record has
that form. Other length-of-service vacation in legacy documents is in `notes` only.

`wage.fringe.holidays` lists the holidays the document names for the row, by the names in
the model. Where the text can be read more than one way, the reading that favors the worker
is recorded: a list headed as observed, or a bare list of holiday names, counts as paid, a part day counts as the holiday,
each holiday of an either/or choice is listed, holiday pay that depends on working the days
around it counts, and the last workday before Christmas is `Christmas Eve`. Only a holiday
the document marks unpaid is left out. The list can therefore overstate what a worker is
owed, and an empty value means no holiday was recorded, not that none is paid.
Read `notes` for the document's own wording. The model holds a set, so two personal days
are the single holiday `Personal Day`, with the count in `notes`.

A record with no `wage` is the welder row built from the note `WELDERS - Receive rate
prescribed for craft`: the document gives no rate for it. It has an empty
`rate_identifier`, and its `notes` carry the note's sentence as the document words it, on
one line and without the `WELDERS - ` lead-in (`Receive rate prescribed for craft performing
operation to which welding is incidental.`). Every record without a `wage` in the current
data set is a welder.

### Notes and restrictions

`notes` is text from the document that the structured fields do not hold: footnotes,
premiums for some kinds of work, area and group definitions, alternatives and conditions.
It is folded into every row of its rate block, so many records share the same text. A
condition a record depends on, such as a pay premium or a holiday choice, can be only in
`notes`. For a record with a source-typo correction, `notes` ends with a sentence
beginning `Corrected source typo:` (see Source corrections). Text beginning `Restored from`
names an earlier modification that a footnote or county was taken from (see Restored text).

`restrictions` is a limit the document's header puts on the whole decision, as written,
such as `Navajo Indian Reservation Only`. It is the same for every record of a document.
The standard construction-type definitions a header prints (the highway `excluding
tunnels, building structures in rest area projects ...` and the building and residential
`single family homes and apartments up to and including 4 stories` wording) are not
carried there, unless the header writes them under a list of its counties (`CRAWFORD,
EFFINGHAM & JASPER COUNTIES:`), when the paragraph is kept as written.

`minimum_wages` is the minimum wage the document's notice states under an Executive
Order, with the order, rate and dates, on every record of the document. It is a list of
`order`, `rate` and `effective` (`start_date`, `end_date`). It is empty for documents
with no notice, as in the territories. The published rate is kept as listed even when it
is lower than the wage.

### Identifier

`id` identifies a record within the data set, for example `KS20260122.2-3f9a1c0e7b2d4a61`.
It is the document key (`<decision>.<modification>`), a dash, and the first 16 hex digits
of a SHA-256 over the record's identity: its construction type, its location other than
`county_fips` (state, county, area and zone), `rate_identifier`, `survey_date` and `job`.
The wage, fringe, vacation, holidays and notes are left out, so the id holds through a correction to
them. Each modification's records have their own ids; the same row in the next
modification has a different one.

A few records share an identity and differ only in rate, where the source prints a job
more than once without saying which rate applies (IA20260028.1 prints `POWER EQUIPMENT
OPERATOR: ZONE 5` at four rates). The lowest rate keeps the plain id and the others add
`-2`, `-3` and so on in rate order.

`id` is not part of `records_sha256`. A parser change that rewrites a record's
classification, location or rate block gives it a new id.

## Columns

The Parquet file has one column per row of this table. The Parquet name is the JSON path
with dots replaced by underscores, for example `location.county_fips` is
`location_county_fips`. In JSON, `wage.fringe.periodic` is a list and the three
`periodic.<period>` columns exist only in Parquet. `provenance.source_lines` is a pair in
JSON and the two `first` and `last` columns in Parquet.

| JSON path | Parquet type | Meaning | When empty |
| --- | --- | --- | --- |
| `id` | string | Record identifier, `<decision>.<modification>-<16 hex digits>[-n]`. | Never. |
| `decision_number` | string | State code, year and sequence, `^[A-Z]{2}[0-9]{8}$`. | Never. |
| `modification_number` | int32 | 0 for the original, then counting up. | Never. |
| `publication_date` | date32 | Date the modification was published. | Never. |
| `effective.start_date` | date32 | First date the modification is in effect. | Never. |
| `effective.end_date` | date32 | Last date in effect, `9999-12-31` if open-ended. | Never. |
| `active` | bool | Latest modification of a decision still in the index. | Never. |
| `restrictions` | string | Limit on the whole decision, as written. | The header states none. |
| `construction_type` | string | `building`, `highway`, `heavy` or `residential`. | Never. |
| `location.state` | string | USPS state, DC or territory code. | Never. |
| `location.county` | string | County or equivalent, as the document names it. | Never. |
| `location.county_fips` | string | Five-digit county FIPS code. | The name maps to no single code. |
| `location.area` | string | Part of the county the rate is limited to. | The rate covers the county. |
| `location.zone.center.latitude` | float64 | Zone center latitude. | Always, for now. |
| `location.zone.center.longitude` | float64 | Zone center longitude. | Always, for now. |
| `location.zone.radius_min` | float64 | Inner radius of the zone band, miles. | Always, for now. |
| `location.zone.radius_max` | float64 | Outer radius of the zone band, miles. | Always, for now. |
| `rate_identifier` | string | The document's source of the rate, such as `LABO0324-012` (union), `SUCA2025-100` (survey), `SANV2025-001` (state-adopted) or `UAVG-NY-0001` (union average), with hyphens restored. | The source gives none (the welder row), when it is an empty string. |
| `survey_date` | date32 | Effective date of the underlying rate. | Never. |
| `job.classification` | string | Job classification, with the scope text the document folds into it. | Never. |
| `job.subclassification` | string | Subclassification. | Always, for now. |
| `wage.currency` | string | Currency code, `USD`. | No `wage`. |
| `wage.unit` | string | `hour` or `day`. In JSON it is left out when `hour`. | No `wage`. |
| `wage.rate` | decimal(6,3) | Base rate per unit. | No `wage`. |
| `wage.fringe.fixed` | decimal(7,4) | Fringe in dollars per hour. | No fixed amount, or no `wage`. |
| `wage.fringe.percentage` | decimal(5,4) | Fringe as a fraction of the base rate. | No percentage, or no `wage`. |
| `wage.fringe.periodic.day` | decimal(12,4) | Fringe paid per day, summed. Parquet only. | No such amount. |
| `wage.fringe.periodic.week` | decimal(12,4) | Fringe paid per week, summed. Parquet only. | No such amount. |
| `wage.fringe.periodic.month` | decimal(12,4) | Fringe paid per month, summed. Parquet only. | No such amount. |
| `wage.fringe.holidays` | list of string | Holidays the document names for the row, read in the worker's favor, in calendar order. | None recorded. |
| `wage.fringe.vacation` | string (JSON array) | Vacation tiers by length of service. A list of objects in JSON, where the field is left out when there are none. | No tiers: see `notes` for vacation with other conditions. |
| `minimum_wages` | string (JSON array) | Executive Order minimum wages the document states. A list of objects in JSON. | The document has no notice. |
| `notes` | string | Document text the other fields do not hold. | The row has no such text. |
| `verification` | string | `parsed`, `validated` or `reviewed`. | Never in a release. |
| `provenance.source_sha256` | string | SHA-256 of the source text. | Never in a release. |
| `provenance.source_url` | string | SAM.gov API address of the document. | Never in a release. |
| `provenance.source_lines.first` | int32 | First line of the rate block. | Never in a release. |
| `provenance.source_lines.last` | int32 | Last line of the rate block. | Never in a release. |
| `provenance.parser_version` | string | Parser commit. | Never in a release. |

`wage.fringe.holidays` names are `New Year's Day`, `Martin Luther King Jr. Day`,
`Inauguration Day`, `Lincoln's Birthday`, `Washington's Birthday`, `Good Friday`,
`Patriots' Day`, `Memorial Day`, `Juneteenth National Independence Day`,
`Independence Day`, `Victory Day`, `Labor Day`, `Columbus Day`, `Election Day`,
`Veterans Day`, `Thanksgiving Day`, `Day After Thanksgiving`, `Christmas Eve`,
`Christmas Day`, `New Year's Eve`, `Floating Holiday`, `Personal Day` and `Employee's
Birthday`.

`schema/wage-determination.json` in this repository is the JSON Schema of one record.
`tools/write-to-csv.py` turns a record file into CSV with the same columns, with empty
strings for missing values and every value as text.

## Following changes between releases

Each release's `changes.json` compares its manifest with the previous release's. `changed`
is true in every published release. `generated` is the run time, and `fetch_errors` lists
documents SAM.gov could not be asked for in that run. The other keys are lists of
decision numbers or document keys, apart from `model_version_changed`:

| Key | Meaning |
| --- | --- |
| `model_version_changed` | The model version change, such as `0.9.1 to 1.0.0`, when the release uses a new one. Every record is rewritten then, even where no document's `records_sha256` moves. |
| `decisions_added` | Decisions new to the data set. |
| `decisions_deactivated` | Decisions that left the active index. |
| `modifications_added` | Modifications new to the data set. |
| `modifications_missing` | Modifications SAM.gov does not have. |
| `records_changed` | Documents whose records changed because the parser or model did. |
| `records_superseded` | Documents whose records changed with their `active` flag or end date, which happens when a newer modification arrives. |
| `newly_failed` | Documents that newly fail to parse. |
| `newly_parsed` | Documents that parse and did not before. |
| `newly_flagged` | Documents that a check newly flags. |
| `newly_validated` | Documents no longer flagged. |

The release notes are the same information with a heading per non-empty key. It lists at most
200 keys per heading and points to `changes.json` for the rest. Every run reparses every
document, so a parser improvement appears as `records_changed` across many documents
with no new data from SAM.gov. To see what a document's records are now, find its key
in these lists and read the file for its state. To compare in detail, compare
`records_sha256` for the same key in two releases' manifests.

## Source corrections

A few rates and fringes are mistyped in the source documents, such as `1148` for 11.48 or
`30..93` for 30.93. The parser corrects them from a table (`SOURCE_CORRECTIONS` in
`tools/parse_document.py`). Each corrected record's `notes` ends with a sentence like

```text
Corrected source typo: fringe written '1148' read as '11.48'.
```

and each document's manifest entry lists its corrections under `corrections`. To find
the corrected records, search `notes` for `Corrected source typo`. The Data Issues table
in the [README](../README.md#data-issues) gives each correction's documents and the
evidence for it, or says it is unconfirmed.

### Restored text

SAM.gov's conversion of the documents in May 2026 left some footnotes out of some rows and cut
long rows off inside their county lists. Where the decision's last modification from before the
conversion shows what is missing, the record has it, and its `notes` name that modification:

```text
Restored from AL20260001.0: SAM.gov left the footnote of SUAL1998-001 out of this row. It reads: ...
Restored from NJ20260001.1: SAM.gov cut off the county list of ELEC0351-001 before or within this county.
```

These values are not in the document the record cites. To leave them out, search `notes` for
`Restored from`. The manifest lists them per document under `corrections` too.

A record found to be wrong after it was published is corrected from `corrections.json` in the
repository. It keeps its `id`, and its document's manifest entry lists the correction under
`corrections`, by the record's `id` with the fields changed and the reason.

## Loading the data

With pandas, which reads Parquet through pyarrow:

```python
import gzip
import json

import pandas as pd

df = pd.read_parquet('NM.parquet')
current = df[df.active & df.job_classification.str.contains('PLUMBER', case=False)]
print(current[['location_county', 'construction_type', 'wage_rate', 'wage_fringe_fixed']].head())

with gzip.open('NM.jsonl.gz', 'rt') as records_file:
    records = [json.loads(line) for line in records_file]
print(records[0]['location'], records[0]['wage']['rate'])
```

Parquet dates arrive as Python `date` objects, since `9999-12-31` is beyond pandas'
timestamp range. Money columns are decimals, and JSON money is a string, so convert
before doing arithmetic.

With DuckDB, over every state at once, which prices an hourly rate plus fringe for the
current plumber rows:

```python
import duckdb

print(duckdb.sql("""
    select location_state, location_county, construction_type, wage_rate,
           wage_rate + coalesce(wage_fringe_fixed, 0) + coalesce(wage_fringe_percentage, 0) * wage_rate as hourly_total
    from '*.parquet'
    where active and wage_unit = 'hour' and job_classification ilike 'plumber%'
    order by hourly_total desc
    limit 5
"""))

print(duckdb.sql("select count(*) from read_json('NM.jsonl.gz')"))
```

The total counts only the hourly fringe. It leaves out periodic amounts, vacation tiers and
anything in `notes`.

## License and disclaimer

The data in the releases is dedicated to the public domain under
[CC0 1.0 Universal](../LICENSE-DATA.md). The code is under the MIT License. The source
documents are U.S. government works.

This is not an official U.S. Department of Labor or SAM.gov publication, and it is not
affiliated with or endorsed by either. The document on SAM.gov governs. Records are
machine readings of those documents, and `verification` says how far each has been
checked. Some readings deliberately favor the worker and may overstate what is owed, the
holiday rules among them, and corrected source typos are marked in `notes`. The data is
provided without warranty of any kind.

Credit is requested and not required. Suggested wording: "USDOL wage determination data
from grey-flannel/usdol-wage-determination-data
(https://github.com/grey-flannel/usdol-wage-determination-data), parsed from documents
on SAM.gov."

# USDOL Wage Determination Data

This repository contains tools and data files for producing and manipulating USDOL
Davis-Bacon prevailing wage determination records. The tools scrape determination
documents from [SAM.gov](https://sam.gov), parse the fixed-width text, and write one
JSON record per construction type, county and job, shaped by the
[usdol-wage-determination-model](https://github.com/grey-flannel/usdol-wage-determination-model)
package. A daily job publishes every modification of every active decision as a GitHub
release (see Refresh Pipeline), which <https://usdol-wage-determinations.com> makes
searchable (see Website), and a hand-checked set of decisions is kept in the repository as
a regression baseline.

To use the published data, see the [data dictionary](docs/data-dictionary.md), which
describes the release files and every record field and column.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) - package management and script execution
- [Sublime Text](https://www.sublimetext.com/) - only for `check-wage-determination.py`,
  which opens documents with the `subl` command

Install dependencies with:

```bash
uv sync
```

Note that every script must be run from the repository root, because paths such as
`data/documents` are relative to the current directory.

## Refresh Pipeline

`tools/refresh.py` keeps a data set directory in step with SAM.gov. Each run:

1. Loads the previous `manifest.json` and documents from the directory, if any.
2. Fetches the index of active decisions from the SAM.gov search API. If the index can't
   be fetched in full, the run stops with a nonzero exit code.
3. Fetches every modification, 0 through the latest, of every active decision that isn't
   already held, latest modifications first, at about four requests a second with retries.
   A modification SAM.gov doesn't have is recorded as missing and only asked for again
   while it is the latest one.
4. Parses every document held, not just new ones, so a parser fix reaches the whole data
   set. `active` is true only for the latest modification of a decision still in the
   index. A modification's effective end date is the publication date of the next
   modification held; for the last modification of a decision that has left the index it
   is the publication date of modification 0 of next year's decision, if held. Decisions
   that leave the index stay in the data set as inactive. A legacy statewide modification,
   whose header names no counties, is parsed with the counties of a later modification or
   the index (see Data Issues). A legacy document with a review in `legacy-reviews/` has
   the review's corrections applied to its records (see Legacy Review).
5. Runs structural checks on each parsed document (see below) and writes the outputs. A
   document that fails to parse is recorded and the run carries on; the exit code is 0
   unless the run itself broke.

```bash
uv run tools/refresh.py                       # data/dataset/
uv run tools/refresh.py some/dir --max-fetch 500
uv run tools/refresh.py --offline-index data/dataset/index.json   # index saved by the last online run, fetches nothing
uv run tools/refresh.py --offline-index data/dataset/index.json --workers 1   # parse in this process only
uv run tools/refresh.py --offline-index data/dataset/index.json --cache data/parse-cache   # reuse earlier parses
uv run tools/refresh.py --offline-index data/dataset/index.json --states NY,CT   # parse only these states
```

A first run on an empty directory fetches about 11,000 documents, which takes about an hour.
Parsing is spread over worker processes, one state at a time each, `--workers` of them (one
per CPU by default; `1` starts none). Fetching stays in the main process, so the request
rate doesn't change, and the outputs are byte for byte what one process writes. Parsing all
13,374 documents takes about 5 minutes in one process and under 2 with 8 workers, at a
peak of about 5 GB of memory across them (California, the largest state, needs about 4.5 GB
of it).

For local reruns while working on the parser, `--cache DIR` keeps each document's parse
result in `DIR` and reuses it while nothing it depends on has changed: the source text, the
document's other inputs (whether it is active, its end date, its index entry, fallback
counties and review), the installed model version and the code (every `tools/*.py` and
`uv.lock`). A commit that changes no code reuses it and still stamps records with the new
commit. A warm cache brings a full run down to about 30 seconds, and its outputs are byte
for byte those of a fresh parse; about 200 MB holds the whole corpus, and nothing prunes it,
so delete the directory whenever. Before committing a parser change, run over the whole
corpus; the change misses the cache, so every document is parsed again. The cache is never
used by a workflow: anything that can write to it could put records in a release, so it is
opt-in and for local runs only.

`--states NY,CT` parses only the states named, which takes seconds for most. It works only
with `--offline-index`, so a partial run can never be published. The other states' record
files and manifest entries are left as the last run wrote them, so `changes.json` and
`changes.md` show only what moved in the states parsed, and the run's summary says it was
partial and counts those states alone. Rerun the whole corpus before committing.

The data set directory holds:

- `documents/<STATE>/<decision>.<mod>.txt`: the source text of every modification, as
  SAM.gov served it, kept as provenance.
- `manifest.json`: per decision, what the index last said about it; per modification, the
  outcome (`parsed`, `failed` with the error, or `missing`), the source SHA-256, publication
  date, `active`, end date, record count, a SHA-256 of its records, the check flags and the
  verification level, whether the document has a review (`reviewed`) and how many edits it
  holds (`review_edits`), and how many records were left out as exact copies of another
  (`duplicate_records`). Also the run time, model version and parser commit. The records hash
  leaves out each record's `verification` and `provenance`, so it moves only when what the
  parser read from the document does, not with the parser commit or the checks' verdict.
- `index.json`: the active index as SAM.gov last returned it, which `--offline-index` can
  read back.
- `records/<STATE>.jsonl.gz`: the records, one JSON object per line, each valid against the
  model, in decision and modification order. Unchanged data parsed by the same commit gives
  byte-identical files. Each record carries its document's `verification` level and its
  `provenance`: the source document's SHA-256, its SAM.gov URL, the lines of the document
  it was read from as `source_lines` and the parser commit as `parser_version`.
  `source_lines` is the first and last line, counted from 1, of the record's rate block:
  from the identifier line (`ELEC0011-004 06/01/2025`) through the block's last line
  before the dashed line under it, footnotes included. Records split from one row, like an
  elevator mechanic's two vacation tiers, share its block. The welder record has the lines
  of the `WELDERS - Receive rate prescribed for craft` note, and the note's sentence, on one
  line without its `WELDERS -` lead-in, in `notes`.
- `records/<STATE>.parquet`: the same rows flattened into the model's `TUPLE_COLUMNS`, as
  `write-to-csv.py` writes them (dots become underscores), with dates, decimals, the
  periodic fringe totals, the holiday list and the two source line numbers typed.
  `minimum_wages` is a JSON array.
- `changes.json` and `changes.md`: what this run changed against the previous manifest:
  decisions added or gone from the index, modifications added or missing, documents whose
  records changed with the parser or model, documents whose `active` flag or end date
  changed, and documents that newly fail, parse, or are flagged or cleared.
- `failures.json`: every document that fails or is flagged, with the error or flags and its
  source URL.

To read the source text of a record, take the lines `source_lines` names from the document
in `documents/`. Lines are counted in the text as Python's text mode reads the file, which is
also the text `source_sha256` is the hash of; the `\r\n` that ends each document reads as
one line break either way:

```python
import gzip
import pathlib

import orjson

dataset = pathlib.Path('data/dataset')
with gzip.open(dataset / 'records' / 'NM.jsonl.gz') as records_file:
    record = orjson.loads(next(records_file))
key = f"{record['decision_number']}.{record['modification_number']}"
lines = (dataset / 'documents' / key[:2] / f'{key}.txt').read_text().split('\n')
first, last = record['provenance']['source_lines']
print('\n'.join(lines[first - 1:last]))
```

A parsed flat-layout document with no flags is `validated`; with any, it stays `parsed`, the
model's lowest verification level. A legacy-layout document (published before 2026-05-18)
is `reviewed` once it has been checked against its source (below) and has no flags, and
`parsed` otherwise. Every legacy document in the data set has been reviewed. The manifest gives each document's `layout`. Records are published either way, each carrying the level as
`verification`. The records in `wage-determinations/` carry neither `verification` nor
`provenance`, since a commit hash there would change on every commit. The checks are:

- `index-counties` and `index-construction-types`: the header's counties (compared without
  case, periods or `Saint` spelled out, and with the index's `*` independent cities named
  as the parser names them) and construction types match the index. Only the latest
  modification is compared, since the index describes only that one.
- `classification-rate-text`: no classification holds the text of a rate line (a dotted
  leader, or a rate followed by a fringe), which would mean a row swallowed the next. Other
  dollar amounts are expected: premium schedules without a heading stay in the
  classification, and some classifications name contract values.
- `classification-length`: no classification is longer than 3,000 characters.
- `county-without-records` and `construction-type-without-records`: every header county
  (other than one a header line excludes outright) and construction type has a record.
- `county-fips`: every county with records has a Census FIPS code (see Document Layouts).
- `zone-base-points`: every list of cities that zone pay is measured from has exact distances
  in `tools/county_distances.py`. Without them a county can get records for a zone it doesn't
  reach. To clear the flag, add the list it names to `POINT_LISTS` in
  `tools/write-county-distances.py` and rerun that script.

`.github/workflows/refresh.yml` runs the refresh daily and on demand. It restores the data
set from the manifest and `documents.tar.gz` of the latest release tagged `data-*`, runs
`refresh.py`, and when `changes.json` shows a change publishes a release tagged
`data-YYYY-MM-DD` (with `-2`, `-3` and so on for further runs that day) holding the record
files, the manifest, `index.json`, `changes.json`, `failures.json` and the documents archive, with
`changes.md` as the notes. It then runs `file_issues.py`, which files or updates one issue
labelled `parse-failure` per decision and error, matched to open issues by a hidden marker
so none is duplicated. A legacy document whose committed review no longer applies
(`ReviewError`) is labelled `review-failure` instead, which the fix agent doesn't take, since
the fix is a redone review. More than 25 newly failing documents in one run get a single "format
changed" issue instead. Flagged documents get no issues. Preview what it would do with:

```bash
uv run tools/file_issues.py data/dataset/failures.json --dry-run
```

The workflow uses only the built-in `GITHUB_TOKEN`. GitHub disables scheduled workflows in
a repository with no activity for 60 days; re-enable it from the Actions tab if that
happens.

## Website

<https://usdol-wage-determinations.com> searches the latest data release by state, county,
classification and decision number, showing active modifications by default and every
modification on request. It is static: `tools/build_website.py` turns a data set into the
pages in `web/` (plain HTML and JavaScript), two search indexes and one file per document,
and the browser does the searching.

```bash
uv run tools/build_website.py data/dataset site
python3 -m http.server --directory site
```

Each state's record files can be downloaded from the site as the release has them, and
an open document's records (all of them, or only the rows a search shows) as CSV or JSON
Lines, which `web/records.js` writes from the document file exactly as `write-to-csv.py`
and the release would (`tests/test_website.py` runs it under node and compares).

The output holds:

- `index.html`, `app.js`, `records.js` and `style.css`, copied from `web/`.
- `data/active.json` and `data/all.json`: each document's key, dates, verification,
  construction types, counties and classifications, the last two as positions in tables
  the index gives once. Documents with no records are listed with their outcome.
- `data/documents/{ST}/{decision}.{mod}.{digest}.json`: a document's records folded back
  into its rows. The fields every record of the document shares are given once, and each
  row lists the construction types and locations it applies in, so expanding the rows
  gives back exactly the records (`tests/test_website.py` checks this). A file's name
  carries a digest of its content, so it never changes once written.
- `downloads/{ST}.{digest}.jsonl.gz` and `.parquet`: each state's record files, copied
  from the data set and listed in the indexes.

The site is an S3 bucket behind CloudFront, defined in `infra/` with Terraform. It lives in
its own AWS account (765826401107); the domain's hosted zone stays in the DNS account
(435951944217), where Terraform writes the certificate's validation records and the
site's aliases through a second provider. `www.` redirects to the bare domain.

`.github/workflows/website.yml` deploys after each successful refresh run, on pushes to
main that change `web/` or the build, and on demand. It builds from the latest data
release with `--gzip`, which writes the data files gzipped for S3 to serve with
`Content-Encoding: gzip` (CloudFront compresses nothing over 10 MB, which `all.json` is).
Document files and downloads are cached for a year and everything else for a minute; it
uploads new ones first, then the indexes and pages, and deletes stale ones last.
It authenticates through GitHub's OIDC provider to a role that can only list, write and
delete objects in the bucket, and that trusts only jobs in the repository's `website`
environment, whose deployments are limited to main. Other jobs can mint OIDC tokens too
(the fix agent's, for Anthropic), but their tokens name a branch, not that environment.

One-time setup:

1. Log in to the AWS CLI profiles `gfc-data` (the website account) and `gfc-dns` (the
   DNS account).
1. Create the Terraform state bucket:

   ```bash
   aws --profile gfc-data s3api create-bucket \
     --bucket usdol-wage-determinations-terraform-state
   aws --profile gfc-data s3api put-bucket-versioning \
     --bucket usdol-wage-determinations-terraform-state --versioning-configuration Status=Enabled
   ```

1. Apply. Creating the distribution takes several minutes, and the apex and `www`
   records fail to create if the zone already has A or AAAA records for those names.

   ```bash
   cd infra && terraform init && terraform apply
   ```

1. Create the repository's `website` environment, limited to the main branch (Settings,
   Environments). The workflow names the bucket and role itself, since neither is secret.

## Legacy Review

The 4,855 legacy-layout documents are all superseded, so their text never changes. Rather
than add more parser rules for forms that turn up in a few of them, each one is reviewed
against its source, and the corrections are kept in the repository and applied by the
pipeline. Misreads of legacy text are corrected this way, not with new legacy-only parser
rules; a misread shared with the flat layout still gets a general fix in the parser.

Every legacy document was reviewed between 2026-12-13 and 2026-12-18.
[`legacy-reviews/history/`](legacy-reviews/history/README.md) records how, with the per-state
results, the grading, the owner's decisions and how to redo a review that a parser change
breaks.

Each document is read by two independent model readers. The first checks every rate block
against the parsed records and writes a list of edits
([`legacy-reviews/BRIEF.md`](legacy-reviews/BRIEF.md)). The second judges each proposed
edit against the source, confirming or rejecting it, and adds any it finds missing
([`legacy-reviews/CONFIRM.md`](legacy-reviews/CONFIRM.md)). The document's edits are the
confirmed ones in order, then the missed ones. An edit sets fields on the records it
matches, drops them, or adds copies of them with some fields changed, matching records by
field values (`rate_identifier`, `location.county` and so on) rather than by position.

The readers work in `data/legacy-review/<STATE>/` (gitignored), over a data set
`refresh.py` has run on:

```bash
uv run tools/build-review-files.py CT20260001.1   # NAME.source.txt, NAME.records.json, NAME.summary.txt
uv run tools/apply-review.py CT20260001.1 --check # applies NAME.edits.json (and NAME.confirm.json) and validates
uv run tools/carry-review.py CT20260001.1 CT20260001.0   # reuses a review for another modification
uv run tools/write-review.py CT20260001.1 CT20260001.0   # promotes the agreed edits into legacy-reviews/
```

`carry-review.py` reuses one modification's review for another of the same decision when
the two parse the same: outside the rate blocks whose text differs, the records must match
apart from modification number, dates and `active` (and the welder record's survey date),
and inside them apart from wage, survey date and notes. It writes the other modification's
`edits.json` and appends the differing blocks, with the rates parsed from them, to
`carried-rates.txt` for a reader to check. If a check fails it writes nothing.

`write-review.py` writes `legacy-reviews/<STATE>/<decision>.<mod>.json`, holding the
source document's SHA-256 and the agreed edits, each with its `source_lines`, `reason` and,
for an edit resting on knowledge of where towns lie, `basis`. A document reviewed with
nothing to correct gets a file with no edits, as the record that it was reviewed.

`refresh.py` applies a document's review after parsing it and before checking and hashing
its records, so `records_sha256` and `changes.md` reflect the corrected records. Each
changed or added record is validated with the model; an added copy keeps the provenance
lines of the record it was copied from. A review whose digest doesn't match the document,
whose edit matches no record, or whose edits leave a duplicate record or one the model
rejects fails the document like a parse error (`ReviewError` in the manifest and
`failures.json`), so its records are never published half corrected or silently
unreviewed. A parser change that moves a reviewed document's records shows up this way.
A reviewed document with no flags is `reviewed` (`REVIEWED_VERIFICATION` in `refresh.py`), the
model's level for records whose document two independent readers checked against the source.

Connecticut's 45 legacy documents were reviewed first, as a pilot: 17 of them have
corrections, which take their records from 2,952 to 2,960. Massachusetts (8 of 25
documents corrected, 2,839 records to 2,834), New Jersey (29 of 76, 4,176 to 4,172) and
Colorado (11 of 30, 7,284 to 7,273) followed. Rhode Island's 9 and Delaware's 12 needed
no corrections, and New Hampshire's two of 33 fix labels only, leaving its record count as it was.
Indiana has corrections in 27 of 54 (26,581 records to 26,058), mostly remainder blocks
narrowed to the counties the other blocks of their craft leave. Kentucky's 122 and Maine's 50
needed no corrections, and Nevada's eight of 12 fix doubled parentheses in labels only.
Vermont's 14 of 48 drop the underscore the source prints at the start of some indented labels,
a print artifact the brief now names, leaving the records as many as they were.
Wisconsin's 11 of 45 mostly fix doubled parentheses in labels; WI20260011.0 also reads a
truck driver list's `WASHINGTON` (not a decision county) as Washburn and leaves Adams to its
own laborer rate, and WI20260013.0 restores St. Croix, misspelled `CROX`, to a carpenter block,
leaving 9,670 records.
The 31 documents of American Samoa, the Northern Mariana Islands, Guam, Hawaii, the Virgin
Islands, the District of Columbia and Wyoming needed corrections only in four of the
District's, which fix a broken heading and a doubled parenthesis in two labels, leaving the
record counts as they were.
Alaska's five need corrections in three: two fix labels, and AK20260001.0 and AK20260005.0
map blocks priced north or south of the 63rd parallel or east of a meridian to boroughs,
dropping boroughs wholly outside the zone and giving those the line crosses the zone as their
area, which takes those two from 5,302 records to 4,444.
Of Puerto Rico's 40, only PR20260001.0 needs a correction, a doubled parenthesis in the sheet
metal worker's label, leaving the record counts as they were.
Of South Dakota's 46, 32 need the same correction: the parser doubles the parenthesis in two
operating engineer labels, `((1) Tower Crane)` and `((3) Hydro Crane; ...)`, and the record
counts stay as they were.
Of New Mexico's 54, 25 need corrections: 24 have the same doubled parenthesis in operating
engineer labels, and NM20260033.0's survey block had five rows written for Bernalillo alone
priced in Sandoval, Torrance and Valencia too, which have rows of their own, taking it from 79
records to 64.

Of Louisiana's 67, only LA20260008.0 and LA20260008.1 need corrections: three crane rows
written for East and West Baton Rouge were priced in all 23 parishes, and West Baton Rouge isn't
in the decision, so each keeps them for East Baton Rouge alone, going from 404 records to 338.

Of South Carolina's 67, 22 need corrections, all but one in classification text the source
garbles: 15 survey blocks wrap `Cement/Stone` mid-word in the mason tender row, and six
`SUSC2017` blocks print an underscore before their indented labels (`_Backhoe`). The other,
SC20260002.0, adds heavy and highway records for `Laborers: (Concrete & Building)`, where
`Building` is the job, not a type, and gives the truck driver rows their weekly health and
welfare footnote, going from 363 records to 369.

Of Maryland's 67, only MD20260043.0 needs a correction: its survey block wraps `SCREED` onto
a line of its own, so the parser read that row with no classification and the
`SKID STEER (Bobcat)` row after it without its `POWER EQUIPMENT OPERATOR` heading.

Of California's 65, 54 need corrections, which take them from 115,393 records to 119,872.
Most price operating engineer premiums the source gives in prose: `ENGI0003` prints only
Area 1 rates and gives Area 2 \$2.00 more, and `ENGI0012`'s `ENGINEERS ZONES` add \$1.00 or
\$2.00 in named counties, so each Area 2 or zone county, or county part, gets its own records
at the printed rate plus the premium (two rules the brief now states). Dredging rows, which
the header puts under heavy construction, are kept for heavy only, and the rest are areas,
labels and holidays.

Of New York's 138, 40 need corrections, mostly `Remainder of county` and town-list areas;
NY20260002's two modifications drop zone and county rows written for other counties, taking
each from 2,018 records to 1,950.

Of Arizona's 53, 15 need corrections, taking them from 2,405 records to 2,455. The bricklayer
and drywall finisher rows priced by radius zone from central Phoenix keep only the zones a
county reaches (measured on the Census county boundaries) and give a county a zone crosses
that zone as its area. The ironworker and electrician rows that give their zones as premiums
in their notes get a record for each zone a county reaches, as the flat modifications do. The
rest are Navajo Indian Reservation areas, crane rows' doubled parentheses and `Central Ave,`
read for `Central Ave.`.

Of Missouri's 80, only MO20260001's two modifications need corrections, taking each from 5,874
records to 5,884: the painter block covering the City of Booneville gets Cooper County records
with Booneville as their area, and the ironworker row naming `RANDLOPH` takes Randolph County
whole.

Of Iowa's 81, four need corrections. IA20260003.0, the sewer and water treatment plant
decision, goes from 6,016 records to 995: its city rows (`Carpenters (COUNCIL BLUFFS)`) leave
the counties they don't name, and each `ALL OF THE STATE ... except` row drops the counties
another row of its job prices whole, keeping the rest as `Remainder of county`. IA20260028.0,
the state-adopted heavy and highway zone schedule, goes from 4,722 to 3,080, as each county
keeps only the zones its definitions give it. IA20260038.0 gives two sheet metal rows their
Route 30 areas in Clinton County, and IA20260061.0 makes `Remainder of county` the area of a
Louisa County carpenter row whose northern part another block prices. The flat layout reads
the city rows itself (`set_place_scopes` in the parser).

Of Nebraska's 82, 38 have corrections, taking them from 7,972 records to 7,575. In 36 of them the
electrician rows priced by miles from the Lincoln post office keep only the zones a county
reaches, with a zone the county only partly lies in as its area. In the other two the source
misspells a county: NE20260028.0's mechanic rate (`Cass Couty`) leaves the three counties it
wasn't written for, and NE20260033.0's grader rate (`Wagne Coutneis`) gets Wayne County.

Of Utah's 83, 15 have corrections, all to classification text and none moving a record count:
parentheses the parser doubled in operator and laborer rows, and a `Trackhoe` the source
breaks across two lines.

Of Oklahoma's 84, seven have corrections, each a doubled parenthesis in a truck driver row.

North Dakota's 89 need none.

Of Oregon's 87, six have corrections, taking them from 7,427 records to 8,970. OR20260001.0 and
.1, the statewide highway decision, get records for the zone premiums of their electricians,
laborers and truck drivers, with the distances the flat parser uses (its operating engineer
and cement mason zones stay in the notes). In OR20260081.0 the dredging zones are in road
miles from Portland; a road is never shorter than a straight line, so a county leaves the
zones it is too far away for. The others give part-county electrician rows their area.

Of Montana's 91, 62 have corrections, taking them from 7,127 records to 7,182. Most are the
parser's doubled parentheses in operator, laborer, electrician and truck driver rows. The
truck driver rows paid by distance from the center of seven cities get a record for each zone
their county reaches, as the flat modifications do; zones measured in road miles stay in the
notes. MT20260007.0 and MT20260008.0 split Roosevelt County by the Fort Peck Indian
Reservation, and an MT20260075.0 electrician block headed `Lewis, Clark` covers Lewis and
Clark County.

None of North Carolina's 98 needs a correction; they hold 13,768 records.

Of Ohio's 105, three have corrections, leaving the 10,637 records the same in number. The
electrician rate for buildings over four units in OH20260024.0 and OH20260025.0 gets the
townships it is limited to as its area, and an internal USDOL remark comes out of
OH20260064.0's pipefitter classification.

Of Illinois's 110, 18 have corrections, taking them from 28,970 records to 28,626. Most drops are
blocks that name no counties beside blocks of the same job that do: CARP0237-020 in
IL20260001, ASBE0017-001 in IL20260002 and CARP0270-015 in IL20260017.0 and .1 keep only the
remaining counties. IL20260017's ironworker rate for bridges, locks and dams on the
Mississippi River keeps the five counties on the river. The others give a county's part as its
area.

Of Minnesota's 124, 11 have corrections, taking them from 13,748 records to 13,751. Four
residential decisions that cover or exclude an Indian reservation give that limit as the area
of the counties that hold it. MN20260007.0's sheet metal rate, which excepts only the eastern
part of Meeker County, gets the decision's other five counties, and MN20260021.0 splits Benton
County's electricians at Highway 25. The rest are the parser's doubled parentheses.

None of West Virginia's 112 needs a correction; they hold 5,644 records.

None of Tennessee's 135 needs a correction either.

Nor do any of Alabama's 167, which hold 7,471 records.

Of Kansas's 150, only KS20260001.0 has corrections, and they leave its 9,708 records as many:
its two carpenter rates split Morris County at Highways 56 and 177, so each gives the county its
part as the area.

Of Washington's 125, 30 have corrections, taking them from 8,372 records to 9,491. Most are zone
pay measured in radius miles from city halls, priced as Idaho's is; the laborers' blocks of
WA20260001, which print their western base points above the zones and an eastern schedule after
them, are measured from every base point at the western premiums, as the flat layout reads them
(#56). WA20260001's hod carriers east of the 120th meridian give Chelan, Douglas and Okanogan
that line as their area, and the rest are the parser's doubled parentheses and parts of Benton
and Okanogan counties.

Of Idaho's 146, 74 have corrections, taking them from 5,349 records to 5,466. Nearly all are zone
pay measured in radius miles from Spokane, Pasco, Lewiston or other base points, which now gives
each county a record for each zone it reaches, priced with the parser's own zone functions and
the Census county distances. ID20260024.0 and ID20260051.0 give Idaho County's part north or
south of the 46th parallel as its area.

Of Arkansas's 172, only AR20260130.0 has a correction, the parser's doubled parenthesis on a
grader operator, which leaves the state's 6,211 records as many.

Of Mississippi's 178, only MS20260002.0 has corrections, and they leave its 1,066 records as
many: its survey rate for Washington, Adams and Warren counties excludes the metropolitan areas of
Greenville, Natchez and Vicksburg, which now give each county its area.

Of Michigan's 174, 67 have corrections, taking them from 23,830 records to 22,586. Nearly all the
drop is in the statewide MI20260001, whose truck driver block `TEAM0247-010` prices only its two
areas' nine counties and whose operator block `ENGI0324-004` prices none in the Upper Peninsula,
where `ENGI0324-007` does. Many decisions give a county its part as the area (Fort Custer, the
townships an electrician rate covers in Iosco, Ogemaw and Roscommon, Menominee south of County Road
K, the University of Michigan in Washtenaw), and the rest are the parser's doubled parentheses
around laborer group numbers.

Of Florida's 236, five have corrections, taking them from 13,422 records to 10,314. Two dredging
decisions divide the state at the Aucilla River: FL20260002 covers Florida excluding the land west
of it, so it drops the 15 counties wholly west, and FL20260140 covers only that land, so it drops
every county wholly east. Jefferson, which the river bounds, stays in both with the source's
wording as its area. FL20260015.0 gives Hendry County its part of an electrician rate, west of a
line from Highlands County to Collier County.

Georgia's 189 needed no corrections; most are single-county highway or building surveys, and its
12,630 records stand as parsed.

Pennsylvania's 241 have seven latest modifications with corrections, taking them from 4,990 records
to 4,992, and their reviews carry to twelve earlier modifications. Most give a county the part a
block prices as its area: Bucks County towns on ironworker rates, Tobyhanna Army Depot in Monroe,
Rostraver Township in Westmoreland, Warren's Columbus and Freehold townships, and Red Rock Air Base
in Sullivan. PA20260018.3 also drops Lehigh County from a carpenter block that doesn't name it and
adds the counties an electrician block names that the parser missed.

Texas's 290 have 44 with corrections, taking them from 2,851 records to 2,848. Most are the parser's
doubled parentheses on the numbered crane operator rows of `ENGI0178-005`. TX20260201.0 and
TX20260213.0 drop an asbestos worker rate from counties its block doesn't name, the single-county
Chambers and Liberty decisions give the plumber rows priced east and west of the Trinity River that
side as the area, and TX20260194.0 adds the crane operator row for Borden and Dawson counties that the
parser read as Crane County (#61).

Virginia's 232 have one correction, in the statewide VA20260001.0 and .1: the parser left the rows
of its `SUVA1994-008` survey block without the seven paid holidays its footnote a lists. The
14,144 records of the two stand as many, with the holidays added.

### Reviewing a state

`tools/review-status.py ST` reads the manifest, `data/legacy-review/ST/` and
`legacy-reviews/ST/`, and prints each document's stage, the next batch of names for each
stage and two cross-checks over every document with agreed edits. It keeps no state of its
own, so a state can be worked over several sessions. Each decision's latest legacy
modification (its lead) is read in full; its other legacy modifications are carried from
it. A session repeats these steps until every document is done:

1. Run `review-status.py ST`.
1. `build`: `build-review-files.py` on the names listed.
1. `first read` and `second read`: one Sonnet agent per document with the prompts below,
   as background agents, about 10 at a time. Readers get no git or network and write only
   their own files.
1. `carry`: `carry-review.py LEAD SIBLING` for each pair listed. When it refuses, run
   `build-review-files.py SIBLING`, which puts the sibling under `first read`.
1. `build carried`: `build-review-files.py` on them, then `apply-review.py NAME --check`.
1. One Sonnet agent checks the rows in `carried-rates.txt` against the blocks printed
   beside them and writes `carried-rates.checked.md`; the status says when the listing is
   newer than the check.
1. Look at each cross-check line in the source. A block whose paragraph over its rates
   names part of a place (a parenthetical, an exception, towns, a zone) but with no record
   carrying an area and no edit, or a block of a job leaving a county whole beside blocks
   of the same job (headings compared in the singular) giving it an area, is usually a
   missed area (a block naming no towns beside town lists covers the towns they leave). Write a real one into the second reader's
   `missed` list, or the carried `edits.json`.
1. When the status shows nothing but `promote` and `done`, run `write-review.py` on every
   `promote` name, `refresh.py --offline-index data/dataset/index.json --states ST` (only
   the state's edited documents should move, nothing should fail), `pytest` and
   `ruff check`, and commit the state at once, so a half reviewed state is never published.

```text
Work in the repository at <repo>. Read legacy-reviews/BRIEF.md and follow it exactly for document NAME = XX20260001.1 (files in data/legacy-review/XX/). Write only XX20260001.1.edits.json and XX20260001.1.review.md there. Do not touch git or any other file.
```

```text
Work in the repository at <repo>. Read legacy-reviews/CONFIRM.md and follow it exactly for document NAME = XX20260001.1 (files in data/legacy-review/XX/). Write only XX20260001.1.confirm.json there. Do not touch git or any other file.
```

Split a very large document (over about 100 rate blocks) among several first readers by
block range and concatenate their edit lists.

## Automatic Fixes

`.github/workflows/fix-parse-failures.yml` has a coding agent (Claude Code, run by
Anthropic's [claude-code-action](https://github.com/anthropics/claude-code-action)) attempt
the parser fix for one `parse-failure` issue. It starts:

- after each successful refresh run, on the oldest open `parse-failure` issue the refresh
  workflow filed that no run has attempted, so at most one issue per refresh. Issues filed
  with the built-in `GITHUB_TOKEN` start no workflows, which is why it follows the refresh
  run rather than the label.
- when someone with write, maintain or admin access adds the `parse-failure` label to an
  issue that the bot or another such person opened.
- when dispatched by hand with an issue number.

Each issue is attempted once: the workflow labels it `autofix-attempted` before the agent
starts. Dispatch with `retry` set to attempt it again. Runs queue one behind another.

The workflow has four jobs:

1. `guard` picks the issue, checks who asked and labels the issue.
2. `agent` restores the latest `data-*` release (`tools/restore-dataset.bash`), runs the
   current parser over it as a baseline, and runs the agent with a read-only token, a turn
   limit, a spend limit (`MAX_TURNS` and `MAX_BUDGET_USD` at the top of the workflow) and a
   60 minute timeout. It holds no API key: the action exchanges the job's GitHub OIDC token
   for a short-lived Anthropic access token. Its changes leave the job only as a patch file.
3. `verify` applies the patch to a clean checkout, refuses it if it touches anything outside
   the paths below, then runs `ruff`, `pytest` and `refresh.py --offline-index` over the
   restored data set. It has a read-only token, no secrets and no cache.
4. `land`, the only job that can write, applies the patch again, reruns the path and code
   checks (`tools/autofix.py`), and never runs the patched code. It lands the fix, opens a
   pull request, or comments.

A fix may change only `tools/parse_document.py`, `tools/build_records.py`, `README.md`,
`CLAUDE.md` and `.py` or `.txt` files under `tests/`, other than `tests/documents/`,
`tests/test_published_records.py` and any `conftest.py`. It may not delete files or change
file modes. Anything else, `legacy-reviews/` included, rejects the patch.

The fix lands on the default branch without review, as a commit by `github-actions[bot]`,
and the issue is closed, when all of these hold:

- `ruff check tools/ tests/` and `pytest` pass, with no test skipped or lost.
- Every document the issue names now parses.
- No published record in `wage-determinations/` changes (`test_published_records.py` passes).
- No other document newly fails to parse, is newly flagged or has records that change, in a
  rerun of the whole data set from the latest release before and after the patch.
- `CLAUDE.md` is unchanged.
- The changed Python uses no import, attribute name, dunder name or builtin such as `open`
  or `getattr` that its file didn't already use. A new test file may use what the existing
  tests use, apart from the HTTP client and the pipeline's I/O modules.
- The default branch hasn't moved since the run started.

When the checks pass but one of the others doesn't, the workflow pushes a branch
`autofix/issue-N-...` and opens a pull request that closes the issue when merged, and the
issue stays open until then. A typo in a rate or fringe of the source document counts as
fixable when other documents in the data set show what was meant: the agent adds the
correction to `SOURCE_CORRECTIONS` with its row in the Data Issues table, and it lands like
any other fix. When the agent reports a gap in the record model or a source error nothing
backs a reading of, can't fix it, or the fix fails the checks, the workflow comments with
what it found and labels the issue `needs-human`. Comments quote the agent's own report as
unverified text.

Pushes and pull requests made with `GITHUB_TOKEN` don't start `test.yml`, so the checks run
inside this workflow. To run CI on one of its pull requests, close and reopen it.

Before turning it on:

1. In the Claude Console, set up
   [workload identity federation](https://platform.claude.com/docs/en/manage-claude/workload-identity-federation):
   a GitHub Actions issuer, a service account, ideally in its own workspace with a spend
   limit, and a federation rule matching this repository's default branch
   (`repo:grey-flannel/usdol-wage-determination-data:ref:refs/heads/main`). Put the rule,
   organization, service account and workspace IDs in the workflow's `Attempt the fix`
   step; they are identifiers, not secrets. If the exchange is refused, the `agent` job
   fails, and the issue, already marked attempted, is labelled `needs-human`.
2. Under Settings, Actions, General, allow GitHub Actions to create pull requests. Without
   it, the review path comments a link to compare the branch instead.
3. Leave the default branch open to pushes from `github-actions[bot]`. If branch protection
   or a ruleset blocks them (required reviews, status checks or signed commits), every fix
   goes to a pull request instead.
4. Let the refresh workflow publish a release with `index.json`; releases made before it
   was added lack one, and the workflow stops without it.

## Manual Pipeline

1. Fetch: `create-wage-determinations.py` takes decision numbers and walks modification
   numbers 0, 1, 2 and so on, requesting each from the SAM.gov API until one is missing.
   Responses are cached on disk by [cachier](https://github.com/python-cachier/cachier).
   If SAM.gov has no copy, the script falls back to a local file in `data/documents/`.
2. Save: the raw text of each document goes to
   `data/documents/<STATE>/<decision>.<mod>.txt`.
3. Parse: `parse_document.py` reads the publication date, counties and construction
   types from the header, then splits the rate blocks into job classifications and
   wages. The effective end date comes from the publication date of the next
   modification. SAM.gov has published two layouts, and the parser handles both (see
   Document Layouts).
4. Expand: each document becomes one record per construction type, county and job that
   the job's rate applies to, validated against the model. `build_records.py` does this and,
   like `parse_document.py`, does no I/O.
5. Write: records land in `data/wage-determinations/<STATE>/<decision>.<mod>.json`, as
   an object keyed by `<decision>.<mod>` whose value is the list of records.
6. Review: compare the parsed rows with the source document by hand
   (`check-wage-determination.py`).
7. Publish: copy the verified files into `wage-determinations/<model-version>/`
   (`copy-wage-determinations.bash`).

A document that fails to parse is logged and skipped, so read the console output.

## Output

- `data/` is gitignored scratch space: the SAM.gov index, downloaded documents and
  working JSON. The exception is the handmade documents listed under Data Issues.
- `wage-determinations/<model-version>/` is the published deliverable, one JSON file per
  verified decision and modification. The folder name is the version of the model
  package that produced it. Older version folders are deliberately kept, so a parser
  change that breaks something shows up when you diff the new folder against an old one.
- `schema/wage-determination.json` is the JSON Schema (draft 2020-12) for a single
  record, generated from the model.

## Usage

Create records for one or more decision numbers, as a comma-separated list or a file
with one decision number per line:

```bash
uv run tools/create-wage-determinations.py TX20220249,TX20230249
uv run tools/create-wage-determinations.py data/decision-numbers.txt
```

Print the parsed rows for each modification and open the source document in Sublime
Text, again taking either a list or a file:

```bash
uv run tools/check-wage-determination.py TX20220249
```

Validate a record file against the model, which prints `Validated` or the error:

```bash
uv run tools/validate-record.py data/wage-determinations/TX/TX20220249.1.json
```

Check for parser regressions by running the tests, which rebuild every record file in
the newest published folder from its source document in `tests/documents/` and compare
byte for byte. They make no network calls: `active` and the effective end date come from
SAM.gov rather than the document, so the tests take them from the published records,
and the lookup of the superseding document that sets the end date is not tested. Run
them after any parser change and before publishing. CI runs them, with ruff, on every
push and pull request:

```bash
uv run pytest
```

Promote verified records to the published folder. This script has no arguments: it
names the folder after the installed model version and copies a hard-coded list of
files, so edit the list to publish more decisions. It also copies each published record's
source document into `tests/documents/`, where the tests need it, so commit those too:

```bash
tools/copy-wage-determinations.bash
```

Export a record file as CSV. The header is the model's `TUPLE_COLUMNS` and each row its
`model_dump_tuple`:

```bash
uv run tools/write-to-csv.py wage-determinations/0.9.1/TX20220249.1.json TX20220249.1.csv
```

Copy the JSON Schema from the model repository, at the tag of the installed model version, after
upgrading the model:

```bash
uv run tools/get-json-schema.py
```

Check the code with:

```bash
uv run ruff check tools/ tests/
```

Check a legacy parser change against the flat-layout successors of the same decisions.
A legacy modification's rate blocks mostly reappear unchanged (same identifier and survey
date) in the next flat modification, so the counties and construction types each block
and row covers should agree. The script reads the documents of a data set (by default
`data/dataset/documents`), prints counts of agreeing blocks and rows and of each kind of
disagreement, and with `--details` writes every disagreement to a JSON file. SAM.gov's
flat conversion has defects of its own (cut-off rows, dropped header paragraphs), so read
the source before blaming either side:

```bash
uv run tools/compare-flat-successors.py --details disagreements.json
```

Four more scripts support bulk work and exploration:

- `get-index.py` downloads the full SAM.gov search index to `data/index.json` (about
  76 MB) and takes no arguments.
- `download-documents.py` bulk-downloads the raw documents listed in the index into
  `data/documents/`, skipping files that already exist. It takes an optional
  comma-separated list of decision numbers, for example
  `uv run tools/download-documents.py TX20220249,AZ20240039`.
- `get-records.py` and `get-summaries.py` are ad-hoc exploration scripts with hard-coded
  inputs.

## Document Layouts

- Legacy layout, through early 2026: footnotes, zone differentials and group definitions
  sit in their own paragraphs under each rate block.
  - A row's scope is read from its own text and the paragraph between the block's
    identifier and its rates, as if the paragraph were folded into the row the way the flat
    layout folds it, with the same county and construction type rules (below). Indented
    lines over a group of rows (`BUILDING CONSTRUCTION:` over `GROUP 1`) count for each
    row under them, as does a construction type heading ending in a colon at the rows' own
    depth (`(BUILDING CONSTRUCTION:)` over `GROUP 1`, `GROUP 2`). A heading naming only
    construction types limits the rows under it to those the decision has, even as a list
    without `CONSTRUCTION` (`BUILDING & RESIDENTIAL`), and a row back at the margin
    starts a new classification. An indented
    line between two lines at the margin, ahead of the row they make up, is the middle of its
    classification (`HIGHWAY/PARKING LOT STRIPING:` over `Truck Driver (Line Striping`, indented, over
    `Truck)`). Depth is counted from the block's first line under `Rates Fringes`, so rows
    printed at the same depth as the first (`Tile finisher` over `Tile setter`, both
    indented two spaces) are rows of their own. Indented rows
    right under a row at the margin share its classification. An indented row's text goes
    in parentheses after the classification with its own parentheses kept (`POWER
    EQUIPMENT OPERATOR (Hoist (Single Drum), Forklift (under 20 ft, ...))`). Indented text
    printed right under a row at the margin, up to a blank line, a footnote or the end of the
    block, belongs to that row and goes in parentheses after its classification, as the flat
    layout keeps it: a group's jobs (`Laborers (Group 1)` over `Erector & Installer (fences,
    guardrail & barrier); Flag persons ...`) or a limit on its work (`PLUMBER` over `Excludes
    HVAC Pipe Installation`). It is read for scope like the rest of the row, so county
    headings over town lists (`LITCHFIELD COUNTY Plymouth Township; MIIDDLESEX COUNTY Chester,
    ...`) limit the row to those counties. Text that runs straight into a rate row or a line
    at the margin is a heading over that row or the start of its classification instead. A row that names counties of
    its own (`LABORER (Jefferson County)` under `Jefferson and Washington Counties`) covers
    those counties rather than every county the paragraph names, even counties the
    paragraph leaves out, since a paragraph is sometimes written for the block's other rows
    only. A row that only excludes counties narrows the paragraph's list, and a row for the
    `REMAINING COUNTIES` takes the paragraph's counties that the block's other rows of the
    same classification don't name. In a block that prices more than one area, a row that
    names one area (`AREA 2`, or `(A-1)` for an area defined as `A-1 AREA:`) takes that
    area's definition (`AREA 2:`, `Zone 2 - Monroe and Washtenaw`, a bare `ZONE A` over a
    county list) from the paragraph, the classification over the rows or the footnotes, when
    it names a county of the document or the remaining counties (`Zone 5 - Remaining
    Counties in Michigan`, which are those the other zones of the classification don't
    name). A row for a list of areas (`Area 1, 2, and 3`, `ZONES 1, 2, & 3`) takes every
    listed area defined by county, and a county split between them is covered whole. An area
    defined in several places is the sum of them, and a definition under a
    county's own heading (`ELDORADO COUNTY: Area 1: North Central part Area 2: Remainder`)
    is that county's part, which becomes its `location.area`. A county none of the
    definitions places keeps every area's rows, with no area, when the paragraph names it
    outside them, or when the block names no counties outside them and no other block gives
    the county a row of the same classification (compared without the area name): SAM.gov
    cuts some definition lists short, as in California's landscape operators, while a block
    for one region (`SHEE0104-001` beside `SHEE0104-007` for Fresno) doesn't spread over the
    counties other blocks cover. `THE REMAINING COUNTIES ARE SPLIT BETWEEN AREA 1 AND AREA 2`
    heads the split counties' own definitions and makes no area the remaining counties. A
    block that prices one area (`"AREA 1" WAGE RATES ARE LISTED BELOW`,
    with area 2 paid more) covers every county it names, and a county split between areas
    gets its part in that area (`ELDORADO COUNTY: Area 1: North Central part`) as its
    `location.area`. Construction
    types given county by county (`BROOME (Building, Heavy, and Highway) and CHENANGO
    (Heavy and Highway)`) are left to the header, whose `BUILDING CONSTRUCTION PROJECTS FOR
    BROOME COUNTY ONLY` takes building out of the other counties; types after the plural that
    ends a list (`ORANGE, ULSTER, AND SULLIVAN COUNTIES (HEAVY & HIGHWAY)`) are the whole
    list's and limit the row. Counties the paragraph
    places in another state (`Brooke and Hancock Counties in West Virginia` in an Ohio
    decision) are left out. A county named only as the home of some places (`the Townships
    of Warren & Mt. Pleasant and the Village of Dillonvale in JEFFERSON COUNTY`) gets those
    places as its `location.area`, and a county whose part the paragraph names after the
    list (`*PORTION OF PACIFIC COUNTY NORTH OF A STRAIGHT LINE ...`) gets that part. A list of counties stands even when the paragraph goes
    on to counties placed only by where they lie (`COUNTIES OR PARTS OF COUNTIES EAST OF
    THE 120TH MERIDIAN`). A row whose text and paragraph name only other counties of the
    state (`DAVIESS & MARTIN COUNTIES` in a decision for Crawford and Perry) is dropped, on
    the same terms as a flat-layout row (below). Anything else unclear leaves the row in every county and
    construction type of the document.
  - A heading over a block's rates that names no county of the decision (`NORTH OF THE 63RD
    PARALLEL`, `Line Construction`, `Natural Gas Pipeline Construction Only`, `Township of
    Brighton`), and a name written ahead of a county list (`NEW ORLEANS AREA - ASCENSION, ...
    PARISHES`, `LOWELL CHAPTER`), goes in parentheses after each row's classification, as
    the flat layout keeps it, so rows that differ only by their heading can be told apart.
    A heading naming only construction types the decision doesn't have (`BUILDING` over an
    electrician rate in a heavy and highway decision) is kept the same way, and the rows keep
    every construction type of the document. Where a block, in either layout, also has rows
    naming the decision's own types, its rows naming only types the decision lacks (`Painters:
    (BUILDING CONSTRUCTION)` beside `Painters: (HEAVY & HIGHWAY CONSTRUCTION)` in a heavy and
    highway decision) are dropped instead. A row naming no type counts as the decision's own
    only when it prices the job the other row is a kind of in that row's counties (`PAINTERS:
    CATTARAUGUS, CHAUTAUQUA & ERIE COUNTIES` beside `PAINTERS:, BUILDING CONSTRUCTION: BRUSH
    AND ROLLER (ERIE COUNTY)`). Headings that only name the decision's
    construction types, area definitions, paragraphs stating an
    amount (which go to `notes`), pointers like `SEE AREA DESCRIPTIONS BELOW`, `STATEWIDE` and
    the survey revision notice are left out. Where the heading names part of a place and no
    kind of work, and the row covers one county, it is also that county's `location.area`; a
    pay zone measured in miles (`Zone 1 (0-25 radius miles)`) isn't part of a county and
    stays in the classification only. Group numbers in a classification (`(1) Tower Crane`)
    are kept, as the flat layout keeps them, and a colon ending an indented row (`GROUP 1:`)
    is dropped.
  - A fringe is a `+` list of amounts and percentages of the rate, in either order and
    with or without a dollar sign (`9.75+13.25%`, `21.25%+$8.50`, `.80+8 1/2%`). Amounts
    are added up, as are percentages. A weekly fringe (`838.45/WK`) goes to
    `wage.fringe.periodic`. Rates and fringes mistyped in the source (`30..93`, `1148`)
    are corrected from a table shared with the flat layout (see Data Issues).
  - Every row carries the block's text below its rates (footnotes, group and zone
    definitions, premiums) in `notes`, as the flat layout folds it into each row. The paid
    holidays and any vacation contribution on every hour worked are read from it, as for
    the flat layout, for a row whose fringe refers to a footnote (`32.23+A`, `13.40+a`, or
    just `A`) and for every row of a block where no fringe names a letter, since the text
    then governs the whole block. A row without a letter in a block where other fringes
    have one (`19.16` beside `19.58+a`) may not be governed by the footnote, so it carries
    it as notes only. Amounts the footnote pays by the day, week or month (`A: $36.40 PER
    DAY & 450.00 PER WEEK`) go to `wage.fringe.periodic`, but only under a letter the
    fringe names. A footnote that adds money to every hour, like Nevada's savings account,
    applies to every row of its block even without a letter. A block ends only at the
    full-width line of dashes between blocks, so text set off by a shorter one (California's
    crane groups and area descriptions) stays in it.
  - A paragraph over the rates that states an amount or a percentage (`"AREA 2" RECEIVES
    AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1 RATES`, `THE RATE FOR EACH GROUP SHALL BE 90%
    OF THE BASE RATE`), and a footnote or the group definitions printed on the lines right
    after the last rate with no blank line between (`a. Employees will be paid $.50 per hour
    more while working in tunnels`, `LABORERS CLASSIFICATIONS: GROUP 1: Brakeman, ...`), go in
    every row's `notes` too. Both are conditional, so nothing is read
    from them.
  - The footnotes in the published decisions (elevator vacation splits and holidays,
    zone pay, Virginia and Missouri holidays) are hard-coded by state in
    `parse_document.py`. Those rows keep that reading of the holidays and vacation split,
    and carry the footnote text in `notes` like any other row. The Virginia and Missouri
    holidays apply only to a block with a holiday footnote, since survey blocks for the
    same crafts have none. The elevator split applies to the classification in any case
    (`Elevator mechanic`); the holiday tables only to the upper-case rows they were checked
    against, so a mixed-case row (`Truck drivers`) keeps the reading of its own footnote.
- Flat layout, from the 2026-05-18 modifications on: everything about a rate is folded
  into the classification text ahead of it, in upper case. The parser takes it apart:
  - Footnote text moves to the record's `notes`, from the first footnote, holiday,
    vacation, premium pay or zone pay heading on (`FOOTNOTE A -`, `A. PAID HOLIDAYS:`,
    `HOLIDAY PAY:`, `ZONE PAY:`, `CRANE PREMIUMS:`, `DEPTH PAY (SURFACE DIVING):`, `BOOMS
    AND/OR LEADS (HOURLY PREMIUMS):` and the like), together with the list letter in front
    of it. A `(NOTE: ...)` inside a job list that goes on after it (`LAWN MOWERS (NOTE:
    ... GROUP 2); GUYWIRING, STAKING, ...`) stays in the classification, and a sentence
    about the holidays that opens the parenthetical ahead of `PAID HOLIDAYS:` (`(ANY
    EMPLOYEE WHO WORKS THREE DAYS IN THE WEEK IN WHICH A HOLIDAY FALLS ...`) goes to the
    notes with it. A colon or semicolon left on the end of the classification is dropped.
    The paid holidays it names go to `wage.fringe.holidays`, allowing for common
    misspellings such as `VETERN'S DAY`, and a heading closed by a semicolon (`FOOTNOTE;
    PAID HOLIDAY; ELECTION DAY`). Where a holiday list could be read either way, the
    reading that favors the worker is taken, so that underpayment is flagged even at the
    cost of a false positive, and the limit stays in `notes`: a list headed as observed
    (`THE FOLLOWING HOLIDAYS SHALL BE OBSERVED:`, `6 Observed Holidays: ... Employees who
    work on a holiday shall be paid at a rate of double ...`) or whose pay carries an
    attendance condition (`TO RECEIVE HOLIDAY PAY, THE EMPLOYEE MUST WORK THE DAY BEFORE
    CHRISTMAS EVE ...`) is recorded as paid, a part day (`THE AFTERNOON OF THE DAY BEFORE
    CHRISTMAS`, `4 HOURS ON GOOD FRIDAY`) is recorded as its holiday, both holidays of a
    choice (`VETERAN'S DAY (OR THE DAY AFTER THANKSGIVING ...)`) are recorded, and where a
    footnote gives alternative lists with nothing saying which applies the holidays of
    every list are kept. `THE LAST SCHEDULED WORKDAY PRIOR TO CHRISTMAS` is recorded as
    Christmas Eve, the model's closest value, and the last day before Christmas and New
    Year's Day as the two eves. A holiday the list marks unpaid (`DAY AFTER THANKSGIVING
    (UNPAID)`) is left out. Premium
    schedules without a heading stay in the classification.
  - A footnote giving a 6%/8% vacation credit split at 5 years of service produces two
    records, as it does for the legacy elevator mechanics, labelled with the footnote's
    own wording (`6 months to 5 years`, `Less than 5 years`). A credit with a third tier
    (4%/6%/8%) stays in `notes`. A single vacation contribution on every hour worked
    (`VACATION: EIGHT PERCENT (8%) OF THE STRAIGHT TIME RATE`) goes to
    `wage.fringe.percentage`.
  - Nevada's `SAVINGS ACCOUNT OF $5.55 SHOULD BE ADDED TO THE BASE RATE`, paid on every
    hour, is added to `wage.fringe.fixed`, and the footnote stays in `notes`. Amounts added
    to the rate for some kinds of work (`$2.00 ADDED TO BASE RATE FOR ALL HAZARDOUS WASTE
    WORK`) stay in `notes` only.
  - California's operating engineers (`ENGI0003`) print only Area 1 rates, and each row
    they apply to says `"AREA 2" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1 RATES`
    and describes the areas (piledrivers and steel erectors, which the areas don't cover,
    don't). Area 1 counties keep the printed rate. A county split between the areas keeps
    it with its Area 1 part as `location.area`, and gets a copy at the printed rate plus
    the premium, `AREA 1` changed to `AREA 2`, with its Area 2 part. A county named in
    neither area gets the copy too, and one wholly in Area 2 gets only the copy. SAM.gov
    cuts some descriptions off (`ELDORADO Area 1: North Central Area 2:`); a missing part
    is written `Area 2 portion` (or `Area 1 portion`). The legacy modifications get the
    same records from their reviews.
  - Zone pay measured in straight-line miles from named base points (`ZONE B: 61-75
    MILES- BASE RATE PLUS \$2.00 PER HOUR` from central Phoenix, `ZONE 2 - \$1.00` from
    the nearest of a list of Washington city halls, `ADD 9%` from Gallup) is priced county
    by county. Each county gets a record for every zone it reaches, at the printed rate plus
    that zone's premium, with the zone in place of the row's own zone label or after the
    classification. A county more than one zone reaches has the zone as `location.area`,
    and one wholly past the first zone loses the printed rate. Where a block prints a row
    for each zone (`IRONWORKER, REINFORCING ZONE 2 - ... 10 TO 50 MILE RADIUS OF UNION
    HALL`), each row keeps only the counties its zone reaches. A county counts as reaching
    a zone within 2 miles of it. The distances come from `tools/county_distances.py` (see
    Data Issues). Zones in road miles, measured to the worker's home, paid by the day, or
    from a base point the table doesn't have stay in `notes` only. The legacy modifications
    get the same records from their reviews.
  - A footnote amount paid by the day, week or month with no condition (`A. $456.70 PER
    WEEK, PLUS $67.10 PER DAY`, `PENSION: $182.20 PER WEEK`) goes to
    `wage.fringe.periodic`, and the footnote stays in `notes`. The amount has to open a
    footnote item or follow another such amount. Pay for some work or some days (`SEWER
    CLEANERS SHALL RECEIVE $4.00 PER DAY`, `$30.00/PER DAY` zone pay, `NOT TO EXCEED
    $14.00 PER DAY`) stays in `notes` only.
  - Rates the block says are per day (`AMOUNTS IN "RATES' COLUMN ARE PER DAY`, California's
    divers) get `wage.unit` `day`, in either layout. Massachusetts' `GROUP 8 AND GROUP 9
    ARE PER DAY WAGES`, over rates that look hourly, and Washington's sandhog rate per
    shift are left as they are. A legacy rate written under the block's rows without a
    dotted leader or fringe (`DIVERS - $250.00 per day`) is a row of its own, per day, with
    no fringe.
  - Counties (or Louisiana parishes) named in the classification limit the records to
    those counties, as do `EXCLUDING ... COUNTY`, `REMAINING COUNTIES`, `REMAINDER OF STATE` and `ALL
    AREAS OF THE STATE NOT LISTED`. Misspelled county names, including swapped letters (`TOULMNE`)
    and `ST. CLARE` for St Clair, are matched when they sit in a list of counties, and so is a
    county name cut off at the end of a row. A worse misspelling (`KICKING` for Licking,
    `YANDOT` for Wyandot, `PUTNMAN` for Putnam) is matched when the list leaves no doubt: it
    is joined to a county by list punctuation alone, or ends a list in `COUNTIES`, or stands
    alone before `COUNTY` (`CHOCKTAW COUNTY ONLY`, `MIIDDLESEX COUNTY Chester, Clinton`); it names no county of any state; and one decision county is closer
    to it than any other, within two edits (one for a four-letter name). Job words beside a
    county list (`PAINTERS: BRUSH (JEFFERSON, ...` in a decision with Rusk) don't count. County names used
    as landmarks (`THE EL PASO/PUEBLO COUNTY LINE`, a boundary description in
    parentheses) or as part of a place name (`THE CITIES OF ... FORT MADISON`, `THE
    TOWNSHIPS OF WARREN & MT. PLEASANT`, `THE ISLANDS OF LAKE ERIE`, `THE STATE OF IOWA`, `THE
    NORTH BOUNDARY LINE OF WAHKIAKUM COUNTY`) don't limit anything, and nor do names inside job text (`JACKSON OR
    ANY OTHER SIMILAR TAMP`, `BARBER-GREENE`, `CEMENT MASON`, `MASON TENDER`), zone pay schedules, an item-level limit in
    a job list (`ASPHALT RAKER (ONLY IN MONMOUTH COUNTY);`, or on the last item at the end of
    the row) or an excluded kind of work
    (`DOES NOT INCLUDE BUILDING CONSTRUCTION IN MERCER COUNTY`). `ST. LOUIS (CITY AND
    COUNTY)` names both St Louis and St Louis City. `REMAINING COUNTIES` means the
    counties the same classification's other rows in the block don't name (rows for other
    zones or areas, `ZONE 1` and `ZONE 5`, count as the same classification), or failing
    that, the counties the craft's other rows don't name. A county the other rows cover
    only some places of (`LIVINGSTON (Townships of Brighton, ...)`) stays among the
    remaining ones; one they cover all but some places of (`CLINTON COUNTY (EXCEPT THE
    CITY OF CLINTON)`) doesn't. A rate block that names no counties at all, beside blocks of
    its craft that price the same classification for named counties, covers the remaining
    counties too (`ROOFER` in `ROOF0119-005` beside `ROOF0042-005`'s `Roofers: Roofer` for
    Dearborn, Ohio and Ripley), even where that takes the higher of two rates from a county.
    Only rows of the same job count, with plurals, a repeated word and a vacation split's
    suffix set aside, and a group number counts with the jobs the block's footnotes put in
    it, so Massachusetts' wrecking laborers (`LABO1421-002`, `Group 1: Adzeman, Wrecking
    Laborer`) aren't the general laborers' `Group 1`. Only rows covering every construction
    type the block's row does count. A block that says it is statewide (`Statewide`,
    `(STATEWIDE)`) and a block beside another job of its craft (`MILLWRIGHT` beside
    `CARPENTER`) keep every county.
  - A row whose county list names only other counties of the state, because its rate block
    was written for a wider area (`CEMENT MASON/CONCRETE FINISHER (DAVIESS & MARTIN
    COUNTIES)` in a decision for Spencer County), is dropped. The list has to say it is a
    list of counties, and a row that names a decision county anywhere, lists towns, or
    names counties only to place a boundary or a pay note is kept. A document whose every
    row is dropped fails. The state's counties are the ones named in any header in the
    data set, kept in `tools/state_counties.py` and rewritten from the data set with
    `uv run tools/write-state-counties.py`.
  - A document that prices `WELDER` itself gets no extra no-wage welder row from the
    `WELDERS - Receive rate prescribed for craft` note.
  - `BUILDING CONSTRUCTION`, `HEAVY & HIGHWAY` and the like limit the records to those
    construction types, unless they qualify one item of a semicolon-separated job list
    (`LABORERS (BUILDING);`). A list ending in `CONSTRUCTION` names every type in it
    (`BUILDING, HEAVY AND RESIDENTIAL CONSTRUCTION`). A type closing a list of kinds of work
    after `other` (`bridges, wind turbines, subterranean & other marine and heavy construction
    work`) names work, not types, and leaves the row every type. Header lines such as `Excludes Building Construction in
    COLUMBIA, FULTON, GREENE & MONTGOMERY Counties`, `Building Construction Projects
    (excluding Amador County only)` and `Except Scott County` take construction types
    or whole counties out.
  - An independent city marked `*` in the header county list (in either layout) loses the asterisk, or is
    named `Roanoke City` when a county of the same name is also listed. The record's
    `location.county_fips` tells the two apart either way: a name with the asterisk gets the
    Census code of the independent city (`Henrico and Richmond*` gives Richmond city, 51760,
    not Richmond County, 51159). The cities a legacy header names under its county list
    (`Including the independent city of Alexandria*.`) are read as listed with the asterisk,
    as the decision's flat-layout header lists them. A county list
    with something that can't be a county name, or the same county twice, fails the
    document.
- In either layout, a parenthetical right after a county in a row's scope
  (`AMADOR (SOUTH OF SAN JOAQUIN RIVER)`, `ORANGE (Excluding the town of Tuxedo)`) goes to
  that county's `location.area`, as written. A parenthetical after the plural that ends a
  list (`EL DORADO AND PLACER COUNTIES (LAKE TAHOE BASIN ONLY)`) goes to every county of
  that list without a detail of its own, unless it names a county itself; the list goes
  back only through commas and `AND`, so `PLAQUEMINES PARISH, LAFOURCHE, ... PARISHES
  (West of ...)` leaves Plaquemines out. A lone county with its part after a comma
  (`NEWTON COUNTY, West of Highway #41`) gets that part, unless it names another county
  (`LAPORTE COUNTY, EASTERN PORTION OF PORTER COUNTY` is a list). A county named twice
  with different details, or once with and once without, gets no area, and nor does a
  detail cut off at the end of the row, `(CITY AND COUNTY)`, `(ENTIRETY)`, one that says
  what the county includes (unless a block of the same craft names the county excluding
  the same places: `WARREN (Including Columbus and Freehold twps)` beside `WARREN,
  (Excluding Columbus and Freehold twps)` gives the first block's Warren rows the area
  `Columbus and Freehold twps`), one that only
  names construction types (`BROOME COUNTY (BUILDING, HEAVY, AND HIGHWAY)`) and one after a
  county the row excludes (`EXCLUDES: ALLEGAN COUNTY (TOWNSHIPS OF ...)`).
  A detail the source never closes ends at a semicolon followed by another of the
  decision's counties (`BRISTOL (PORTION WITHIN 35 MILE RADIUS FROM BOSTON CITY HALL;
  MIDDLESEX (...); NORFOLK; ... SUFFOLK)`), so the counties after it stay in the row's scope;
  such a detail counts as cut off and gives no area. A part written after a whole list
  (`those areas of BARNSTABLE, BRISTOL, ... and PLYMOUTH COUNTIES situated INSIDE Boston
  Beltway (I-495) and North of Cape Cod Canal`) is the area of each county of the list, and
  `THE REMAINDER OF ULSTER COUNTY` gives Ulster that phrase as its area. A detail that names a
  kind of work and no place (`DUTCHESS COUNTY (Asbestos, lead, toxic and hazardous waste
  abatement and any other environmental related work)`) isn't an area.
- The header's limits on the whole decision (`Navajo Indian Reservation Only`, `Excludes
  elevated storage tanks`, `Heavy Construction (Does not include work on or pertaining to
  the Mississippi or Missouri Rivers ...)`) go to `restrictions`, as written, with
  paragraphs joined by a semicolon and a space. Lines that only name construction types or give their
  standard definitions, notes like the independent city key, additions like `including
  the independent city of Alexandria*`, and the exclusions already applied as scope are
  left out. Dredging counts as a construction type name where the header lists it as part
  of heavy (`Heavy (Heavy and Dredging)`); in a `Heavy Dredging` decision `DREDGING` is
  kept. A paragraph headed by a list of the decision's counties (`CRAWFORD, EFFINGHAM &
  JASPER COUNTIES:` over Illinois' heavy and highway definitions, or `BOONE COUNTY:`
  printed right under the county list) is kept as written, heading included, since it is
  written for those counties. Older documents' header ends at their first `Note:`.
- The Executive Order minimum wages a document's notice states (`Executive Order 13658
  ... at least $13.65 per hour ... from May 11, 2026, through December 31, 2026`, and the
  boxed tables of 2022 to 2025) go on every record of the document as `minimum_wages`,
  with the order, rate and dates. A year (`in 2025`) runs from January 1 to December 31.
  Documents without a notice, as in the territories, have none.
- Decision numbers start with SAM.gov's state code, which is the USPS code except for
  the Northern Mariana Islands (`CM`, written as `MP` in the records).
  - The classification keeps its scope text, so a rate that covers only some towns in a
    county still says so.

## Data Issues

- SAM.gov stores each document as a CSV field, wrapped in quotes with every quote inside
  doubled (`""AREA 1"" WAGE RATES`). The documents are kept as stored, and
  `unquote_document` undoes the quoting before parsing, so records read `"AREA 1"`; line
  numbers in `provenance.source_lines` still count lines of the stored document. 183
  documents quote some text twice (`""""SU""""`, `water pumps (under 3"""")`); a run of
  quotes of any length is read as one.
- AZ20240039 modifications 6 and 7 and CO20230022.3 are not on SAM.gov. Handmade copies
  are committed under `data/documents/` and used when SAM.gov has no document.
- Flat-layout documents no longer define their numbered areas (`TILE LAYER AREA 2`), so
  a rate that names only an area is written for every county in the document. The legacy
  modification of the same decision, which still has the definitions, is narrower.
- Flat-layout documents cut off some long classifications mid-word, and fold percentage
  fringes into the dollar amount.
- Flat-layout documents print some rate rows twice in a block (KS20260122.2 prints
  `ENGI0101-002`'s drill rig caissons operator on two lines). `refresh.py` keeps the
  first of records identical in every field and counts the rest in the manifest entry's
  `duplicate_records`. The 2026-12-19 data set had 9,205 such records in 260 documents,
  most of them in Kentucky, Michigan and Kansas.
- Legacy-layout statewide decisions (`Counties: New York Statewide.`) list no counties.
  `refresh.py` gives such a modification the header counties of the decision's latest
  flat-layout modification that parsed, or failing that the SAM.gov index's counties for
  the decision, each once (the index names some twice, like St Joseph for MI20260158).
  `create-wage-determinations.py` doesn't, so it still skips them.
- A fringe percentage keeps three places, or four when the source gives that many, so
  a legacy `9.25%` is written as 0.0925.
- Paid holidays recorded include Inauguration Day (`INAUGURAL DAY`), Patriots' Day,
  Victory Day (`V-J DAY`), a floating day, personal days and the employee's birthday.
  The model holds a set of holidays, so `2 PERSONAL DAYS` is one Personal Day, with the
  count in `notes`, as are personal holidays earned over the year.
- Rates and fringes mistyped in the source are corrected from `SOURCE_CORRECTIONS` in
  `tools/parse_document.py`, in either layout. Each corrected record's `notes` end with
  `Corrected source typo: fringe written '1315' read as '13.15'.` (or `rate`), and the
  manifest entry of each document lists its corrections under `corrections`. Where
  nothing else in the data set backs the reading, the table says unconfirmed.

  | Documents | Rate identifier | Classification | Source | Corrected | Evidence |
  | --- | --- | --- | --- | --- | --- |
  | ID20260006.0 | SUID1989-001 | Plumber | `l.70` | 1.70 | Unconfirmed: a letter l for the digit 1; the flat ID20260006.1 prints 0.00 |
  | IN20260003.0 to .3 | BRIN0005-001 | Terrazzo finisher | `1315`, flat `1,315.00` | 13.15 | BRIN0003-001, BRIN0011-001 and BRIN0019-001 pay terrazzo finishers 13.15 at the same \$23.38 rate |
  | IN20260001.0 to .2 | PLUM0172-006 | Steamfitter | `23.23.03` | 23.03 | PLUM0172-001 and -002 pay 23.03 at the same \$44.93 rate; the flat IN20260001.3 prints 0.00 |
  | MI20260078.0, .1, MI20260080.0, .1 | ASBE0075-002 | Insulator | `30..93` | 30.93 | Unconfirmed: a doubled decimal point; the flat modifications print 0.00 |
  | MO20260031.5 | ROOF0002-014 | Roofer, Pike County | `2,285.00` | 22.85 | Every other ROOF0002 block dated 03/01/2026 (MO20260030, MO20260033, IL20260007 and seven more) pays 22.85 at the same \$41.60 rate |
  | MT20260068.1 | ENGI0400-008 | Power equipment operator group 1 | rate `2,347.00` | 23.47 | Modifications 0, 2 and 3 give 23.47 |
  | MT20260025.0 and ten other MT documents | ELEC0233-011, -014 to -016 | Alarms and computers | `11.36+625%` | 11.36+6.25% | ELEC0233-010 gives `6.25%+11.36` at the same \$23.90 rate |
  | MT20260059.1, MT20260062.1 | ELEC0233-011, -015 | Alarms and computers | `160.74` | 12.85 | SAM.gov's conversion added up the same 625%; ELEC0233-010, -014 and -016 give 12.85 at the same \$23.90 rate |
  | NJ20260020.0, NJ20260024.0, .1 | ELEC0102-017, -018 | Electrician, homes and small apartments | `40.5` | 40.5% | ELEC0102-016 gives 40.5% at the same rate, and the flat modifications 5.52, 40.5% of \$13.63 |
  | TX20260216.0 | PLUM0142-004 | Plumber | `1148` | 11.48 | Modification 1 and PLUM0142-002, -003 and -005 to -007 give 11.48 |

- Flat-layout documents drop the dollar amount of a legacy `21.25%+$8.50` fringe, and
  print 0.00 for a legacy fringe SAM.gov couldn't read (`30..93`, `l.70`,
  `838.45/WK`), so the legacy modification is the better source for those rates.
- County FIPS codes come from the Census Bureau's 2020 national county file
  (`tools/county_fips.py`, rewritten with `uv run tools/write-county-fips.py`), matched by
  name with case, spacing, punctuation, accents and the Census suffix ignored, plus a few
  renames and misspellings (`Wade Hampton`, `Northwest Artic`, `Peninsula & Lake`,
  `Luqillo`, `Washington, D.C.`). Names with no single code are left without one and the
  document is flagged: Alaska's `Valdez-Cordova`, `Wrangell-Petersburg`,
  `Skagway-Yakutat-Angoon` and `Prince Of Wales-Outer Ketchika`, since split; Virginia's
  `Bedford City`, `Clifton Forge` and `South Boston`, no longer independent cities;
  `Yellowstone National Park` in Montana, since merged into its neighbors; the Northern
  Mariana Islands' statewide `Mariana`; and Virginia's `James*` and `Charles*`, SAM.gov's
  misreading of James City and Charles City Counties as independent cities.
- County distances from zone pay base points come from the Census Bureau's 2020 county
  boundaries (1:500,000) (`tools/county_distances.py`, rewritten with
  `uv run tools/write-county-distances.py`). The table holds each county's nearest and
  farthest straight-line distance from each base point and, for each list of base points
  the documents use, the farthest any spot of the county is from its nearest point of the
  list. A base point is the Census 2020
  Gazetteer internal point of the town the source names. Where the source prints an
  address, or the town is too large for its internal point to stand for downtown (Phoenix,
  Tucson, Lincoln, Butte, Portland, Seattle, Spokane, Tacoma), the base point is the
  Census Geocoder's match for that address, or for the city hall, courthouse or main post
  office. Each point's source is recorded in the table. A new base point goes in
  `BASE_POINTS` in the writer, and a new list of them in `POINT_LISTS`; until then a county
  is priced by the smallest of the single points' farthest distances, which can give it a
  zone it doesn't reach.
- The counties of cities, towns and townships come from the Census Bureau's 2020 place and
  county subdivision code files (`tools/county_places.py`, rewritten with
  `uv run tools/write-county-places.py`). A flat row that names places and no county, such as
  `(TOWNSHIPS OF CANAJOHARIE AND MINDEN)`, is published for the counties they lie in, with the
  places as `location.area`. When a place isn't in the table, the row keeps every county.
- The scope rules are heuristics over free text. Check new decisions against the source
  before publishing them.

## References

- [usdol-wage-determination-model](https://github.com/grey-flannel/usdol-wage-determination-model)
- [Davis-Bacon and Related Acts FAQ](https://www.dol.gov/agencies/whd/government-contracts/construction/faq)
- [Form WH-347](https://www.dol.gov/agencies/whd/forms/wh347)
- [Open issues](https://github.com/grey-flannel/usdol-wage-determination-data/issues)

## License

The code in this repository is licensed under the MIT License. See the
[LICENSE](LICENSE.md) file for details. The published data, meaning the files in the
`data-*` GitHub releases and the records under `wage-determinations/`, is dedicated to the
public domain under [CC0 1.0 Universal](LICENSE-DATA.md).

This is not an official U.S. Department of Labor or SAM.gov publication, and it is not
affiliated with or endorsed by either. The document on SAM.gov governs. Records are
machine readings of those documents, and `verification` says how far each has been
checked. Some readings deliberately favor the worker and may overstate what is owed, the
holiday rules among them, and corrected source typos are marked in `notes`. The data is
provided without warranty of any kind.

Credit is requested and not required. Suggested wording: "USDOL wage determination data
from grey-flannel/usdol-wage-determination-data
(<https://github.com/grey-flannel/usdol-wage-determination-data>), parsed from documents
on SAM.gov." The source documents are U.S. government works.

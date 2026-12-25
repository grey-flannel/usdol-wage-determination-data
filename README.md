# USDOL Wage Determination Data

**Search the data at [usdolwagedeterminations.com](https://usdolwagedeterminations.com).**

This repository contains tools and data files for producing and manipulating USDOL
Davis-Bacon prevailing wage determination records. The tools scrape determination
documents from [SAM.gov](https://sam.gov), parse the fixed-width text, and write one
JSON record per construction type, county and job, shaped by the
[usdol-wage-determination-model](https://github.com/grey-flannel/usdol-wage-determination-model)
package. A daily job publishes every modification of every active decision as a GitHub
release (see Refresh Pipeline), which the website makes searchable (see Website).

To use the published data, see the [data dictionary](docs/data-dictionary.md), which
describes the release files and every record field and column.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) - package management and script execution

Install dependencies with:

```bash
uv sync
```

Note that every script must be run from the repository root, because paths such as
`data/dataset` are relative to the current directory.

## Refresh Pipeline

`tools/refresh.py` keeps a data set directory in step with SAM.gov. Each run:

1. Loads the previous `manifest.json`, documents and records from the directory. The published
   records are the data set: a document is parsed once, and its records are carried forward
   from release to release after that.
2. Fetches the index of active decisions from the SAM.gov search API. If the index can't
   be fetched in full, the run stops with a nonzero exit code.
3. Fetches every modification, 0 through the latest, of every active decision that isn't
   already held, latest modifications first, at about four requests a second with retries.
   A modification SAM.gov doesn't have is recorded as missing and only asked for again
   while it is the latest one.
4. Parses the documents it fetched, any that failed to parse before, and any `--reparse`
   names. Every other document's records are read back and checked against the manifest's
   hash of them; a mismatch stops the run. Only their `active` flag and effective end date
   can change. `active` is true only for the latest modification of a decision still in the
   index. A modification's effective end date is the publication date of the next
   modification held; for the last modification of a decision that has left the index it
   is the publication date of modification 0 of next year's decision, if held. Decisions
   that leave the index stay in the data set as inactive.
5. When the installed model's version differs from the manifest's, validates every record
   carried forward against it. No document is parsed again for it, and a record that isn't
   valid stops the run, so a model release that published records don't meet needs a
   migration first. A field the new version adds stays empty on them.
6. Runs structural checks on each document it parsed (see below) and writes the outputs. A
   document that fails to parse is recorded, tried again by the next run, and doesn't stop
   this one; the exit code is 0 unless the run itself broke. Nothing in the directory
   changes when it does, other than newly fetched documents and `index.json`.

```bash
uv run tools/refresh.py                       # data/dataset/
uv run tools/refresh.py some/dir --max-fetch 500
uv run tools/refresh.py --offline-index data/dataset/index.json   # index saved by the last online run, fetches nothing
uv run tools/refresh.py --offline-index data/dataset/index.json --reparse NY20260002.2,CT   # parse these again
uv run tools/refresh.py --offline-index data/dataset/index.json --reparse all   # what a parser change moves
```

A parser fix reaches only the documents parsed after it. To correct published records with
it, name them: `--reparse` takes a comma-separated list of documents (`NY20260002.2`),
decisions (`NY20260002`) or states (`NY`), and the refresh workflow takes the same list as
its `reparse` input when run by hand. An online run stops, rather than drop published
records, when a document it reparses fails. Legacy-layout documents are never parsed again
(see Legacy Documents).

`--reparse all` parses every flat-layout document, to test a parser change: run it before the
change and again after it, and the second run's `changes.json` lists what the change moved.
It matters even though published records stay as they are, since the next modification of a
decision mostly repeats the last one's rows. It works only with `--offline-index`, so it can
never become a release. Run it over a copy of the data set, or restore the directory after.

`tools/restore-dataset.bash DIR` fills a directory from the latest release. The work is
spread over processes, one state at a time each, `--workers` of them (one per CPU by default;
`1` starts none), and the outputs are byte for byte what one process writes. A run with
nothing new takes under a minute with 8 workers and reparsing everything about 2, at a peak
of several GB of memory across them.

The data set directory holds:

- `documents/<STATE>/<decision>.<mod>.txt`: the source text of every modification, as
  SAM.gov served it, kept as provenance.
- `manifest.json`: per decision, what the index last said about it; per modification, the
  outcome (`parsed`, `failed` with the error, or `missing`), the source SHA-256, publication
  date, `active`, end date, record count, a SHA-256 of its records, the check flags and the
  verification level, whether the document has a review (`reviewed`) and how many edits it
  holds (`review_edits`), and how many records were left out as exact copies of another
  (`duplicate_records`). `published_sha256` is the hash of its records exactly as published,
  which the next run checks them against. Also the run time, model version and the parser
  commit of the run (a record's own is in its `provenance`). `records_sha256`
  leaves out each record's `id`, `verification` and `provenance`, so it moves only when what the
  parser read from the document does, not with the parser commit or the checks' verdict.
- `index.json`: the active index as SAM.gov last returned it, which `--offline-index` can
  read back.
- `records/<STATE>.jsonl.gz`: the records, one JSON object per line, each valid against the
  model, in decision and modification order. Unchanged data gives byte-identical files.
  Each record carries its document's `verification` level and its
  `provenance`: the source document's SHA-256, its SAM.gov URL, the lines of the document
  it was read from as `source_lines` and the commit that parsed it as `parser_version`.
  `source_lines` is the first and last line, counted from 1, of the record's rate block:
  from the identifier line (`ELEC0011-004 06/01/2025`) through the block's last line
  before the dashed line under it, footnotes included. Records split from one row, like a
  record for each pay zone a county reaches, share its block. The welder record has the lines
  of the `WELDERS - Receive rate prescribed for craft` note, and the note's sentence, on one
  line without its `WELDERS -` lead-in, in `notes`.
- `records/<STATE>.parquet`: the same rows flattened into the model's `TUPLE_COLUMNS`, as
  `write-to-csv.py` writes them (dots become underscores), with dates, decimals, the
  periodic fringe totals, the holiday list and the two source line numbers typed.
  `minimum_wages` and `wage_fringe_vacation` are JSON arrays.
- `changes.json` and `changes.md`: what this run changed against the previous manifest:
  a new model version, decisions added or gone from the index, modifications added or missing, reparsed documents whose
  records changed, documents whose `active` flag or end date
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

A document with no flags is `validated`; with any, it stays `parsed`, the model's lowest
verification level. A legacy-layout document (published before 2026-05-18) is `reviewed`,
or `parsed` with a flag (see Legacy Documents). The manifest gives each document's
`layout`. Records are published either way, each carrying the level as `verification`. The
checks are:

- `index-counties` and `index-construction-types`: the header's counties (compared without
  case, periods or `Saint` spelled out, and with the index's `*` independent cities named
  as the parser names them) and construction types match the index. Only the latest
  modification is compared, since the index describes only that one, and only when it is
  parsed, so a flag stays on the document until it is parsed again.
- `classification-rate-text`: no classification holds the text of a rate line (a dotted
  leader, or a rate followed by a fringe), which would mean a row swallowed the next. Other
  dollar amounts are expected: premium schedules without a heading stay in the
  classification, and some classifications name contract values.
- `classification-length`: no classification is longer than 4,000 characters.
- `county-without-records` and `construction-type-without-records`: every header county
  (other than one a header line excludes outright) and construction type has a record.
- `county-fips`: every county with records has a Census FIPS code (see Document Layout), other
  than the Northern Mariana Islands' `Mariana`, which is the whole territory.
- `zone-base-points`: every list of cities that zone pay is measured from has exact distances
  in `tools/county_distances.py`. Without them a county can get records for a zone it doesn't
  reach. To clear the flag, add the list it names to `POINT_LISTS` in
  `tools/write-county-distances.py` and rerun that script.
- `lost-footnotes`: no priced row lacks holidays, or amounts per day, week or month, that every
  row of its job had in the decision's last legacy modification. The flag names the rate blocks
  whose footnote SAM.gov left out of a row and which have since been renewed or repriced, so the
  old amounts may no longer apply (see Data Issues for the ones that are restored). Only a person
  reading the union's agreement, or a later modification that prints the footnote, can settle it.

`.github/workflows/refresh.yml` runs the refresh daily and on demand. It restores the data
set (`tools/restore-dataset.bash`) from the latest release tagged `data-*`, without which it
stops, runs `refresh.py`, and when `changes.json` shows a change publishes a release tagged
`data-YYYY-MM-DD` (with `-2`, `-3` and so on for further runs that day) holding the record
files, the manifest, `index.json`, `changes.json`, `failures.json` and the documents archive, with
`changes.md` as the notes. It then runs `file_issues.py`, which files or updates one issue
labelled `parse-failure` per decision and error, matched to open issues by a hidden marker
so none is duplicated. More than 25 newly failing documents in one run get a single "format
changed" issue instead. Preview what it would do with:

```bash
uv run tools/file_issues.py data/dataset/failures.json --dry-run
```

The flags on active documents share one issue, labelled `flagged-documents`, whose text
always lists the current ones. A flag it hasn't reported gets a comment, which GitHub sends
to anyone watching the repository's issues. The next modification of a decision with the same
flags does not. Close the issue once its flags are seen; a new one reopens it.

To be told about new releases and problems, watch the repository on GitHub: Watch, Custom,
then Releases, Issues and Pull requests.

The workflow uses only the built-in `GITHUB_TOKEN`. GitHub disables scheduled workflows in
a repository with no activity for 60 days; re-enable it from the Actions tab if that
happens.

## Website

<https://usdolwagedeterminations.com> searches the latest data release by state, county,
construction type, classification and decision number, showing active modifications by
default, every modification on request, or the ones in effect on a date. A search that names
one county of a state also lists the rates that apply there, across decisions, with each
decision's restrictions. It is static: `tools/build_website.py` turns a data set into the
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

- The files of `web/`: the search page and its scripts, the About and 404 pages,
  `robots.txt` and the icon. The build fills in the search page's links to the states.
- `{state}/`, `{state}/{county}/` and `decisions/{decision}/`: static pages for search
  engines and for reading without the search, written by `tools/website_pages.py`. State and
  county pages show the active decisions. A decision's page shows its latest modification at
  an address that doesn't change with the next one, and stays, marked as no longer active,
  after the decision leaves the index. `sitemap.xml` lists them all, dated by publication.
- `feed.xml` and `{state}/feed.xml`: RSS feeds of the modifications published in the last 60
  days, also written by `tools/website_pages.py`. A state's feed has an item for each one; the
  national feed, since a day can bring over a thousand, has one for each state and
  publication date, with the count.
- `data/active.json` and `data/all.json`: each document's key, dates, verification,
  construction types, counties and classifications, the last two as positions in tables
  the index gives once. Documents with no records are listed with their outcome.
- `data/documents/{ST}/{decision}.{mod}.{digest}.json`: a document's records folded back
  into its rows. The fields every record of the document shares are given once, and each
  row lists the construction types and locations it applies in, so expanding the rows
  gives back exactly the records (`tests/test_website.py` checks this). `changes` lists the
  jobs repriced, added and removed since the modification before it, or since last year's
  decision for modification 0. The build works it out (`tools/document_changes.py`); it isn't
  in the data set. Documents in different layouts aren't compared. A file's name
  carries a digest of its content, so it never changes once written.
- `downloads/{ST}.{digest}.jsonl.gz` and `.parquet`: each state's record files, copied
  from the data set and listed in the indexes.

A CloudFront function (`infra/redirect-www.js`) serves each page's address from its
`index.html`, which `http.server` does too, and an address with no file gets `404.html`.

The site is an S3 bucket behind CloudFront, defined in `infra/` with Terraform. It lives in
its own AWS account (765826401107); the domains' hosted zones stay in the DNS account
(435951944217), where Terraform writes the certificate's validation records and the
site's aliases through a second provider. The site's earlier domain,
usdol-wage-determinations.com, and the `www.` name of each redirect to
usdolwagedeterminations.com with the path and query kept.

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

## Correcting a Record

`corrections.json` holds corrections to single published records, of either layout, for an
error a parser fix can't reach. Add one by the record's `id`, over a data set holding it:

```bash
tools/restore-dataset.bash data/latest
uv run tools/correct-record.py VI20260001.0-1b2c40aae86a0d50 wage.rate=7.35 \
  --reason 'Source line 20 reads 7.35' --dataset data/latest
```

It prints the record before and after, and writes nothing unless the result is valid under
the model. Commit the file, and the next refresh publishes the correction, updates the
manifest's hashes and lists it under `corrections` in the document's entry. A correction can
set or remove (`FIELD=null`) a record's own fields, but not add or drop a record or change a
field the whole document shares. Give `location.county` and `location.county_fips` together.
The record keeps its `id`, even where the corrected fields are ones the `id` was made from.

Every correction applies on every run, so leave it in the file: it then holds through a
`--reparse` too. Taking one out doesn't undo it. One that names no published record, as after
a reparse that changes the record's `id`, stops the run.

## Legacy Documents

SAM.gov published in an earlier layout until early 2026. The data set's 4,855 documents in
it, all dated January 2026 and all superseded, are final: `refresh.py` carries their records
forward like any others but never parses them again, and a new document in that layout fails
to parse. Between 2026-12-13 and 2026-12-18 two independent model readers checked each one
against its source, and the records carry their corrections.

The parser that read the layout, the corrections and an account of the reviews are in the
repository's history at the tag
[`legacy-parser`](https://github.com/grey-flannel/usdol-wage-determination-data/tree/legacy-parser/legacy-reviews/history).
To make the records over for a new major version of the model, work from there. To correct
one, see Correcting a Record.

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
`CLAUDE.md` and `.py` or `.txt` files under `tests/`, other than `tests/documents/` and
any `conftest.py`. It may not delete files or change
file modes. Anything else rejects the patch.

The fix lands on the default branch without review, as a commit by `github-actions[bot]`,
and the issue is closed, when all of these hold:

- `ruff check tools/ tests/` and `pytest` pass, with no test skipped or lost.
- Every document the issue names now parses.
- No other document newly fails to parse, is newly flagged or has records that change, when
  every flat-layout document of the latest release is parsed before and after the patch
  (`--reparse all`). The fix itself changes no published record.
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

## Parsing

`tools/parse_document.py` reads the publication date, counties and construction types
from a document's header, then splits the rate blocks into job classifications and
wages (see Document Layout). `tools/build_records.py` expands each document into one record per
construction type, county and job that the job's rate applies to, validated against the
model. Neither does any I/O; `refresh.py` fetches, writes and publishes.

`data/` is gitignored scratch space, where the data set lives by default.
`schema/wage-determination.json` is the JSON Schema (draft 2020-12) for a single record,
copied from the model repository.

## Usage

Run the tests, which make no network calls. They drive the pipeline end to end over real
documents in `tests/documents/` with SAM.gov faked, and check parsing with excerpts of
real documents. CI runs them, with ruff, on every push and pull request:

```bash
uv run pytest
```

The tests cover a few dozen documents. Regressions across the rest show up in a rerun of
the whole data set from the latest release (`refresh.py --offline-index ... --reparse all`,
see Refresh Pipeline), whose `changes.md` lists every document whose records moved. Run it
before committing any parser change.

Validate a record, one JSON object in a file, against the model, which prints `Validated`
or the error:

```bash
uv run tools/validate-record.py record.json
```

Export a release's record file as CSV. The header is the model's `TUPLE_COLUMNS` and each
row its `model_dump_tuple`:

```bash
uv run tools/write-to-csv.py NM.jsonl.gz NM.csv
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

## Document Layout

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
  - Vacation by length of service goes to `wage.fringe.vacation` as tiers: percentages of
    the rate (`8% ... FOR MORE THAN 5 YEARS OF SERVICE, AND 6% FOR 6 MONTHS TO 5 YEARS`),
    weeks or days off (`ONE WEEK VACATION AFTER 1 YEAR; 2 WEEKS VACATION AFTER 5 YEARS`) and
    dollars per hour (`SUCA1985`, whose legacy modification prints the rates as `2.00 + b`,
    so footnote b is on top of the listed fringe). The footnote stays in `notes`. A schedule
    that also depends on hours or days worked (`900 STRAIGHT TIME HOURS OR MORE IN 1
    CALENDAR YEAR`), or that doesn't pair every benefit with a range of service, gets no
    tiers at all. The [data dictionary](docs/data-dictionary.md) says how each wording is
    read. A single vacation contribution on every hour worked
    (`VACATION: EIGHT PERCENT (8%) OF THE STRAIGHT TIME RATE`) goes to
    `wage.fringe.percentage`.
  - Nevada's `SAVINGS ACCOUNT OF $5.55 SHOULD BE ADDED TO THE BASE RATE`, paid on every
    hour, is added to `wage.rate`, so that overtime is figured on it, and the footnote stays
    in `notes`. Amounts added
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
    is written `Area 2 portion` (or `Area 1 portion`).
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
    from a base point the table doesn't have stay in `notes` only.
  - A footnote amount paid by the day, week or month with no condition (`A. $456.70 PER
    WEEK, PLUS $67.10 PER DAY`, `PENSION: $182.20 PER WEEK`) goes to
    `wage.fringe.periodic`, and the footnote stays in `notes`. The amount has to open a
    footnote item or follow another such amount. Pay for some work or some days (`SEWER
    CLEANERS SHALL RECEIVE $4.00 PER DAY`, `$30.00/PER DAY` zone pay, `NOT TO EXCEED
    $14.00 PER DAY`) stays in `notes` only.
  - Rates the block says are per day (`AMOUNTS IN "RATES' COLUMN ARE PER DAY`, California's
    divers) get `wage.unit` `day`. Massachusetts' `GROUP 8 AND GROUP 9
    ARE PER DAY WAGES`, over rates that look hourly, and Washington's sandhog rate per
    shift are left as they are.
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
    Only rows of the same job count, with plurals and a repeated word set aside, and a group
    number counts with the jobs the block's footnotes put in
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
  - An independent city marked `*` in the header county list loses the asterisk, or is
    named `Roanoke City` when a county of the same name is also listed. The record's
    `location.county_fips` tells the two apart either way: a name with the asterisk gets the
    Census code of the independent city (`Henrico and Richmond*` gives Richmond city, 51760,
    not Richmond County, 51159). A county list
    with something that can't be a county name, or the same county twice, fails the
    document.
- A parenthetical right after a county in a row's scope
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
- A fringe percentage keeps three places, or four when the source gives that many, so
  `9.25%` is written as 0.0925.
- Paid holidays recorded include Inauguration Day (`INAUGURAL DAY`), Patriots' Day,
  Victory Day (`V-J DAY`), a floating day, personal days and the employee's birthday.
  The model holds a set of holidays, so `2 PERSONAL DAYS` is one Personal Day, with the
  count in `notes`, as are personal holidays earned over the year.
- Rates and fringes mistyped in the source are corrected from `SOURCE_CORRECTIONS` in
  `tools/parse_document.py`. Each corrected record's `notes` end with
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

- SAM.gov's conversion to the flat layout left some footnotes out of some rows, and cut rows
  off at about 500 characters, often inside a county list. `tools/january_rows.py` restores both
  from the decision's last legacy modification (January to May 2026), whose records are
  reviewed. A footnote's holidays, amounts per day, week or month and vacation percentage are
  restored only to a row with the same rate block, survey date, rate and job; a block renewed
  since gets a `lost-footnotes` flag instead. A county list, and the area of the county it stops
  in, is completed for the same rate block and job, renewed or not, since it is the local's territory, and only when January's list has
  every county that can still be read. Each restored record's `notes` say
  `Restored from NJ20260001.1: SAM.gov cut off the county list of ELEC0351-001 before or within this county.`
  or `Restored from AL20260001.0: SAM.gov left the footnote of SUAL1998-001 out of this row. It reads: ...`,
  and the document's manifest entry lists them under `corrections`.
- Flat-layout documents drop the dollar amount of a legacy `21.25%+$8.50` fringe, and
  print 0.00 for a legacy fringe SAM.gov couldn't read (`30..93`, `l.70`,
  `838.45/WK`), so the legacy modification is the better source for those rates.
- County FIPS codes come from the Census Bureau's 2020 national county file
  (`tools/county_fips.py`, rewritten with `uv run tools/write-county-fips.py`), matched by
  name with case, spacing, punctuation, accents and the Census suffix ignored, plus a few
  renames and misspellings (`Wade Hampton`, `Northwest Artic`, `Peninsula & Lake`,
  `Luqillo`, `Washington, D.C.`). A name with no single code is left without one and the
  document is flagged.
- Areas the documents name that the Census Bureau has since dropped keep the codes they had,
  which aren't in current Census tables (`RETIRED_COUNTIES` in `tools/dataset.py`, from the
  Bureau's [county changes](https://www.census.gov/programs-surveys/geography/technical-documentation/county-changes.html)):
  Alaska's `Prince Of Wales-Outer Ketchika` (02201), `Skagway-Yakutat-Angoon` (02231),
  `Valdez-Cordova` (02261) and `Wrangell-Petersburg` (02280), since split; `Yellowstone
  National Park` (30113) in Montana, since divided between its neighbors; and Virginia's
  `Bedford City` (51515), `Clifton Forge` (51560) and `South Boston` (51780), no longer
  independent cities.
- SAM.gov writes Virginia's James City and Charles City Counties as the independent cities
  `James*` and `Charles*`. The parser gives them their names back (`MISREAD_COUNTIES`).
  VA20260001 has `James City` in modification 0 and `James*` in modification 2; Charles City
  is the one county missing from that list of the whole state, which has `Charles*`.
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
`data-*` GitHub releases, is dedicated to the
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

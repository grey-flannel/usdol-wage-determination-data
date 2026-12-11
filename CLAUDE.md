# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Scrapes USDOL Davis-Bacon prevailing wage determination documents from SAM.gov, parses the fixed-width text into structured records, and publishes them: a scheduled workflow publishes every modification of every active decision as a GitHub release, and hand-verified records are kept in `wage-determinations/` as a regression baseline. The record shape is defined by the separate `usdol-wage-determination-model` package (Pydantic `WageDetermination`), pinned in `pyproject.toml`. The model lives in [grey-flannel/usdol-wage-determination-model](https://github.com/grey-flannel/usdol-wage-determination-model); change it there, not here.

## Commands

All tools are standalone scripts run from the repo root (paths like `data/...` are relative to cwd). Record building lives in `tools/build_records.py` (`create_wage_determinations`, no I/O) so the tests can call it.

```bash
uv sync
uv run ruff check tools/ tests/
uv run pytest                          # regenerates every record in the newest published folder offline and compares byte for byte; run after any parser change
uv run tools/refresh.py                # brings data/dataset/ up to date with SAM.gov; --offline-index FILE fetches nothing
uv run tools/file_issues.py data/dataset/failures.json --dry-run
uv run tools/compare-flat-successors.py --details out.json   # legacy vs flat-successor scope agreement over data/dataset/documents
uv run tools/create-wage-determinations.py TX20220249,TX20230249   # comma list or a file of decision numbers
uv run tools/validate-record.py <file.json>
uv run tools/write-json-schema.py      # regenerates schema/wage-determination.json from the model
uv run tools/write-to-csv.py <in.json> <out.csv>
tools/copy-wage-determinations.bash    # promotes verified records into wage-determinations/<model-version>/ and their documents into tests/documents/
```

Less-used helpers: `get-index.py` (pulls the full SAM.gov search index into `data/index.json`, ~76 MB), `download-documents.py` (bulk-downloads raw documents listed in the index), `check-wage-determination.py` (prints parsed rows and opens the source doc in Sublime for manual review), `get-records.py` and `get-summaries.py` (ad-hoc exploration).

## Refresh pipeline

`tools/refresh.py` is the automated path; `.github/workflows/refresh.yml` runs it daily, restoring the data set from the latest `data-*` release, publishing a new release when `changes.json` shows a change, and running `file_issues.py`. README.md's Refresh Pipeline section describes the data set layout, checks and workflow.

- All SAM.gov access goes through `SamClient` in `tools/sam_client.py`, which takes an `httpx.Client`. `tests/test_refresh.py` drives `refresh()` end to end through an `httpx.MockTransport` serving real documents from `tests/documents/` and, for a legacy statewide decision with its flat successor, `tests/statewide/`; keep new pipeline tests at that level.
- Pure logic lives in `tools/dataset.py` (end dates, structural checks, county normalization, change detection) and `tools/file_issues.py` (issue grouping and dedup); `refresh.py` does the I/O.
- `refresh()` parses each state's documents latest first, so a legacy statewide modification can take the header counties of its decision's latest parsed flat modification (`get_fallback_counties`, else the index's counties in the manifest's decision entry), passed as `fallback_counties` to `create_wage_determinations` and `check_document`.
- Every run reparses every document, so a parser change shows up in the next release's `changes.md` under records changed. Run `refresh.py --offline-index` over a seeded data set to see what a parser change moves across the corpus.
- The structural checks were tuned against the 4,234 latest modifications (17 flagged). A check that flags a large share of the corpus has stopped meaning anything; tighten it rather than accept the noise.
- `create-wage-determinations.py` is the manual path for the hand-verified set and shares `next_year_decision_number` with the pipeline.

## Automatic fixes

`.github/workflows/fix-parse-failures.yml` runs Claude Code on a `parse-failure` issue; README.md's Automatic Fixes section covers triggers, what it may change, when it lands and the owner's setup. Its prompt is in the workflow.

- The agent job has a read-only token and its patch is untrusted data. `verify` runs the patched code with no secrets and no cache; `land` can write but never runs it. Keep it that way: don't give the agent or verify jobs write permissions, secrets or the uv cache.
- `tools/autofix.py` holds the decisions (issue selection, eligibility, the path allowlist, the vocabulary check on changed Python, the verdict, comments) and uses only the standard library, so the workflow can run a copy taken before the patch with `python3 -I`. `tests/test_autofix.py` covers it.
- The vocabulary check sends a change to review when changed Python uses an import, attribute, dunder or risky builtin its file didn't use. It is a tripwire for code that reaches outside parsing, not a sandbox; when it misfires on a legitimate fix the result is only a pull request.

## Data flow (manual path)

1. **Fetch.** `create-wage-determinations.py` walks modification numbers 0, 1, 2... for each decision number, hitting `https://sam.gov/api/prod/wdol/v1/wd/{decision}/{mod}` (cached on disk via `cachier`) and stopping at the first missing one. Raw text is saved to `data/documents/{STATE}/{decision}.{mod}.txt`. If SAM.gov has no copy, it falls back to the local file, which is how the handmade documents work.
2. **Parse.** `tools/parse_document.py` holds all document parsing and has no I/O. Header regexes pull out the publication date, counties and construction types. `get_job_wages` returns `JobWage` rows and picks the parser by layout (`is_flat_layout`): legacy documents are split on rate identifiers and parsed line by line, with indented lines treated as subclassifications; flat documents (2026-05-18 on) have one long classification per rate, which is split into classification, footnote `notes`, holidays, and county and construction-type scope. The effective end date comes from the publication date of the next modification, or of the next year's mod 0.
3. **Expand.** Output is the cross product of construction types × counties × job wages, minus the combinations a row's scope or a header `Excludes ... Construction in ... Counties` line rules out, one model record per combination, validated by `WageDetermination`.
4. **Write.** `data/wage-determinations/{STATE}/{decision}.{mod}.json`, keyed by `"{decision}.{mod}"`.
5. **Publish.** Records that have been checked by hand against the source are copied into `wage-determinations/<model-version>/`, which is the deliverable. `copy-wage-determinations.bash` takes the folder name from the installed model version. Older version folders are kept. The source document of every published record is committed under `tests/documents/` as a test fixture.

## Parser conventions

- `data/` is gitignored, except for the handmade documents that aren't on SAM.gov (listed under Data Issues in `README.md`). Force-add new ones with `git add -f`.
- The legacy parser reads forms that recur across states in general code: block scope (below), the fringe grammar in `parse_legacy_fringe` (amounts and percentages in any order, `$` signs, fractions, footnote letters of either case), independent-city asterisks in the header, run-on construction type lists, and a fringe's footnote reference, which carries the block's text below its rates into `notes` (`get_legacy_footnotes`, `add_legacy_footnotes`). One-off quirks are tables keyed by state and rate identifier or classification prefix: `LEGACY_RATE_INCREASES`, `LEGACY_ZONE_NOTES`, `LEGACY_HOLIDAYS`, `VACATION_SUFFIXES` (applied in `apply_legacy_special_cases`, where a table's reading of a row's footnotes replaces the holidays and vacation split read from them, and `LEGACY_HOLIDAYS` needs a holiday footnote in the block), `LEGACY_FRINGE_CORRECTIONS` for source typos, each with the evidence for its one reading (another block or a later modification at the same rate), and `LEGACY_COUNTY_NAMES`. A form that shows up in many documents belongs in the general code, not in a table.
- Check a legacy parser change against the flat-layout successors: a legacy modification's rate blocks usually reappear unchanged (same identifier and survey date) in the next flat modification of the decision, whose rates, fringes (with percentages folded into the amount), holidays and scope should agree. `tools/compare-flat-successors.py` counts scope and holiday disagreements over a data set; run it before and after a change. SAM.gov's flat conversion has its own defects (it drops `+$8.50`, prints 0.00 for fringes it couldn't read, cuts long rows off, and drops some block paragraphs and area definitions), so read the source before blaming either side.
- Legacy scope reuses the flat-layout scope functions: `set_legacy_scope` builds a row text from the classification, the indented headings over the row and its own text, appends the block paragraph (`get_legacy_block_header`, narrowed to one area by `get_legacy_area_header`) in parentheses, and passes it to `get_county_scope` and `get_construction_type_scope`. Header prose that limits construction types by county is read by `get_legacy_header_exclusions`. Keep legacy-only rules in those functions and fix a misread shared by both layouts in the shared function.
- Flat-layout rows need no per-document cases: scope, holidays, the vacation split and its labels come from the row text. `split_notes` cuts the row at the first `NOTES_MARKER` heading, taking a list letter or open parenthesis in front of it (`NOTES_LABEL`), and gives a trailing county list back to the classification. Add new heading forms to `NOTES_MARKER` only when they can't be job text, and check the corpus for what moves. `get_holidays` records only holidays that are certainly paid in full, dropping part days and either/or choices; keep it that way rather than guessing. Likewise `UNCONDITIONAL_ADDITION` moves money into `wage.fringe.fixed` only for Nevada's savings account wording, which has no condition; premiums added to the rate for some kinds of work stay in the notes. `tests/test_row_text.py` covers row text with real rate blocks. The scope functions (`get_county_scope`, `get_construction_type_scope`) are deliberately conservative, since a wrongly dropped county is worse than an extra record. When one misfires, tighten the pattern rather than adding a per-decision exception, and rerun every decision in the affected states to see what else moves.
- County names in row text are matched through `find_county_mentions`, which skips names in landmark or place-name text (`get_reference_spans`, the `FORT`/`STATE OF` lookbehinds in `county_pattern`) and in parentheticals that detail part of a county (`get_detail_span`). `get_county_scope` then keeps only mentions that read as list items (`is_listed_county`), drops item-level limits in job lists (`qualifies_job_list_item`) and names inside excluded work (`get_exclusion_spans`). `resolve_remaining_counties` groups by the classification within the rate block first and by craft (identifier prefix) only as a fallback. `COUNTY_WORD` covers Louisiana's parishes; use it rather than a literal `COUNTY` in new patterns.
- `names_only_other_counties` drops a flat-layout row whose explicit county list names only counties of the state outside the decision. It tells a county from a word with `STATE_COUNTIES` in `tools/state_counties.py`, the union of every header county list in the data set, written by `tools/write-state-counties.py` (rerun it after a refresh brings in a new state or a renamed county). It errs toward keeping a row: any mention of a decision county, a list of towns, a county after a preposition (`CORNER OF HIGHLANDS COUNTY`) or a county word going on to a pay note keeps it. A document left with no rows fails rather than publishing nothing.
- `check_counties` fails a document whose header county list holds junk or repeats a name, so a header regex that overreaches shows up as a failure rather than as records for junk counties. `tests/test_scope.py` covers header and scope parsing with small excerpts of real documents under `tests/scope/`.
- Both parsers raise when a rate line isn't accounted for (legacy: rows parsed vs `.$ ` dotted leaders, which footnote text like `a.$500.00 per week` doesn't count as; flat: a rate outside a block or a dotted leader with no parsable rate), so a count mismatch means a parsing gap, not a missing table entry.
- The flat layout writes union average identifiers as `UAVGNY0002` and surveys from them as `SUUAVGAZ0006`; `normalize_rate_identifier` restores the hyphens the model requires. Survey and state-adopted identifiers with no sequence number (`SUWY2004`, `SAWY2025`) are valid as written. `tests/test_rate_identifiers.py` covers these.
- Footnote markers like `+a+b` on a rate line are unreliable: the same footnote can appear under a line with no marker. Trigger special cases on the footnote text in the rate block (as `has_vacation_footnote` does), not on the markers.
- `tests/test_published_records.py` rebuilds each record file in the newest `wage-determinations/` folder from `tests/documents/{decision}.{mod}.txt`, taking `active` and the effective end date from the published record, since both come from SAM.gov. The superseding-document lookup that finds the end date is not covered. CI (`.github/workflows/test.yml`) runs ruff and pytest on every push and pull request.
- A document that fails to parse is logged and skipped, so read the console output.
- CSV (`write-to-csv.py`) and Parquet (`refresh.py`'s `PARQUET_SCHEMA`) take their columns from the model's `TUPLE_COLUMNS`; Parquet types the non-string ones in `PARQUET_TYPES` and derives the periodic totals in `get_field`, and `tests/test_exports.py` checks both against `model_dump_tuple`. When the model adds a column that isn't a string, add its type; rerun `write-json-schema.py` after any model upgrade.
- `data/decision-numbers.txt` and `data/project-data.csv` list the target decisions.

## To-dos and known gaps

Record to-dos, parsing gaps, data problems and anything else that isn't being fixed right away as [GitHub issues](https://github.com/grey-flannel/usdol-wage-determination-data/issues), not in notes files or code comments. Check the open issues before starting related work, and comment on or close the ones a change resolves. Gaps that belong to the record shape go in the model repo's issues.

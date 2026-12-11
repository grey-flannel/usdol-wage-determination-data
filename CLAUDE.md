# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Scrapes USDOL Davis-Bacon prevailing wage determination documents from SAM.gov, parses the fixed-width text into structured records, and publishes verified records as JSON. The record shape is defined by the separate `usdol-wage-determination-model` package (Pydantic `WageDetermination`), pinned in `pyproject.toml`. The model lives in [grey-flannel/usdol-wage-determination-model](https://github.com/grey-flannel/usdol-wage-determination-model); change it there, not here.

## Commands

All tools are standalone scripts run from the repo root (paths like `data/...` are relative to cwd). There's no test suite.

```bash
uv sync
uv run ruff check tools/
uv run tools/create-wage-determinations.py TX20220249,TX20230249   # comma list or a file of decision numbers
uv run tools/check-regressions.py      # regenerates the newest published folder's records and diffs them; run after any parser change
uv run tools/validate-record.py <file.json>
uv run tools/write-json-schema.py      # regenerates schema/wage-determination.json from the model
uv run tools/write-to-csv.py <in.json> <out.csv>
tools/copy-wage-determinations.bash    # promotes verified records into wage-determinations/<model-version>/
```

Less-used helpers: `get-index.py` (pulls the full SAM.gov search index into `data/index.json`, ~76 MB), `download-documents.py` (bulk-downloads raw documents listed in the index), `check-wage-determination.py` (prints parsed rows and opens the source doc in Sublime for manual review), `get-records.py` and `get-summaries.py` (ad-hoc exploration).

## Data flow

1. **Fetch.** `create-wage-determinations.py` walks modification numbers 0, 1, 2... for each decision number, hitting `https://sam.gov/api/prod/wdol/v1/wd/{decision}/{mod}` (cached on disk via `cachier`) and stopping at the first missing one. Raw text is saved to `data/documents/{STATE}/{decision}.{mod}.txt`. If SAM.gov has no copy, it falls back to the local file, which is how the handmade documents work.
2. **Parse.** Header regexes pull out the publication date, counties and construction types. Rate blocks are split on rate identifiers (`ELEC0300-001`, `SUAZ2022-001`) and parsed line by line, with indented lines treated as subclassifications. The effective end date comes from the publication date of the next modification, or of the next year's mod 0.
3. **Expand.** Output is the cross product of construction types × counties × job wages, one model record per combination, validated by `WageDetermination`.
4. **Write.** `data/wage-determinations/{STATE}/{decision}.{mod}.json`, keyed by `"{decision}.{mod}"`.
5. **Publish.** Records that have been checked by hand against the source are copied into `wage-determinations/<model-version>/`, which is the deliverable. `copy-wage-determinations.bash` takes the folder name from the installed model version. Older version folders are kept.

## Parser conventions

- `data/` is gitignored, except for the handmade documents that aren't on SAM.gov (listed under Data Issues in `README.md`). Force-add new ones with `git add -f`.
- Per-document quirks are hard-coded by state and rate identifier in `apply_special_case_modifications` (zone pay differentials, holiday footnotes and similar) and `get_counties`. Add new special cases there rather than generalizing the parser.
- `validate_job_wages` compares the parsed row count to the number of `....$` rate lines in the document. When a special case turns one line into several rows, add the extra count to `num_experience_splits` for that decision number or parsing fails.
- Footnote markers like `+a+b` on a rate line are unreliable: the same footnote can appear under a line with no marker. Trigger special cases on the footnote text in the rate block (as `has_vacation_footnote` does), not on the markers.
- A document that fails to parse is logged and skipped, so read the console output.
- `write-to-csv.py` hard-codes a header that has to match the column order of the model's `model_dump_tuple`. When the model is upgraded, check both, and rerun `write-json-schema.py`.
- `to-do.md` (untracked) holds working notes on unsolved cases (OR, MI, IN, CA, NY group and county complexity, minimum wage executive order tables). `data/decision-numbers.txt` and `data/project-data.csv` list the target decisions.

# Grading brief: audit one legacy wage determination's final records

You are an independent auditor. A USDOL Davis-Bacon general decision (legacy fixed-width layout) was parsed into records and then corrected. Your job is to grade the corrected records against the source. Work only from the files in `data/legacy-review/grade/`. Do not open anything under `data/legacy-review/CT/` or `legacy-reviews/`, and do not use git, GitHub or the network. Write only `NAME.grade.md` in `data/legacy-review/grade/`.

## Files for document NAME

- `NAME.source.txt`: the decision as published. This is the truth.
- `NAME.records.json`: the final records, one per construction type x county x rate row.
- `NAME.summary.txt`: the same records grouped by rate identifier and row: rate and fringe, then per construction type the counties, with `[area]` after a county limited to part of it. Start here; go to the records file for holidays, notes and exact field values.

## Check every rate block, start to finish

A rate block starts at an identifier line (`CARP0326-017 05/05/2025`) and ends at the 64-dash line.

1. Every rate row is present once with the right `wage.rate` and fringe (dollars in `wage.fringe.fixed`, a percentage in `wage.fringe.percentage`).
2. Each row covers exactly the counties the source gives it: the header's county list, a paragraph or county headings over the rates, headings over a row, the row's own text, a county list printed under the rows, "remaining counties", areas or zones defined in the block. A block that names no counties, beside another block of the same craft pricing the same job for named counties, covers only the remaining counties.
3. Each row covers the right construction types: the header's `Construction Types:` line, header lines excluding a type in some counties, headings inside a block.
4. A county covered only in part (named towns, a line, "remainder of county") carries that part in `location.area`. A county covered whole has no `area`. A block listing towns covers only those towns even when the decision has one county.
5. `wage.fringe.holidays` holds the paid holidays the block's footnotes give the row.
6. `job.classification` is the job as written, with its heading and group. Source typos are kept as printed.

Accepted as they are, not findings: `active`, `effective`, `minimum_wages`, `county_fips`, `survey_date`; a `WELDER` record with no wage carrying the `WELDERS - Receive rate prescribed for craft ...` sentence; premiums, zone pay and group definitions kept in `notes`; a lone HEAVY or HIGHWAY word after a colon or comma not read as a type; extra records kept where the source is ambiguous (the project favors the worker).

## Grades

- CORRECT: nothing wrong.
- MINOR: text or notes problems that don't change who is paid what where (a garbled label, a missing area wording detail).
- WRONG: any missing or extra rate row, wrong rate or fringe, a county or construction type wrongly covered or missing, a missing area on a partly covered county, or wrong holidays.

## Output: `NAME.grade.md`

First line `GRADE: CORRECT|MINOR|WRONG`. Then the number of blocks checked, and one entry per finding: rate identifier, source lines, what the source says, what the records say, and the number of records affected. Keep it short. Your final message: the grade and a one-line list of findings.

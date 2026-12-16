# Review brief: correct one legacy wage determination's parsed records

You are checking the records a parser produced from one USDOL Davis-Bacon general decision (legacy fixed-width layout) and writing a list of edits that makes them right. Work only in `data/legacy-review/ST/` (ST is the first two letters of NAME). Do not use git, GitHub or the network, and do not change any file except the two you write.

## Files for document NAME

`uv run tools/build-review-files.py NAME` writes these from the data set before the review starts.

- `NAME.source.txt`: the decision as published. This is the truth.
- `NAME.records.json`: every record the parser produced, one per construction type x county x rate row.
- `NAME.summary.txt`: the same records grouped by rate identifier and row: rate and fringe, then per construction type the counties, with `[area]` after a county limited to part of it. Start here; go to the records file for holidays, notes and exact field values.

## What to check, block by block, start to finish

A rate block starts at an identifier line (`CARP0326-017 05/05/2025`) and ends at the 64-dash line.

1. Every rate row is present once with the right `wage.rate` and fringe (`wage.fringe.fixed` for dollars, `wage.fringe.percentage` for a percentage; letters like `+a` point at footnotes).
2. Each row covers exactly the counties the source gives it. Counties come from: the header's county list; a paragraph or county headings over the rates; headings over a row; the row's own text; a county list printed UNDER the rows; "remaining counties"; areas or zones defined in the block. A block that names no counties, beside another block of the same craft pricing the same job for named counties, covers only the remaining counties.
3. Each row covers the right construction types (`building`, `heavy`, `highway`, `residential`): the header's `Construction Types:` line, any header line excluding a type in some counties, and headings such as BUILDING or HEAVY & HIGHWAY inside a block.
4. A county covered only in part (named towns, north of a line, "remainder of county") carries that part in `location.area`, in the source's words, on one line. A county covered whole has no `area`.
5. `wage.fringe.holidays` holds the paid holidays the block's footnotes give the row. A list headed paid or observed counts as paid. Holiday names used by the model: look at how other records in the file spell them and use those spellings.
6. `job.classification` is the job as written, with its heading and group (`Power equipment operators: (GROUP 10)`). Only fix text that is plainly wrong (doubled parentheses, an internal USDOL remark, a missing label). Do not restyle.

## Rules of judgment

- When the source is ambiguous, favor the worker: keep the extra record. A wrongly dropped county or rate is worse than an extra one. Do not write an edit you are not sure of; put it in the review file under "Unsure" instead.
- These are accepted as they are, do not edit them: `active`, `effective`, `minimum_wages`, `county_fips`, `survey_date`; a `WELDER` record with no wage carrying the `WELDERS - Receive rate prescribed for craft ...` sentence; premiums, zone pay and group definitions kept in `notes`; a lone HEAVY or HIGHWAY word after a colon or comma not read as a type.
- Reread the source lines before writing each edit. Most documents need few edits or none; an empty list is a fine result.

## Output 1: `NAME.edits.json`

A JSON array (possibly `[]`) of edits, applied in order. `match` is a set of record fields, dotted paths, compared for equality; every record that matches all of them is affected. Use as few fields as pin down the records you mean (`rate_identifier`, `job.classification`, `location.county`, `construction_type`).

```json
[
 {"op": "set", "match": {"rate_identifier": "CARP0326-014", "location.county": "Tolland"},
  "set": {"location.area": "Bolton, Ellington, Somers, Tolland, Vernon"},
  "source_lines": "53-58", "reason": "Block names only these towns of Tolland County"},
 {"op": "drop", "match": {"rate_identifier": "ENGI0137-007", "location.county": "Ulster"},
  "source_lines": "475-483", "reason": "Block covers Dutchess only; Ulster is priced by ENGI0825-007"},
 {"op": "add", "match": {"rate_identifier": "CARP0326-017", "location.county": "Fairfield"},
  "each": [{"location.county": "Litchfield", "location.county_fips": "09005", "location.area": "Barkhamstead, ..."}],
  "source_lines": "68-85", "reason": "County list under the rows also names Litchfield"}
]
```

- `set`: sets fields on the matching records. A value of `null` removes the field.
- `drop`: removes the matching records.
- `add`: copies each matching record once per entry of `each`, with that entry's fields set on the copy. To add a county, match the same rows for a county they already cover (and so every construction type they cover), and set `location.county`, `location.county_fips` (take it from another record of that county in the file) and `location.area` (or `null` to clear a copied area).
- An edit whose `match` hits no record is an error, so copy field values exactly from the records file.
- If the copied records carry an `area` that belongs only to the county you copied from, set the new county's own area or `null`.

Then run `uv run tools/apply-review.py NAME --check` from the repo root (it applies the edits in memory and validates every record against the model) and fix your edits until it passes.

## Output 2: `NAME.review.md`

First line `EDITS: n`. Then: how many blocks you checked; one line per edit saying what was wrong; a section "Unsure" for anything you saw but did not edit, with source lines. Keep it short.

Your final message: the number of edits and a one-line list of them.

## Edits that rest on geography

A block may name towns and no county. If you know for certain which of the decision's counties every one of those towns is in, you may drop the block's records for the other counties and set the towns as the area, but add `"basis": "geography"` to each such edit and list them in the review file. If any town is doubtful, or the towns span counties you can't split, leave the records and note it under "Unsure".

The same goes for a block priced by a line rather than by counties (`North of the 63rd Parallel`, `East of the 141st Meridian`, a highway or river): drop the records of a county you are certain lies wholly outside the zone, leave a county wholly inside it whole, and give a county the line crosses the zone, in the source's words, as its `location.area`. Treat a county you aren't certain of as crossed. Mark each such edit `"basis": "geography"`.

## Clarifications from the first batch

- Text follows the source. If the source itself prints a typo (`capacity))`, `East Hartfod`), the record keeps it. Fix classification text only where the parser, not the source, garbled it.
- A block that lists towns covers only those towns, even when the decision has a single county and every town is in it. Its records need the town list as `location.area`.
- The remainder rule works inside a county too. A block naming no counties or towns, beside blocks of the same job that price named towns of a county (or the county excluding some towns), covers only the towns they leave: set those towns as its `location.area` when the other lists make them plain, else `Remainder of county`. Do not leave it whole: that overlaps the other blocks' rates. A block whose own list names the county with no part is different: leave it whole, as the source prints the overlap.
- A bare job (`Ironworker`, `ROOFER`) beside blocks of its craft that price kinds under that job's heading (`Ironworkers: Precast and structural`, `Roofers: Composition`) is the same job for the remainder rule: it covers only the counties, or parts of counties, those blocks leave. Rates being equal is no reason to keep the overlap.
- The remainder rule does not narrow a survey block (`SU...` identifier) that names no counties: it stays statewide beside union blocks of the same job (issue #50).
- A `((` the parser made by wrapping text that already opens with a parenthesis (`Operator: ((1) Backhoe ...)`, `INSULATOR ((Includes ...)`) is parser garble: set the classification with one parenthesis. Where the source itself prints `((` or `))`, keep it.
- An underscore the source prints at the start of an indented label (`_Backhoe`, `_2-axle`, `_(includes drywall finishing)`) is a print artifact, not text: drop it from the classification wherever it appears, as New Hampshire's reviews do.
- A block that prints only one area's rates and prices another by a premium in prose (California's operating engineers: `"AREA 1" WAGE RATES ARE LISTED BELOW`, `"AREA 2" RECEIVES AN ADDITIONAL $2.00 PER HOUR ABOVE AREA 1 RATES`) owes the other area its own records. Read the block's area descriptions: Area 1 counties keep the printed rows; each county or county part the descriptions give to Area 2, and each decision county they name in neither area, gets a copy of every row the areas apply to at the printed rate plus the premium, with `AREA 1` in the classification changed to `AREA 2` and the part as `location.area`, while the Area 1 records of a split county take the Area 1 part as their area. Rows the descriptions exempt (`These areas do not apply to Piledrivers and Steel Erectors`) cover every decision county whole at the printed rate. A county the descriptions give wholly to Area 2 (or every decision county, when they put none of them in Area 1) has its records set to the Area 2 rate and classification rather than copied, so no Area 1 record is left there.
- Premium zones that name counties work the same way (California's operating engineers' `ENGINEERS ZONES`: `$1.00 additional per hour for all of IMPERIAL County and the portions of KERN, RIVERSIDE & SAN BERNARDINO Counties as defined below`, `REMAINING AREA NOT DEFINED ABOVE RECIEVES BASE RATE`), for the rows of the block that prints them. A decision county wholly in a zone has its records set to the printed rate plus that zone's premium. A decision county partly in a zone keeps its records at the printed rate with `location.area` `Remainder of county`, and gets a copy of each at the printed rate plus the premium with `location.area` `Portion in the $1.00 Engineers Zone` (the zone's own premium and name), one copy per zone that reaches it. These rest on the county names the source prints, not on geography; the boundary text itself is not mapped.

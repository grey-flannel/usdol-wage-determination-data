# Legacy review history

Record of the project that reviewed every legacy-layout wage determination against its source, 2026-12-13 to 2026-12-18. It is for a future agent or the owner who has to redo a review, most likely because a parser change broke one (issue #48). The current method and tools are in [CLAUDE.md](../../CLAUDE.md) and the [README's Legacy Review section](../../README.md#legacy-review), with the readers' instructions in [BRIEF.md](../BRIEF.md) and [CONFIRM.md](../CONFIRM.md). This file covers how the method got there and what the project found.

## What is in this folder

The working folder `data/legacy-review/` was gitignored and was deleted on 2026-12-19. What is here was recovered from session transcripts, so it is partial: only files the agents wrote with the Write tool or a shell heredoc came back. Readers in later states wrote theirs with Python or printf, so most states have few or no per-document notes, and some states have none.

The committed edit lists in `legacy-reviews/{ST}/{decision}.{mod}.json` are the full record of every correction. Each edit there keeps its own `reason` and `source_lines`, so nothing about what changed depends on this folder.

- `briefs/READERS.md`: standing instructions for group readers (the full-read rule, real line numbers, no scripts that decide edits).
- `briefs/GRADE.md`: the brief for the Opus graders.
- `grades/`: 79 grade reports, one per graded document (`NAME.grade.md`).
- `zones/`: geography mappings of zone lines to counties for Alaska, Idaho and Washington, from Census boundaries (`AK.check.md` is the second reader's check of Alaska).
- `notes/{ST}/`: recovered first-reader notes (`NAME.review.md`, the reasoning behind each proposed edit and the items left unsure), second-reader verdicts (`NAME.confirm.json`, with `partK` variants for split documents) and `carried-rates.checked.md` files (the rate check of carried modifications). 227 review notes and 247 verdict files came back; the per-state counts are in the table below. `notes/IL-cross-checks.judged.md` is the Opus judgment of Illinois's 70 overlap and paragraph cross-checks.
- `helpers/`: one-off scripts the sessions used. They read `data/legacy-review/`, which no longer exists, so they won't run as they stand. `cites.py` checked that each edit's cited lines fall in the block it changes, `groups.py` made the reader groups, `part.py` split large documents by block range and checked the parts, and the `*zones.py` and `ordredge.py` scripts computed zone-to-county reaches for one state each. They are useful as a description of what was done.

## Why it was done this way

The parser reads two SAM.gov layouts. The flat layout (2026-05-18 on) is what every active document uses and it parses well. The 4,855 legacy documents are all superseded, and their text will never change. Four audit rounds of 12 documents each, with an independent Opus reader per document, found every rate and fringe right every time but kept finding new wordings for which counties, or which part of a county, a row covers. Each round fixed three or four wordings with general parser rules and the next round found three or four more.

On 2026-12-13 the owner decided to stop that chase. Each legacy document is reviewed once against its source by two independent Sonnet readers, and the agreed corrections are applied to its parsed records. The fix-up does not have to be repeatable by the parser. The work ran in local Claude Code sessions on the owner's Team plan, not in CI. Sonnet did the reading, and Opus was used only to judge cross-checks and to grade finished documents. Issue #49 tracked the project.

## How the method evolved

- **Connecticut pilot (2026-12-13).** 45 documents, 24 read in full and 21 carried from a sibling modification. A first reader (`BRIEF.md`) wrote an edit list and notes; a fresh second reader (`CONFIRM.md`) gave every edit a verdict, reread the whole document and added misses. Of 31 edits proposed, 28 were confirmed and 3 rejected, and the second reader added 3 in two documents. 17 documents were corrected. Nearly every edit set a missing `location.area` on a county a block covers only in part. A reader's wrong reasoning ("the towns are all in the one county, so no area") was caught only by the second read, which is why no triage rule for skipping it was adopted. A test that would have skipped 7 of the 24 second reads skipped none that needed a change, but the grading was not clean.
- **Opus grading.** Nothing else measured the error that survives both readers, so Opus graded a few documents of each state without seeing the edit lists (`briefs/GRADE.md`). Connecticut's grading found one missed area (ELEC0488-004), fixed in caec1bc, and the second reader's brief now requires settling every item the first reader left unsure.
- **Edit semantics and carrying.** Edits are `set`, `drop` and `add` operations applied by `tools/review_edits.py` and validated against the model. An edit that matches nothing, or a duplicate record afterwards, is an error. `carry-review.py` reuses a review for another modification of the decision when the two parse alike outside rate blocks whose text differs; one agent then checks the rates of the differing blocks from the listing the tool writes.
- **Per-state driver.** `tools/review-status.py` reports each document's stage from the files on disk (no files, built, first read, second read, applied, carried, promoted) and the next batches. There is no queue or database, so a state can be resumed in another session.
- **Rules added mid-run, and the rechecks.** Two rules joined the first reader's brief after about 60 Massachusetts, New Jersey and Colorado documents were read: a bare job beside blocks pricing kinds of it covers only what they leave, and parser-made doubled parentheses are garble to fix (the source's own doubled parentheses stay). The owner required that documents read earlier be rechecked before any commit. All 145 parser-made `((` were fixed, and 98 bare-job overlaps were judged by Opus, of which only NJ20260001.1's ironworker changed. The same rule applies to any later brief change: write a detector over every reviewed document, have Opus judge the hits, and apply real findings as `missed` edits.
- **Group readers of up to ten documents.** The first states used one reader per document, about 65k tokens per document per read. From Nebraska and Utah (2026-12-15) a reader took three to eight neighboring documents, about 16k tokens per document per read. On 2026-12-18 two groups were merged to about 20 documents each, and one first reader then hid some classification continuation lines, so the cap went back to 10 documents or 110 kB and stays there. Long documents keep a reader of their own.
- **Large documents split by block range.** Documents with over a hundred rate blocks (the plan named IL20260001, CA20260018, IN20260006 and OH20260001; MI20260001.1 was read in two parts, and `notes/CA` has `partK` files for several CA decisions) were split into parts, one reader per range, each writing `NAME.partK.edits.json` and checked with `part.py`. The `partK` files in `notes/` come from this.
- **Checking that readers read.** On 2026-12-16 (IL, WV, MN) about nine group reads were done largely by comparison script or grep, one reader who had seen half the rate lines reported a full read, and two first readers wrote their own confirm files. Readers now get `READERS.md`, and each transcript is checked with a coverage script for every rate line (and, after the 2026-12-18 merge, every non-blank line from the first identifier to the `WELDERS` paragraph). A read under about 95% is redone by a fresh reader.
- **Checking cited source lines.** First readers often cited estimated line numbers, and `apply-review.py --check` does not test them. From South Dakota on, `cites.py` checked that each edit's lines fall in the block of the identifier it changes; states committed earlier were not checked this way.
- **Zone and geography pricing.** Alaska, Arizona, Idaho, Nebraska, Oregon, Washington, Montana, Iowa and California have rows priced by miles from base points, by a parallel or meridian, or by a premium given in prose. These were first mapped by Opus readers with a second checker, then moved onto the parser's own functions (`read_zones`, `split_zone_premium_row`, `tools/county_distances.py`, the Census distances) so legacy and flat documents price zones the same way. Later fixes to the shared code (#58 zone overreach, #61) moved some reviews' record counts after they were committed.

## Per-state results

Counts come from the committed files: a document is corrected when its review has a non-empty `edits` list. "Notes" is the number of recovered `review.md` files and `confirm.json` files. Record counts are from the commit messages.

| State | Documents | Corrected | Edits | Notes | Main corrections |
| --- | --- | --- | --- | --- | --- |
| AK | 5 | 3 | 282 | 0 / 2 | Zones north or south of the 63rd parallel or east of a meridian mapped to boroughs (AK20260001.0 and AK20260005.0, 5,302 to 4,444 records each pair); doubled parentheses. |
| AL | 167 | 0 | 0 | 0 / 0 | None needed. |
| AR | 172 | 1 | 1 | 0 / 0 | One doubled parenthesis on a grader operator. |
| AS | 1 | 0 | 0 | 1 / 1 | None needed. |
| AZ | 53 | 15 | 251 | 5 / 5 | Radius-zone bricklayer and drywall finisher rows keep only the zones each county reaches; 2,405 to 2,382 records. |
| CA | 65 | 54 | 4310 | 20 / 4 | ENGI0003 Area 2 and ENGI0012 zone premiums given in prose become records; dredging kept to heavy; 115,393 to 119,872 records. |
| CM | 1 | 0 | 0 | 0 / 0 | None needed. |
| CO | 30 | 11 | 60 | 4 / 7 | Plumber town areas, rows for counties outside the decision dropped, doubled parentheses; 7,284 to 7,273. |
| CT | 45 | 17 | 63 | 8 / 9 | Pilot. Nearly all edits set `location.area` on a county a block covers in part; ELEC0488-004 limited to Hartland after grading. |
| DC | 8 | 4 | 32 | 1 / 1 | A broken sewer, gas and water line heading and doubled parentheses. |
| DE | 12 | 0 | 0 | 0 / 2 | None needed. |
| FL | 236 | 5 | 137 | 1 / 0 | Aucilla River dredging split (FL20260002, FL20260140) drops the counties on the other side, Jefferson keeps its part; Hendry area; 13,422 to 10,314. The parser took over the Aucilla split in #60 and those four reviews' 136 edits were dropped, so only FL20260015.0's remain. |
| GA | 189 | 0 | 0 | 0 / 1 | None needed. |
| GU | 5 | 0 | 0 | 0 / 0 | None needed. |
| HI | 2 | 0 | 0 | 0 / 0 | None needed. |
| IA | 81 | 4 | 6119 | 4 / 2 | IA20260003.0 city and "ALL OF THE STATE except" rows, 6,016 to 995; IA20260028.0 zones, 4,722 to 3,080; areas on two more. |
| ID | 146 | 74 | 307 | 1 / 1 | Zone pay in radius miles per county; Idaho County split at the 46th parallel; 5,349 to 5,466. |
| IL | 110 | 18 | 337 | 16 / 19 | Blocks naming no counties beside blocks of the same job narrowed to the remainder; river and part-county areas; 28,970 to 28,626. |
| IN | 54 | 27 | 238 | 13 / 10 | Remainder blocks narrowed, split counties given parts, LABO0081-004 kept off heavy and highway; 26,581 to 26,058. |
| KS | 150 | 1 | 2 | 1 / 1 | Morris County part as the area of two carpenter rates (Highways 56 and 177). |
| KY | 122 | 0 | 0 | 4 / 4 | None needed. |
| LA | 67 | 2 | 134 | 1 / 0 | ENGI0406-016 crane rows kept for East Baton Rouge alone (404 to 338 records each); New Orleans area label. |
| MA | 25 | 8 | 53 | 9 / 9 | Town and zone areas, remainders, holidays, chapter labels, doubled parentheses; 2,839 to 2,834. |
| MD | 67 | 1 | 2 | 1 / 1 | MD20260043.0 survey block: wrapped `SCREED` row and `SKID STEER (Bobcat)` heading. |
| ME | 50 | 0 | 0 | 3 / 2 | None needed. |
| MI | 174 | 67 | 418 | 5 / 9 | Statewide MI20260001 TEAM0247-010 and ENGI0324-004 narrowed; county part areas; doubled parentheses on LABO0334; 23,830 to 22,586. |
| MN | 124 | 11 | 28 | 0 / 0 | Reservation limits as areas, MN20260007.0 Meeker exception, Benton County split at Highway 25; doubled parentheses. |
| MO | 80 | 2 | 4 | 2 / 3 | Booneville painter block gets Cooper County; `RANDLOPH` ironworker row takes Randolph whole; 5,874 to 5,884 each. |
| MS | 178 | 1 | 3 | 0 / 0 | MS20260002.0 survey rate excludes the Greenville, Natchez and Vicksburg metropolitan areas, given as the area of three counties. |
| MT | 91 | 62 | 427 | 13 / 2 | Doubled parentheses; truck driver zones by distance from seven cities; Roosevelt split by the Fort Peck reservation; 7,127 to 7,182. |
| NC | 98 | 0 | 0 | 0 / 0 | None needed. |
| ND | 89 | 0 | 0 | 2 / 1 | None needed. |
| NE | 82 | 38 | 497 | 0 / 3 | ELEC0265 electrician zones by miles from the Lincoln post office; misspelled counties (`Cass Couty`); 7,972 to 7,575. |
| NH | 33 | 2 | 6 | 4 / 5 | Doubled parentheses and print-artifact underscores in labels. |
| NJ | 76 | 29 | 105 | 12 / 12 | Bare ironworker narrowed, truck driver and roofer remainders, a fringe printed without its percent sign; 4,176 to 4,172. |
| NM | 54 | 25 | 75 | 10 / 18 | Doubled parentheses in operating engineer labels; NM20260033.0 survey rows kept to Bernalillo; 79 to 64. |
| NV | 12 | 8 | 38 | 1 / 4 | Doubled parentheses in operator and laborer group labels. |
| NY | 138 | 40 | 163 | 34 / 31 | `Remainder of county` and town-list areas; NY20260002 drops rows written for other counties, 2,018 to 1,950 each. |
| OH | 105 | 3 | 3 | 2 / 1 | Townships as area for buildings over four units (OH20260024.0, .25.0); an internal USDOL remark removed from OH20260064.0. |
| OK | 84 | 7 | 7 | 0 / 0 | Doubled parentheses in truck driver rows. |
| OR | 87 | 6 | 1975 | 1 / 1 | OR20260001.0 and .1 zone pay; western electrician block covers Coos, Curry and Lincoln; dredging zones from Portland; part-county areas. |
| PA | 241 | 19 | 77 | 3 / 6 | Bucks County towns, Tobyhanna Army Depot, Rostraver Township, Warren Columbus and Freehold townships, Red Rock Air Base; seven reviews carried to twelve earlier modifications. |
| PR | 40 | 1 | 1 | 0 / 1 | One doubled parenthesis (PR20260001.0 sheet metal). |
| RI | 9 | 0 | 0 | 0 / 1 | None needed. |
| SC | 67 | 22 | 56 | 14 / 17 | Mid-word `Cement/S tone` wrap, leading underscores, SC20260002.0 concrete laborers kept off heavy and highway plus a truck driver footnote. |
| SD | 46 | 32 | 64 | 14 / 21 | All doubled parentheses in ENGI0049-009 `(1) Tower Crane` and `(3) Hydro Crane`. |
| TN | 135 | 0 | 0 | 0 / 0 | None needed. |
| TX | 290 | 44 | 125 | 3 / 3 | Doubled parentheses on ENGI0178-005; asbestos rate dropped from counties its block omits; Trinity River plumber sides. TX20260194.0's `OPERATOR: Crane` add edit was dropped when the parser stopped reading the job word as Crane County (#61). |
| UT | 83 | 15 | 85 | 1 / 0 | Classification text only, including `Trackhoe` broken across two lines. |
| VA | 232 | 2 | 2 | 2 / 0 | VA20260001.0 and .1 give SUVA1994-008 rows the footnote a holidays. |
| VI | 8 | 0 | 0 | 1 / 0 | None needed. |
| VT | 48 | 14 | 68 | 3 / 12 | Leading underscores dropped from indented labels. |
| WA | 125 | 30 | 1340 | 1 / 5 | Zone pay in radius miles from city halls; hod carriers east of the 120th meridian give Chelan, Douglas and Okanogan the line as area; 8,372 to 9,491. |
| WI | 45 | 11 | 46 | 6 / 10 | Doubled parentheses, asbestos label, `WASHINGTON` read as Washburn, St. Croix restored where the source prints `CROX`. |
| WV | 112 | 0 | 0 | 0 / 0 | None needed. |
| WY | 6 | 0 | 0 | 0 / 0 | None needed. |
| Total | 4855 | 736 | 17941 | 227 / 247 | |

Where a commit message and the files differ, the files are used. Pennsylvania's commit message says seven corrected documents; the files show 19, because the seven reviews were carried to twelve earlier modifications. The legacy documents publish 612,872 records. 4,821 are at the `reviewed` level; 34 stayed `parsed` at the close because of structural flags the review does not clear: 30 `county-fips` (mostly Virginia independent cities, #30) and 4 `county-without-records` (the Aucilla River split in FL20260002 and FL20260140, which the parser has read since #60, so those four are now `reviewed` with no edits).

## Grading results

Opus graded 79 finished documents, two to four per state in most states, before the follow-up fixes below. 58 were CORRECT, 10 MINOR and 11 WRONG. OR20260001.1 is also described as WRONG in issue #49, but no grade file for it was recovered.

| Grade | Documents |
| --- | --- |
| WRONG | AK20260001.0, CA20260026.2, CT20260003.1, IA20260003.0, IN20260001.2, MS20260002.0, MT20260007.0, NY20260020.1, PA20260018.3, WA20260001.1, WI20260011.0 |
| MINOR | CA20260015.2, IL20260017.3, KY20260107.0, LA20260008.1, MA20260004.0, NH20260002.0, PR20260001.0, SC20260002.0, UT20260011.0, VA20260001.1 |
| CORRECT | the other 58 |

Most WRONG grades are a part-county or remainder limit the readers left out of a block: Alaska's zones by line, CT's Hartland remainder, Iowa's statewide rows beside city and county rows (50 + 42 + 32 extra records in IA20260003.0), Mississippi's metropolitan-area exclusion, Pennsylvania's Red Rock Air Base. Each was fixed after grading, usually by adding the edit and tightening the brief:

- AK20260001.0 prompted the geography rule in the brief and the borough mapping.
- CT20260003.1 was fixed in caec1bc.
- IA20260003.0 went from 6,016 records to 995, with parser support in b0bda0d.
- IN20260001.2's LABO0081-004 building-only laborers were dropped from heavy and highway in all three modifications.
- MS20260002.0 got its three metropolitan-area counties as areas.
- PA20260018.3 got the missed CARP0514-003 edit.
- WA20260001.1 first lost Zone 1 because the western base points print above the zone definitions; the parser now reads every base point in the block, as the flat layout does, and it was regraded CORRECT.
- WI20260011.0's asbestos label was fixed; its statewide survey truck driver rate beside a union rate was decided by the owner as #50 (survey blocks stay statewide).
- MT20260007.0 was graded WRONG only for a wage-less welder record with no area, which the brief tells reviewers to leave alone.
- CA20260026.2 (ENGI0012-004 dredging records for building and highway) and NY20260020.1 (ELEV0001-002 vacation percentage left in the notes) were fixed too; the sources here do not describe how, and the parser later gained an elevator vacation split (dc341dc, f4a877e).

MINOR grades were a missing label or footnote (a chapter label, SUKY2015-047's height premium notes, a mid-word line wrap) and were fixed, except KY20260107.0, a parser gap in the notes (#32, closed when the review finished). Virginia's grade found only SAM.gov's own header names (Charles, James, three former independent cities), which stay as written.

## Owner decisions that shaped the edits

- Legacy documents are corrected by review, not by new legacy-only parser rules. A misread shared with the flat layout still gets a general parser fix (2026-12-13).
- Records follow the source, typos included. Readers removed a doubled `))` the source prints three times in Connecticut and the second readers rejected all three.
- Parser-made doubled parentheses are garble and are fixed; underscores the source prints at the start of indented labels are a print artifact and are dropped.
- Edge cases favor the worker: ambiguous or conditional text is read so underpayment gets flagged, and the limit stays in the notes. Uncertain overlaps were left alone.
- Geography edits are allowed (2026-12-14). A block priced by a line (a parallel, a meridian, a highway or river) is mapped to counties by Census geography: drop counties certainly outside the zone, give counties the line crosses the zone as their area, and count doubtful ones as crossed. One Opus reader maps and a second checks independently.
- A statewide survey block (`SU...`) naming no counties stays statewide beside a union block of the same job (#50, 2026-12-14); no remainder narrowing and no recheck of committed states.
- A county a block covers only in part, such as named towns, a half or a side of a road, gets that part as `location.area` in the source's words, even in a one-county decision.
- A county written as a list item the source misspells (`CROX`, `Cass Couty`) gets the county the source means.
- Reader groups stay at 10 documents or 110 kB, even for tiny documents (2026-12-18).
- A state is committed only when every one of its documents is done, so a state never publishes half reviewed.

## Redoing a review

A reviewed document that a parser change moves fails with `ReviewError` (a digest mismatch, an edit matching nothing, a duplicate or invalid record, or no records left) and shows up in the manifest, `failures.json` and an issue. Do not skip it. From the repo root:

```bash
uv run tools/build-review-files.py CT20260001.1      # source, records and summary in data/legacy-review/CT/
uv run tools/apply-review.py CT20260001.1 --check    # applies NAME.edits.json and validates
uv run tools/carry-review.py CT20260001.1 CT20260001.0
uv run tools/write-review.py CT20260001.1            # promotes the agreed edits into legacy-reviews/
uv run tools/review-status.py CT
```

1. Run `build-review-files.py` for the broken document. The parsed records now include the parser change, so compare them with the committed review's edits first: often the parser now makes an edit itself, and the edit only needs dropping or rewording (b0bda0d did this for five Indiana reviews).
2. Read the committed review's edits, which carry each edit's `reason` and `source_lines`. For most failures, update the edits that no longer match and run `apply-review.py --check`.
3. If the change is large or the reasons are not enough, read the document again under `BRIEF.md` (first reader) and `CONFIRM.md` (second reader, a fresh reader), following the README's "Reviewing a state". Any recovered `notes/{ST}/NAME.review.md` or `.confirm.json` for the document holds the earlier reasoning and the items the first reader was unsure of. For a long document, split by block range as `helpers/part.py` did.
4. Carry the result to the decision's other modifications with `carry-review.py`, which refuses unless the two parse alike, and have a reader check the rates of the differing blocks.
5. Promote with `write-review.py`, then run `uv run pytest` and `refresh.py --offline-index` over the corpus to confirm that only the intended documents moved.

Such an issue is labelled `review-failure`, which the automatic fix agent never takes, and the agent may not touch `legacy-reviews/` anyway; a failed review is for a person or a local session.

## Token costs

The sources state these figures; they are Sonnet tokens for the reads unless noted.

- Connecticut pilot: about 57k to 87k per read, about 3.4 million for the state (45 documents, 24 read in full). The original plan projected about 75k per document including carried siblings, roughly 350 million for all 4,855, resting on that one state. Group reading later cut the per-document cost sharply, as below.
- Massachusetts about 3.3 million (25 documents), New Jersey about 8.8 million (76), Colorado about 4.1 million (30), plus about 1 million Opus tokens for cross-check judging and grading.
- Maryland (67 documents): about 8.8 million, with one reader per document.
- From Nebraska and Utah on, reading in groups cut the cost from about 65k to about 16k tokens per document per read.
- Later states' costs are not stated in the sources.

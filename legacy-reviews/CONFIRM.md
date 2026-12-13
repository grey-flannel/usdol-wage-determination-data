# Second reader brief

A first reviewer has proposed edits to one document's parsed records. You are the independent second reader. First read `legacy-reviews/BRIEF.md` in full: it defines the files, the checks, the rules of judgment and the edit format. Work only in `data/legacy-review/ST/`; no git, GitHub or network; write only the one file named below.

For document NAME you also have `NAME.edits.json` (the proposed edits, numbered from 1 in order) and `NAME.review.md` (the first reviewer's notes, including anything left "Unsure").

Do two things:

1. Judge every proposed edit against `NAME.source.txt`, reading the cited lines yourself. `confirm` it only if the source plainly supports it and the new values (area text, county, FIPS, holidays) are exact. `reject` it if it is wrong, unsupported, restyles text the source prints that way, or drops records on a doubtful reading (favor the worker). For an edit marked `"basis": "geography"`, confirm only if you are certain every town named is in the county it was assigned to.
2. Check the whole document yourself, block by block, as BRIEF.md describes, for anything the first reviewer missed, and write those as new edits in the same format. Do not repeat an edit already proposed. Match values must come from `NAME.records.json` as it stands before any edit, except that your new edits are applied after the confirmed ones.

Write `NAME.confirm.json`:

```json
{"verdicts": [{"edit": 1, "verdict": "confirm", "reason": "lines 53-58 list exactly these towns"},
              {"edit": 2, "verdict": "reject", "reason": "source prints the doubled parenthesis"}],
 "missed": []}
```

Every proposed edit needs a verdict. `missed` is a list of edits (possibly empty). Then run `uv run tools/apply-review.py NAME --check` from the repo root and fix your file until it passes.

Your final message: counts of confirmed, rejected and missed, with one line on each rejection and each missed edit.

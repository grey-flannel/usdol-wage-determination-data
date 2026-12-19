# Standing instructions for group readers

Work in the repository root `usdol-wage-determination-data`. `data/legacy-review/groups.txt` has one line per group (`WV3: NAME, NAME, ...`); your task names a group. Handle every document on its line, one at a time, each on its own source text: neighboring documents look alike but differ in counties, rates and rows. Files are in `data/legacy-review/ST/`.

- FIRST read: follow `legacy-reviews/BRIEF.md` exactly and write `NAME.edits.json` and `NAME.review.md` for each document.
- SECOND read: follow `legacy-reviews/CONFIRM.md` exactly and write `NAME.confirm.json` for each document. Reread the whole document yourself, even when the first reader proposed nothing.
- Read every source from its first line through the end of its last rate block. The notices after the `WELDERS` paragraph need no reading.
- `source_lines` must be the real line numbers (use `grep -n` or `cat -n`), not estimates.
- A block naming townships, a half of the county or a side of a road covers only that part: the records need it as `location.area` in the source's words, even in a one-county decision. Where the source prints `((` or `))`, keep it.
- Do not write scripts that decide edits for you without reading the text; scripts that compare rates or list records are fine.
- A PART task covers only the source lines it names of one large document, and only those blocks. Read the header (line 1 to the first block) too. First read: write `NAME.partK.edits.json` and `NAME.partK.review.md`, and check with `uv run python data/legacy-review/helpers/part.py check NAME K`. Second read: judge only the edits in `NAME.edits.json` whose `source_lines` start in your range (keep their numbers in the whole list), settle only your part's unsure items (`NAME.review.md` has a section per part), write `NAME.partK.confirm.json`, and run the same check.
- No git, GitHub or network. Change no other file. Put any scratch script in your session's temp directory, with your group's name in its filename, and delete it when done.

Final message: one or two lines, with the count of edits (or confirmed, rejected, missed) per document that has any.

PROBLEMS: 0

No geography edit disagrees with my table. All 252 edits in AK20260001.0 and all 22 in AK20260005.0 were checked by script against it. For every county in every zone block or row, the edit is a drop when the county is wholly outside the zone, a set of `location.area` when the line crosses it, and absent when it is wholly inside. Every edit's match hits records. No edit is left unused.

## Blocks

- AK20260001.0 has 13 zone blocks and 15 priced zones, and every one has edits: LABO0341-001, LABO0942-001, PAIN1959-001/-002/-003/-006, PLAS0528-006 and -007 (two rows each, matched by classification), PLUM0262-002, PLUM0367-002, PLUM0375-002, SHEE0023-003 and SHEE0023-004. No block that isn't a zone block got an edit.
- AK20260005.0 has two zone blocks, LABO0341-001 and LABO0942-001, and both have edits. `Area III` over TEAM0959-004 and SUAK1999-008 is the decision's own header area, not a line, so it rightly has none.
- Area text uses the source's words and case in every case: `South of the 63rd Parallel & West of Longitude 138 Degrees`, `North of the 63rd Parallel & East of Longitude 138 Degrees`, `NORTH/SOUTH OF THE 63RD PARALLEL` (PAIN), `North/South of the 63rd parallel` (PLAS rows), `North/South of the 63rd Parallel` (PLUM, SHEE) and `East of the 141st Meridian`.
- Read literally, the laborer pair's `North of the 63rd Parallel & East of Longitude 138 Degrees` is empty in Alaska, because north of 63° N and east of 138° W is Yukon. LABO0341-001 is south of 63° N and west of 138° W, so LABO0942-001 has to be its complement: north of 63° N or east of 138° W. Local 942 covers both Fairbanks and Southeast, which supports this reading. The edits apply it, with LABO0942-001 as LABO0341-001's mirror.

## Note, not a problem

In AK20260005.0 the header limits the decision to `Area III (... below 62 degrees North Latitude ...)`. Within that area, the Matanuska-Susitna, Valdez-Cordova and Wade Hampton records are south of 63° N. A case could be made for leaving them whole in LABO0341-001 and dropping them from LABO0942-001. The edits treat them as crossed counties and keep them with the zone as their area. That follows the brief's rule for a county the line crosses, and it errs toward keeping records.

## Comparison with zones.md

zones.md agrees with my table on every county for all three lines, and gives the same reading of the laborer pair. I found nothing in it to correct. Its counts (16/3/7 for the 63rd parallel, 18/6/2 for the 141st meridian, and 9 whole, 9 dropped and 8 crossed for LABO0341-001) match the edits.

## Borough table

S/N = wholly south/north of 63° N, W/E = wholly west/east of the meridian, X = crossed or not certain.

| Borough (records' name) | 63rd parallel | 138° W | 141st meridian | Note |
| --- | --- | --- | --- | --- |
| Aleutians East | S | W | W | |
| Aleutians West | S | W | W | |
| Anchorage | S | W | W | |
| Bethel | S | W | W | northern villages (Crooked Creek, Sleetmute) about 61.9° N; McGrath and Holy Cross are Yukon-Koyukuk |
| Bristol Bay | S | W | W | |
| Denali | X | W | W | south edge on the Alaska Range near Denali's summit (63.07° N) |
| Dillingham | S | W | W | |
| Fairbanks North Star | N | W | W | |
| Haines | S | E | E | west edge near Mount Fairweather (137.5° W) |
| Juneau | S | E | E | |
| Kenai Peninsula | S | W | W | |
| Ketchikan Gateway | S | E | E | |
| Kodiak Island | S | W | W | |
| Matanuska-Susitna | X | W | W | north edge reaches the Alaska Range at about 63° N |
| Nome | X | W | W | St. Lawrence Island's south coast is near 62.9° N; Stebbins 63.5° N |
| North Slope | N | W | W | |
| Northwest Artic | N | W | W | |
| Peninsula & Lake | S | W | W | |
| Prince Of Wales-Outer Ketchika | S | E | E | |
| Sitka | S | E | E | |
| Skagway-Yakutat-Angoon | S | X | X | Skagway and Hoonah east of 138° W, Yakutat 139.7° W; Icy Bay is near 141° W |
| Southeast Fairbanks | X | W | W | Northway 62.96° N; Tok and Delta Junction north of 63° N; east edge is the border meridian |
| Valdez-Cordova | X | W | X | Paxson about 63.0° N; meets the border near Mount St. Elias (140.9° W) |
| Wade Hampton | X | W | W | Kotlik 63.03° N |
| Wrangell-Petersburg | S | E | E | |
| Yukon-Koyukuk | X | W | W | about 61.5-68° N |

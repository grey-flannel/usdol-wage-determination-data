# Washington zone lines

Extents come from the Census Bureau's 2020 cartographic county boundaries (`cb_2020_us_county_500k`), every vertex of each Washington county's polygons. A county with vertices on both sides of the line is crossed.

## 120th meridian (longitude -120)

| County | Side | Longitude extent |
| --- | --- | --- |
| Adams | wholly east | -119.37 to -117.96 |
| Asotin | wholly east | -117.48 to -116.92 |
| Benton | wholly east | -119.88 to -118.94 |
| Chelan | crossed | -121.18 to -119.86 |
| Clallam | wholly west | -124.76 to -122.92 |
| Clark | wholly west | -122.80 to -122.24 |
| Columbia | wholly east | -118.24 to -117.60 |
| Cowlitz | wholly west | -123.22 to -122.24 |
| Douglas | crossed | -120.32 to -118.95 |
| Ferry | wholly east | -118.87 to -118.10 |
| Franklin | wholly east | -119.46 to -118.20 |
| Garfield | wholly east | -117.86 to -117.23 |
| Grant | crossed | -120.04 to -118.97 (a sliver along the Columbia west of the line) |
| Grays Harbor | wholly west | -124.35 to -123.16 |
| Island | wholly west | -122.85 to -122.35 |
| Jefferson | wholly west | -124.61 to -122.61 |
| King | wholly west | -122.53 to -121.07 |
| Kitsap | wholly west | -123.02 to -122.47 |
| Kittitas | crossed | -121.47 to -119.93 |
| Klickitat | crossed | -121.61 to -119.87 |
| Lewis | wholly west | -123.37 to -121.35 |
| Lincoln | wholly east | -118.98 to -117.82 |
| Mason | wholly west | -123.51 to -122.80 |
| Okanogan | crossed | -120.89 to -118.84 |
| Pacific | wholly west | -124.10 to -123.36 |
| Pend Oreille | wholly east | -117.63 to -117.03 |
| Pierce | wholly west | -122.84 to -121.37 |
| San Juan | wholly west | -123.24 to -122.74 |
| Skagit | wholly west | -122.74 to -120.69 |
| Skamania | wholly west | -122.25 to -121.51 |
| Snohomish | wholly west | -122.41 to -120.91 |
| Spokane | wholly east | -117.82 to -117.04 |
| Stevens | wholly east | -118.40 to -117.43 |
| Thurston | wholly west | -123.20 to -122.20 |
| Wahkiakum | wholly west | -123.73 to -123.21 |
| Walla Walla | wholly east | -119.04 to -117.99 |
| Whatcom | wholly west | -123.09 to -120.66 |
| Whitman | wholly east | -118.25 to -117.04 |
| Yakima | crossed | -121.52 to -119.87 |

## Line extending Wahkiakum County's north boundary west to the Pacific

Wahkiakum's north edge runs at latitude 46.383 to 46.386 from -123.73 to -123.22. Only Pacific lies west of it.

| County | Side | Latitude extent |
| --- | --- | --- |
| Pacific | crossed | 46.24 to 46.79 (281 vertices north of 46.3856, 123 south) |

Lewis (46.38 to 46.79) lies east of Wahkiakum, so the westward line never reaches it; where it is listed beside Pacific's part (ENGI0612-008, ENGI0612-013) it is named whole.

## Blocks

A county the source names whole in a list where only some counties carry a qualifier (Grant and Kittitas in WA20260080.0, Grant in WA20260001.1's ENGI0302-125, Okanogan in LABO0238-004) stays whole: the qualifier belongs to the county it follows.

### Single-county decisions

Every block below covers one crossed county and already carries the source's line as the area. No change.

| Document | County | Blocks |
| --- | --- | --- |
| WA20260030.0 | Kittitas | ENGI0302-022 (west) |
| WA20260035.1 | Okanogan | ENGI0302-022, PLUM0032-004 (west); ENGI0302-135, PLUM0598-020 (east) |
| WA20260049.0 | Kittitas | ENGI0302-007 (west) |
| WA20260054.1 | Okanogan | ENGI0302-007 (west); ENGI0302-129 (east) |
| WA20260103.0 | Chelan | ENGI0302-099, -104, -112 (west) |
| WA20260106.0 | Douglas | ENGI0302-099, -104 (west) |
| WA20260119.0 | Yakima | ENGI0302-099, -104 (west) |
| WA20260122.0 | Chelan | ENGI0302-069, -090, -106, -111 (west) |
| WA20260124.0 | Douglas | ENGI0302-069, -072, -090, -109, -111 (west) |
| WA20260135.0 | Yakima | ENGI0302-106, -111 (west); ENGI0302-110 (rows under `East of` and `West of` subheadings, each with its own area) |
| WA20260036.0 | Pacific | CARP0360-009, LABO0335-026 (south); CARP0360-012, ENGI0612-017, LABO0252-007 (north) |
| WA20260055.0 | Pacific | CARP0096-008, CARP0360-008, LABO0335-024 (south); CARP0096-003, CARP0360-014, ENGI0612-019, LABO0252-004 (north) |

WA20260135.0's ENGI0302-110 East rows carry `(WEST OF THE 120TH MERIDIAN)` in their classification from the block heading; that is a text matter, not geography, and is left alone here.

### WA20260080.0 (statewide dredging)

- ENGI0302-030 (west list): Chelan, Douglas, Okanogan, Yakima have `WEST OF THE 120TH MERIDIAN`, all crossed; the rest are named whole. Agrees.
- ENGI0302-128 (east list): Chelan, Douglas, Okanogan, Yakima have `EAST OF THE 120TH MERIDIAN`; the rest are named whole. Agrees.
- ENGI0612-013: Pacific has the north-of-line area; Lewis and Thurston whole. Agrees.

### WA20260001.1 (statewide highway)

- CARP0096-002, CARP0196-006, CARP0360-006, ENGI0612-008, TEAM0174-001 (Pacific north) and CARP0096-007, CARP0196-004, CARP0360-007, LABO0335-022, TEAM0037-002 (Pacific south): Pacific carries its side of the line, other counties named whole. Agrees.
- ENGI0302-095 (west qualifiers on Chelan, Douglas, Kittitas, Okanogan, Yakima) and ENGI0302-125 (east qualifiers on Chelan, Douglas, Okanogan, Yakima): each qualified county is crossed and carries its side. Agrees.
- LABO0238-004 `DOUGLAS (East of 120th Meridian)`: Douglas crossed, has the area. Agrees.
- LABO0348-003 `DOUGLAS (W OF 12TH MERIDIAN)` (the source's typo for the 120th): Douglas crossed, has the area as printed. Agrees.
- LABO0238-006 `COUNTIES EAST OF THE 120TH MERIDIAN:` over a list of 17 counties: the line governs the whole list. Adams, Asotin, Benton, Columbia, Ferry, Franklin, Garfield, Lincoln, Pend Oreille, Spokane, Stevens, Walla Walla and Whitman lie wholly east and stay whole. Chelan, Douglas, Grant and Okanogan are crossed and have no area now; they should have `EAST OF THE 120TH MERIDIAN`. The readers had kept them whole (unsure item in the confirm file); this is the geography rule's answer. Four edits in `WA20260001.1.geo.json`.

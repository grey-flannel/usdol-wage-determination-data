# Idaho: blocks priced by a line

Latitude extents from the Census Bureau's 2020 cartographic county boundaries (`cb_2020_us_county_500k`, STATEFP 16), min and max of each county polygon's vertices.

## 46th parallel

Only the counties the line comes near are listed; every other Idaho county lies wholly south (Lemhi, the next one north among them, tops out at 45.7057).

| County | Side | Latitude extent |
|---|---|---|
| Clearwater | wholly north | 46.2658 to 46.9347 |
| Latah, Benewah, Shoshone, Kootenai, Bonner, Boundary | wholly north | 46.5417 and up |
| Idaho | crossed | 45.1076 to 46.6707 |
| Nez Perce | crossed | 45.8552 to 46.6312 |
| Lewis | crossed (a sliver south of the line, about 1 km) | 45.9916 to 46.4694 |
| Lemhi, Adams, Valley and every county south of them | wholly south | 45.7057 and below |

## Documents

### ID20260024.0 (Idaho and Lewis Counties, building)

| Block | Source | Records now | Should be |
|---|---|---|---|
| CARP0001-043 | `LEWIS AND PART OF IDAHO COUNTY N. OF 46th PARALLEL` (42) | Idaho with area `Part of county N. of 46th Parallel`; Lewis whole | Same. Idaho is crossed, so it takes the part. The block names Lewis whole, so it stays whole despite its sliver south of the line. |
| CARP0808-002 | `AREA SOUTH OF THE 46th PARALLEL IN IDAHO COUNTY` (54) | Idaho with area `Area south of the 46th Parallel`; no Lewis | Same. The block names only Idaho County's part. |
| PLUM0044-006 | `LEWIS COUNTY AND AREA N OF 46th PARALLEL IN IDAHO COUNTY` (149) | Idaho with area `Area N of 46th Parallel`; Lewis whole | Same, as CARP0001-043. |
| PLUM0296-011 | `(IDAHO COUNTY, S. OF 46th PARALLEL)` (157) | Idaho with area `S. of 46th Parallel`; no Lewis | Same. |

No geo edits. (The confirmer's note that Lewis lies wholly north is off by the sliver, but the records rest on the block naming Lewis whole, so nothing changes.)

### ID20260051.0 (Idaho County, heavy)

| Block | Source | Records now | Should be |
|---|---|---|---|
| ENGI0370-041 | `AREA NORTH OF 46th PARALLEL IN IDAHO COUNTY` (33) | Idaho with that area | Same; Idaho is crossed. |
| ENGI0370-042 | `AREA SOUTH OF 46th PARALLEL IN IDAHO COUNTY` (81) | Idaho with that area | Same. |
| LABO0155-007 | `PART OF IDAHO COUNTY SOUTH OF 46th PARALLEL` (150) | Idaho with that area | Same. |
| LABO0155-009 | `IDAHO COUNTY South of 46th Parallel` (158) | Idaho with that area | Same. |
| LABO0238-029 | `IDAHO COUNTY North of 46th Parallel` (171) | Idaho with that area | Same. |
| LABO0238-032 | `IDAHO COUNTY North of 46th Parallel` (180) | Idaho with that area | Same. |

No geo edits.

### ID20260037.1, ID20260038.1, ID20260044.1, ID20260046.1, ID20260047.1, ID20260049.1, ID20260053.1, ID20260056.1, ID20260058.1, ID20260061.1

Each covers one county (Bear Lake, Bingham, Caribou, Clark, Custer, Fremont, Lemhi, Madison, Oneida, Teton). The only line in them is in CARP0808-009's county list (line 24), `IDAHO (SOUTH OF THE 46TH PARALLEL)`, which qualifies Idaho County alone, not a decision county. Each decision county is named whole in that list and lies wholly south of the line anyway, and its records are whole. No geo edits.

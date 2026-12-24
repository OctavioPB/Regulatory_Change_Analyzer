# Label changes: metric impact eval

Every change to a label, a split or a rule after the first commit of the cases, with its reason. No model had
run on these cases at the time of any entry below.

## 2026-12-24

**`cub-ifrs9-precisions-2021`: `direct` changed from `[]` to every IMOR, every ICOR and the four stage 2
shares.** The first label came from a code comparison of the 2020 and 2021 B-6 that cut each criterion at the
first mention of "B-7". That mention is a cross-reference inside B-6, so only the first part of the criterion
was compared. Cut at the heading "B-7 BIENES ADJUDICADOS", the comparison finds an exception added to the
minimum three months a restructured loan stays in the higher-risk stage (loans of six months or less, not
restructured consecutively). That criterion moves balances between stages, which is direct by `RULES.md`.

**`cub-b6-roa-housing-2024`: rationale only, label unchanged.** The doubt "new threshold or precision" is
resolved: the 2021 B-6 already gave REA and ROA loans 180 days; the 2024 text keeps them for ROA only and
changes the events they are counted from.

**Added `cub-b6-reserves-recoveries-2017` and `cub-annex33-substitution-2025`, both negatives, held out.**
Found by a SIDOF sweep of every CUB amending resolution listed in the header of the CNBV's consolidated CUB
(178 publication dates, 2006 to 2026, 236 notes). Of the resolutions whose text names B-6 in the amending
clause, the 2007 and 2011 substitutions were examined and not added: their B-6 changes are a precision of the
performing definition for restructured loans, other resolutions between them were not compared, and both are a
decade older than the catalogue.

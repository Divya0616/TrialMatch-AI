# Inspection report: the original code

The project began with four files. These findings come from running them.

| File | What it did | Problem found | Change |
|---|---|---|---|
| `src/trials_api.py` | Searched by condition, extracted 9 fields | "6 Months" became 6 (years). Any network failure crashed the program. Every search called the API. | Units are converted to years. Failures become one clear error. Paging, retries and caching added. |
| `src/matching.py` | Checked age and sex | No maximum age gave UNKNOWN, although the registry leaves it out when there is no limit. "Female" did not equal "FEMALE". | Both fixed. |
| `test_api.py` | Printed three live trials | Printed results but checked nothing | Kept unchanged as a live check |
| `test_matching.py` | Printed live matches | Printed results but checked nothing | Kept unchanged as a live check |

The age bug gave wrong answers: a 25-year-old **matched** a trial for babies aged 6 to 36 months.

**Kept working:** `search_trials`, `parse_age`, `check_basic_criteria` and `get_basic_match_status` have the
same names, inputs and kinds of output as before.

**Missing at the start:** condition matching, inclusion and exclusion rules, language processing, ranking,
profiles, Flask, web pages, database, automated tests and documentation.

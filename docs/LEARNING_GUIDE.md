# Learning guide

This guide explains TrialMatch AI module by module. Read it with the code open in VS Code.
Every command is for PowerShell, in the `TrialMatch-AI` folder, with the virtual environment active.

## The journey of one search

You select "Example A" and search for asthma:

1. The browser asks for `/search?condition=asthma&profile_id=1`.
2. `routes.py` checks the input and calls `TrialService.search`.
3. `services.py` looks in the database. If there is no recent copy, it calls `trials_api.py`.
4. `trials_api.py` downloads ten trials and turns each into a simple dictionary.
5. `matching.py` compares the profile with each trial.
6. `ranking.py` counts the results, and `services.py` sorts the trials and saves the comparisons.
7. `routes.py` passes everything to `search.html`, which becomes the page you see.

---

## 1. `src/trials_api.py`: getting the trials

**Problem it solves.** ClinicalTrials.gov returns deeply nested data, and the internet can fail.

**Why it is separate.** If the API changes, only this file changes.

**Important functions**

| Function | Input | Output |
|---|---|---|
| `search_trials_page` | condition, page size, page token, status | trials, token of the next page, total |
| `search_trials` | condition, page size | a list of trials (your original function) |
| `get_trial` | NCT ID | one trial |
| `parse_age` | `"6 Months"` | `0.5` (years) |
| `parse_study` | one raw record | one flat dictionary |

**Ideas to know.** *Pagination*: the API gives ten trials and a token; sending the token back gives the next
ten. *Retry*: when the server says it is busy, the program waits and tries again. *Custom exception*: every
failure becomes `TrialsApiError`, so other files handle one error type instead of five.

**Try it:** `python test_api.py`, then `python -m pytest tests/test_trials_api.py`

**Common errors**
- `Could not connect`: check the internet connection, VPN or college firewall. Demo mode works offline.
- `No module named 'src'`: you are not in the `TrialMatch-AI` folder.

---

## 2. `src/models.py` and `src/profiles.py`: the patient profile

**Problem it solves.** All modules must agree on what a profile looks like, and form input can't be trusted.

**Why it is necessary.** In this project "not stated" and "no" are different. `pregnant=None` means unknown;
`pregnant=False` means confirmed not pregnant. Mixing them up would create false matches.

**Important parts**
- `PatientProfile` is a *dataclass*: a class that mainly holds named values.
- `CriterionResult` holds one check: category, text, outcome and explanation.
- `parse_profile_form(form)` returns the profile and a list of error messages. It also rejects
  contradictions, such as asthma listed as both present and ruled out.

**Try it:** `python -m pytest tests/test_web.py -k invalid`

**Common error.** A rule stays UNKNOWN although you left COPD out of the history. That is intended: leaving it
out means "not stated". Add COPD to **Conditions ruled out**.

---

## 3. `src/criteria.py`: splitting the eligibility text

**Problem it solves.** The registry gives one block of text with headings and bullets. The app needs a list.

**Input and output**

```
Inclusion Criteria:            ->  inclusion: "Diagnosis of asthma"
* Diagnosis of asthma
Exclusion Criteria:            ->  exclusion: "COPD"
* COPD
```

**Important function.** `parse_criteria(text)` returns `Criterion` objects. Each knows its section, its text
and the line above it. Under "At least one of the following:", failing one bullet does not fail the rule, so
such bullets get a *caution* and never give a firm result on their own.

**Idea to know.** *Regular expressions* (`re`) describe text patterns. `\d+` means "one or more digits".

**Try it:** `python -m pytest tests/test_criteria.py`

**Common error.** If a trial uses unusual headings, its rules appear under "Not labelled" and stay UNKNOWN.

---

## 4. `src/nlp.py`: understanding words

**Problem it solves.** "T2DM", "type 2 diabetes" and "diabetes mellitus type 2" mean the same thing.

**Three steps**
1. `normalise_text` cleans symbols: `≥` becomes `>=`.
2. `find_concepts` finds known terms from `src/data/medical_concepts.json`. Longer terms win, so "type 2
   diabetes" is not read as just "diabetes".
3. `rank_by_similarity(query, documents)` finds the closest sentences. It powers the topic search.

**TF-IDF in simple words.** Each sentence becomes a list of numbers, one per word. A word counts more if it is
in this sentence (TF) and less if it is in every sentence (IDF). "Patient" is everywhere, so it says little;
"asthma" says a lot. *Cosine similarity* then compares two lists: 0 means no shared words, 1 means the same.

Plain TF-IDF sees no link between "high blood pressure" and "hypertension". The app therefore adds the
concept name to both texts before comparing them.

**Why not embeddings or a language model?** Embeddings need PyTorch and a model download of hundreds of
megabytes, and their scores are hard to explain. A paid language model would also send data to another company
and can give different answers to the same question. Neither is needed for a working baseline.

**Key rule.** Similarity never decides an outcome. "No asthma" and "asthma" are very similar texts with
opposite meanings.

**Try it**

```powershell
python -c "from src.nlp import find_concepts; print(find_concepts('T2DM or COPD'))"
```

**Common error.** A condition is not recognised. Add it to `medical_concepts.json`, then restart the app.

---

## 5. `src/statements.py`: deciding one rule

This is the heart of the project, and the best part to explain in an interview.

**Problem it solves.** Decide whether "Type 2 diabetes and HbA1c ≥ 7%" is true for a profile.

**The four steps**
1. **Find facts** in the sentence: type 2 diabetes; HbA1c at least 7.
2. **Look up** each fact in the profile: True, False or None (not stated).
3. **Check the leftover words.** If important words remain, the rule is not fully understood.
4. **Combine** the facts.

**Why the leftover check matters.** The rule is "Severe asthma needing hospital care" and the patient has
asthma. A keyword matcher says MATCH. This app sees the leftover words "severe needing hospital care" and
says UNKNOWN.

**Three-valued logic**

| Rule | Facts | Result |
|---|---|---|
| A **and** B | True, None | None: B could still fail |
| A **and** B | False, None | False: it has already failed |
| A **or** B | True, None | True: one is enough |
| A **or** B | False, None | None: B could still be true |

**Exclusions are reversed.** If an exclusion is true, the patient is excluded, so the outcome is NOT_MATCH.
If it is false, the outcome is MATCH. `check_statement` in `matching.py` does this.

**Main function.** `evaluate_statement(text, profile, is_exclusion)` returns `(truth, explanation)`.

**Try it**

```powershell
python -c "from src.models import PatientProfile; from src.statements import evaluate_statement; print(evaluate_statement('Severe asthma', PatientProfile(condition='Asthma')))"
```

**Debugging tip.** The explanation names the wording that stopped a decision. Start there.

---

## 6. `src/matching.py` and `src/ranking.py`: the whole trial

**Problem it solves.** Run every check for a profile and a trial, then order many trials.

**Important functions**

| Function | What it does |
|---|---|
| `check_basic_criteria` | Your original age and sex check, with its bugs fixed |
| `check_condition` | Compares the studied conditions with the profile |
| `evaluate_trial` | Runs everything and returns the results and a summary |
| `summarise` | Counts outcomes and calculates the review score |
| `rank_key` | Gives the values that Python sorts by |

**Worked example.** 8 of 13 criteria are met, the condition is the same and nothing is unmet:
60 × 8/13 + 40 × 1 − 20 × 0 = 77.

**Interview question: "Is 77 the chance of being eligible?"** No. It only orders the reading list. One unmet
exclusion rules a patient out even when the other twenty rules are met. That is why conflicts are listed last
whatever their score.

**Try it:** `python -m pytest tests/test_basic_matching.py`

---

## 7. `src/database.py`: remembering things

**Problem it solves.** Without it, profiles disappear at restart and each search calls the API again.

**Tables.** `profiles`, `trials`, `searches` and `match_results`. The `searches` table is also the cache: an
identical search within 24 hours reuses the stored answer.

**Ideas to know**
- *Parameterised queries*: SQL uses `?` and the values are passed separately. This prevents *SQL injection*,
  where typed text is run as a command.
- *Foreign key with cascade*: deleting a profile deletes its comparisons.
- Profiles are stored as JSON text because they are always read whole.

**Try it:** `python -m pytest tests/test_services.py`

**Common errors**
- `database is locked`: another program, such as a database viewer, has the file open.
- To start fresh, stop the app and delete the `instance` folder.

---

## 8. `src/services.py` and `src/web/`: the web application

**Problem it solves.** Connect the browser to the logic.

**Why routes and services are separate.** A route knows about web addresses and forms. A service knows the
steps of a task. This is why the tests can check the caching without a browser.

| Address | Purpose |
|---|---|
| `/` | Home |
| `/profiles`, `/profiles/new`, `/profiles/<id>/edit` | Manage profiles |
| `/search` | Search, and compare when a profile is selected |
| `/trials/<nct_id>` | Trial details and topic search |
| `/trials/<nct_id>/compare?profile_id=<id>` | Full comparison |
| `/history` | Earlier searches and comparisons |
| `/api/search`, `/api/profiles/<id>/matches/<nct_id>` | The same information as JSON |

**Ideas to know**
- *Template*: an HTML file with gaps that Flask fills in. Jinja escapes typed text, so a profile named
  `<script>` can't run code.
- *Form token*: each form carries a secret value, so another website can't submit a form to your app (CSRF).
- *Application factory*: `create_app()` builds the app. Tests call it with a temporary database.

**Common errors**
- `Address already in use`: the app is already running. Stop it, or set `$env:PORT = "5001"`.
- "The form has expired": the app was restarted. Reload the page.
- The design looks old after you edit the CSS: press Ctrl+F5.

---

## 9. `tests/` and `evaluation/`: proving that it works

**Tests** ask whether the code does what it was written to do. **Evaluation** asks how often the rules agree
with a person. They are different questions.

`evaluation/labelled_statements.json` holds 70 statements with hand-written answers. The script separates two
kinds of mistake:

- **Too cautious**: it said UNKNOWN when a person could decide. This costs time.
- **Wrong definite answer**: it said MATCH or NOT_MATCH incorrectly. This is the harmful kind.

The rules were also tried on 90 new real trials. About 8% of the rules got a definite answer, and 5 of those 105
answers were wrong. One example: "age ranges: 19-35 and above 65" was read as "above 65" only. Reading real
results finds mistakes that invented examples miss. The README has the details.

**Be honest about the numbers.** The same author wrote the statements and the rules, and the set is small. The
result shows how the rules behave. It does not show clinical accuracy.

---

## Questions an interviewer may ask

1. **Why not use a language model?** See section 4: cost, privacy, and answers that can be explained.
2. **What was the hardest part?** Knowing when *not* to answer. See the leftover check in section 5.
3. **What did you find in your first version?** "6 Months" was read as 6 years. See the inspection report.
4. **How would you extend it?** Dates for diagnoses, a standard vocabulary, and labels from a clinician.
5. **How do you handle API failure?** Retries, one error type, then the saved copy with a notice.

Before an interview, change one thing yourself. For example, add a condition to the vocabulary with a test for
it, or add a measurement to `MEASUREMENTS` in `models.py` and its names to `_MEASUREMENT_NAMES` in
`statements.py`.

# TrialMatch AI

TrialMatch AI finds clinical trials on [ClinicalTrials.gov](https://clinicaltrials.gov) and compares
their eligibility rules with a **fictional** patient profile. Each rule is marked as met, not met or
unknown, with the reason.

> **This is a research and learning tool.** It is not medical advice and does not decide who can join a
> trial. Only the trial team can confirm eligibility. Never enter a real person's details.

![Comparison page in demo mode](docs/screenshots/compare.png)

## The problem

Trial eligibility rules are long, unstructured text. Reading twenty rules for each of ten trials is slow,
and a keyword search can mislead: "no history of asthma" contains the word "asthma". TrialMatch AI splits
the text into separate rules, decides the ones that can be decided safely, and points out the rest.

## Features

- Live search of ClinicalTrials.gov with a status filter, paging, retries and a local cache
- Fictional patient profiles with conditions, medication, lifestyle and seven measurements
- Checks for age, sex, condition, and every inclusion and exclusion rule
- Three outcomes only: `MATCH`, `NOT_MATCH`, `UNKNOWN`. Missing information is never a match
- An explanation for every result
- Topic search inside a trial's rules, which understands known synonyms
- Transparent ordering of trials, with recruitment status kept out of the score
- Demo mode with fictional trials, which works without internet
- No paid API, API key or language model

## Technology

| Part | Choice | Why |
|---|---|---|
| Backend | Python 3.14, Flask | Small, and easy to explain |
| Trial data | ClinicalTrials.gov API v2, requests | Official, public and free |
| Language processing | Rules, a medical vocabulary, TF-IDF (scikit-learn) | Reproducible, offline and explainable |
| Database | SQLite | Built into Python, nothing to install |
| Frontend | HTML, CSS, a little JavaScript | No build step |
| Tests | pytest | Standard |

## Architecture

```
Browser
   |
src/web/routes.py            reads the request, chooses the page
   |
src/services.py              decides the steps: cache, API, matching, saving
   |-- src/trials_api.py     ClinicalTrials.gov  (or src/demo_client.py)
   |-- src/database.py       SQLite
   |-- src/matching.py       runs all checks for one profile and one trial
          |-- src/criteria.py     splits eligibility text into rules
          |-- src/statements.py   decides one rule
          |-- src/nlp.py          finds medical terms, measures similarity
          |-- src/ranking.py      counts outcomes, calculates the review score
```

## Folder structure

```
TrialMatch-AI/
  run.py                     starts the app
  requirements.txt           libraries
  .env.example               optional settings
  test_api.py                original live check of the API
  test_matching.py           original live check of basic matching
  src/                       application code (see above)
    config.py, models.py, profiles.py
    data/                    vocabulary, example profiles, fictional trials
    web/                     routes, templates, CSS, JavaScript
  tests/                     automated tests, no internet needed
  evaluation/                labelled statements and the evaluation script
  docs/                      learning guide, inspection report, screenshots
```

## Install on Windows

You need Python 3.12 or newer. The app was developed on 3.14. In PowerShell:

```powershell
cd TrialMatch-AI
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks the activation script, run this once and try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

## Run

```powershell
python run.py
```

Open <http://127.0.0.1:5000>. Press Ctrl+C in the terminal to stop.

Demo mode, with fictional trials and no internet:

```powershell
$env:DEMO_MODE = "1"
python run.py
```

To go back to live data: `Remove-Item Env:DEMO_MODE`

## Example workflow

1. On the home page, choose **Start with an example profile**, then **Save profile**.
2. Choose **Search**. The condition is already filled in.
3. Open a trial to see which rules are met, not met and unknown.
4. Use the filter buttons to look at the unknown rules first. They are the questions for the trial team.
5. Open **Trial details** and search its rules for a topic, such as "high blood pressure".

## Screenshots

These show demo mode, so the trials are fictional.

| Search results | Profile form |
|---|---|
| ![Search results](docs/screenshots/search.png) | ![Profile form](docs/screenshots/profile.png) |

## How the review score works

The score orders trials for reading. **It is not a probability of being eligible.**

- up to 60 points for the share of criteria that are met
- up to 40 points for how closely the trial's condition fits (same 40, related 20, no link 0)
- minus 20 points for each criterion that is not met, never below 0

Trials with a conflict are listed last. Within each group, trials open to participants come first, then the
highest score. The order covers the page of results being shown, not the whole registry.

## Tests and evaluation

```powershell
python -m pytest
python -m evaluation.evaluate
```

The tests replace the internet with prepared answers. To check the live API: `python test_api.py`

**Labelled statements.** 70 statements in the style of real trial text, labelled by hand for the three
example profiles:

| | First run | After improvements |
|---|---|---|
| Correct | 60 | 62 |
| Too cautious: `UNKNOWN` where a person could decide | 10 | 8 |
| Wrong `MATCH` or `NOT_MATCH` | 0 | 0 |

**Real trials.** On 1 January 2027 the rules ran on 90 live trials that had not been looked at while writing
them (asthma, hypertension, allergic rhinitis and type 2 diabetes). Of 1,290 inclusion and exclusion rules,
105 (8%) got a definite answer and the rest stayed `UNKNOWN`. All 105 were then read one by one: 5 (5%) were
judged wrong. Those five patterns now give `UNKNOWN`.

**What this does not show:** the labels and the review were done during development, not by a clinician, and
the samples are small. The numbers describe how the rules behave. They are not a measure of clinical accuracy.

## Limitations

- About nine in ten rules of real trials stay `UNKNOWN`. Most need details that a short profile does not
  have. Time limits ("within 6 months"), severity and exceptions are recognised but
  not judged.
- The vocabulary has about 150 conditions and medications, written by hand. It is not a clinical terminology.
- Similarity compares wording and known synonyms. It does not understand meaning in general.
- A rule can repeat the registry's age or sex limit, so the same requirement may be counted twice.
- A condition in the history can be current or past. The app does not tell them apart.
- It runs on one computer, for one user, without accounts.

## Future improvements

- Use a standard medical vocabulary such as MeSH or SNOMED CT
- Store dates for diagnoses and medication, so that time limits can be checked
- Compare TF-IDF with biomedical sentence embeddings on a larger labelled dataset
- Have someone with clinical knowledge label real eligibility rules

## Ethics and privacy

- Use fictional profiles only. Profiles stay in a local file and are never sent to ClinicalTrials.gov.
  Only the condition, status filter and trial ID are sent.
- The app shows uncertainty instead of hiding it, and never states that someone is eligible.
- Trial information belongs to its source and may be out of date. Check the official record.

## Learn how it works

The [learning guide](docs/LEARNING_GUIDE.md) explains every module in simple terms.

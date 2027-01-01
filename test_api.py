from src.trials_api import search_trials
results = search_trials("asthma", page_size=3)

for trial in results:
    print("\nTrial ID:", trial["nct_id"])
    print("Title:", trial["title"])
    print("Status:", trial["status"])
    print("Minimum age:", trial["minimum_age"])
    print("Maximum age:", trial["maximum_age"])
    print("Sex:", trial["sex"])
    print("Study type:", trial["study_type"])

    print("\nEligibility criteria:")
    criteria = trial["eligibility_criteria"]

    if criteria:
        print(criteria[:1000])
    else:
        print("Not provided")

    print("=" * 70)

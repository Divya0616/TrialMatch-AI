"""The shared data shapes: a patient profile and the result of one check."""

from dataclasses import asdict, dataclass, field, fields

MATCH = "MATCH"
NOT_MATCH = "NOT_MATCH"
UNKNOWN = "UNKNOWN"

# key: (label, unit, lowest accepted value, highest accepted value)
MEASUREMENTS = {
    "bmi": ("Body mass index (BMI)", "kg/m²", 10, 90),
    "ecog": ("ECOG performance status", "", 0, 5),
    "hba1c": ("HbA1c", "%", 3, 20),
    "egfr": ("eGFR", "mL/min/1.73 m²", 1, 200),
    "fev1": ("FEV1", "% predicted", 5, 150),
    "systolic_bp": ("Systolic blood pressure", "mmHg", 50, 300),
    "diastolic_bp": ("Diastolic blood pressure", "mmHg", 20, 200),
}


@dataclass
class PatientProfile:
    """A synthetic patient. None or an empty list always means "not stated"."""

    label: str = ""
    age: float | None = None
    sex: str | None = None                # "FEMALE" or "MALE"
    condition: str = ""                   # the main, current condition
    history: list[str] = field(default_factory=list)            # has or had
    absent_conditions: list[str] = field(default_factory=list)  # never had
    medications: list[str] = field(default_factory=list)        # takes now
    absent_medications: list[str] = field(default_factory=list)  # does not take
    smoking: str | None = None            # "CURRENT", "FORMER" or "NEVER"
    pregnant: bool | None = None
    breastfeeding: bool | None = None
    measurements: dict[str, float] = field(default_factory=dict)
    id: int | None = None

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        known = {f.name for f in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in known})


@dataclass
class CriterionResult:
    """The outcome of comparing one requirement with one profile."""

    category: str      # "age", "sex", "condition", "inclusion", "exclusion", "other"
    text: str          # the requirement, as the trial words it
    outcome: str       # MATCH, NOT_MATCH or UNKNOWN
    explanation: str   # why, in plain English
    related_fact: str | None = None      # closest profile fact (for information)
    similarity: float | None = None      # text similarity to that fact, 0 to 1

    def to_dict(self):
        return asdict(self)

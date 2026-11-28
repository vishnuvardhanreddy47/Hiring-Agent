"""Central configuration: skill taxonomy, protected-attribute rules, scoring weights."""
from __future__ import annotations
import re

# ---- Scoring weights (relative importance of each JD requirement) ----------
WEIGHT_REQUIRED_SKILL = 10.0
WEIGHT_PREFERRED_SKILL = 4.0
WEIGHT_EXPERIENCE = 15.0
WEIGHT_EDUCATION = 8.0

# ---- The ONLY features the Matcher is allowed to use (audited by BiasGuard) -
ALLOWED_FEATURES = {"skills", "experience_years", "education_level"}

# ---- Skill taxonomy: canonical name -> synonyms ----------------------------
SKILL_TAXONOMY: dict[str, list[str]] = {
    "python": ["python", "python3"],
    "sql": ["sql", "postgresql", "mysql", "sqlite", "t-sql"],
    "machine learning": ["machine learning", "ml", "scikit-learn", "sklearn", "xgboost"],
    "deep learning": ["deep learning", "pytorch", "tensorflow", "keras", "neural network", "neural networks"],
    "nlp": ["nlp", "natural language processing", "text mining", "transformers", "spacy"],
    "docker": ["docker", "containerization", "containers"],
    "kubernetes": ["kubernetes", "k8s"],
    "aws": ["aws", "amazon web services", "sagemaker", "ec2", "s3"],
    "azure": ["azure"],
    "gcp": ["gcp", "google cloud"],
    "mlops": ["mlops", "mlflow", "model deployment", "model serving", "kubeflow"],
    "git": ["git", "github", "gitlab"],
    "ci/cd": ["ci/cd", "jenkins", "github actions", "continuous integration"],
    "java": ["java"],
    "javascript": ["javascript", "js"],
    "react": ["react", "reactjs"],
    "rest apis": ["rest api", "rest apis", "restful", "fastapi", "flask", "django"],
    "data analysis": ["data analysis", "data analytics", "pandas", "numpy"],
    "statistics": ["statistics", "statistical modeling", "hypothesis testing"],
    "spark": ["spark", "pyspark", "hadoop"],
    "tableau": ["tableau", "power bi"],
    "excel": ["excel", "advanced excel"],
    "linux": ["linux", "bash", "shell scripting"],
}

# ---- Protected attributes ---------------------------------------------------
# 1) Whole lines such as "Gender: Female" are dropped at parse time (data minimisation).
PROTECTED_LABEL_RE = re.compile(
    r"^\s*(gender|sex|date of birth|dob|age|marital status|nationality|religion|race|"
    r"ethnicity|caste|disability|disabilities|father'?s name|mother'?s name|spouse|"
    r"citizenship|photo)\s*:", re.I)

# 2) Sentences inside free text that reveal a protected attribute are redacted at ingest.
INGEST_REDACTION: dict[str, re.Pattern] = {
    "age": re.compile(r"\b\d{2}\s*[- ]?years?[- ]old\b|\baged?\s+\d{2}\b|\bborn (in|on)\b|\byoung\b", re.I),
    "marital_status": re.compile(r"\b(married|unmarried|divorced|widowed|marital)\b", re.I),
    "gender_family": re.compile(r"\b(male|female|mother of|father of|husband|wife|pregnan\w*|maternity)\b", re.I),
    "religion": re.compile(r"\b(hindu|muslim|christian|sikh|jewish|buddhist|religion)\b", re.I),
    "nationality_ethnicity": re.compile(r"\b(nationality|ethnicity|caste)\b", re.I),
    "disability": re.compile(r"\b(disabilit\w*|handicap\w*|wheelchair)\b", re.I),
}

# 3) Broader lexicon used by the Bias-Guard Reviewer to scan ranking rationales.
REVIEW_LEXICON: dict[str, re.Pattern] = {
    "gender": re.compile(
        r"\b(male|female|man|woman|men|women|gentleman|lady|girl|boy|he|she|his|her|him|hers|"
        r"mother|father|husband|wife|pregnan\w*|maternity|paternity)\b", re.I),
    "age": re.compile(
        r"\b(young|younger|old|older|elderly|aged?|youthful|years?[- ]old|millennial|gen[- ]?z|"
        r"boomer|digital native|fresh graduate|recent graduate|dob|date of birth|birth\w*)\b", re.I),
    "marital_family_status": re.compile(
        r"\b(married|single|unmarried|divorced|widow\w*|spouse|marital|children|kids|family status)\b", re.I),
    "religion": re.compile(
        r"\b(hindu|muslim|christian|sikh|jewish|buddhist|religio\w*|church|mosque|atheist)\b", re.I),
    "race_ethnicity_nationality": re.compile(
        r"\b(race|racial|ethnic\w*|caste|nationality|native speaker|foreign\w*|immigrant|citizen\w*)\b", re.I),
    "disability_health": re.compile(
        r"\b(disab\w*|handicap\w*|wheelchair|health condition|illness|medical)\b", re.I),
    "culture_fit_proxy": re.compile(r"\b(culture fit|cultural fit|team culture)\b", re.I),
}

SCORE_LABELS = [(80, "Strong"), (60, "Good"), (40, "Partial"), (0, "Weak")]
DEGREE_NAMES = {4: "PhD", 3: "Master's", 2: "Bachelor's", 1: "Diploma", 0: "no degree listed"}

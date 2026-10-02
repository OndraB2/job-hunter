"""Konfigurace job hunteru – uprav podle sebe."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "jobs.sqlite3"

# Dotazy, které se pošlou do vyhledávání na každém portálu.
SEARCH_QUERIES = ["python", "django", "flask", "fastapi", "nuxt"]

# Technologie, které hledáme v nabídkách: tag -> regex (case-insensitive).
# "primary" = důvod nabídku uložit, "secondary" = jen doplňkový tag.
PRIMARY_TECH = {
    "python": r"python(?:u|em|a)?",  # + české tvary
    "django": r"djang(?:o|a|u|em)",
    "flask": r"flask",
    "fastapi": r"fast\s?api",
    "nuxt": r"nuxt(?:\.?js)?",
}
SECONDARY_TECH = {
    "vue": r"vue(?:\.?js)?",
    "celery": r"celery",
    "sqlalchemy": r"sqlalchemy",
    "pydantic": r"pydantic",
    "postgres": r"postgre(?:s|sql)",
    "redis": r"redis",
    "docker": r"docker",
    "kubernetes": r"kubernetes|k8s",
    "rest": r"rest(?:ful)?\s?api",
    "graphql": r"graphql",
    "typescript": r"typescript",
    "aws": r"aws",
}

# Klasifikace role podle názvu pozice (první shoda vyhrává).
ROLE_PATTERNS = [
    ("fullstack", r"full[\s-]?stack"),
    ("backend", r"back[\s-]?end|python\s+(?:developer|engineer|programátor|vývojář)|django|flask|fastapi|api\s+developer"),
    ("frontend", r"front[\s-]?end|nuxt|vue"),
    ("devops", r"devops|sre|platform|cloud|infrastructure"),
    ("data", r"data|machine learning|\bml\b|\bai\b|analyti|bi\s|scientist"),
    ("qa", r"\bqa\b|test|quality"),
    ("dev", r"developer|engineer|programátor|vývojář|software"),
]

# Slušné crawlování
REQUEST_DELAY = 0.7  # s mezi requesty na stejný web
REQUEST_TIMEOUT = 20
MAX_PAGES = 10  # max stránek výsledků na jeden dotaz
FETCH_DETAILS = True  # stahovat detail nové nabídky (popis) pro přesnější matching
DETAIL_WORKERS = 4

# Minimální skóre pro zobrazení ve webu (python v názvu = 10, jen v popisu = 4,
# backend/fullstack role +8, obecný developer +4). Slabší shody jdou zobrazit přepínačem.
MIN_SCORE = 8

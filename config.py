"""Konfigurace job hunteru – uprav podle sebe."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(path: Path) -> None:
    """Minimalistické načtení .env (KEY=VALUE); proměnné z prostředí mají přednost."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")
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
MAX_PAGES = 20  # max stránek výsledků na jeden dotaz (Jobs.cz má ~30 nabídek na stránku)
FETCH_DETAILS = True  # stahovat detail nové nabídky (popis) pro přesnější matching
DETAIL_WORKERS = 4

# Měna, ve které si zapisuji, kolik jsem firmě řekl (tracker).
SALARY_CURRENCY = "Kč"

# Minimální skóre pro zobrazení ve webu (python v názvu = 10, jen v popisu = 4,
# backend/fullstack role +8, obecný developer +4). Slabší shody jdou zobrazit přepínačem.
MIN_SCORE = 8

# --- AI hodnocení relevance (OpenAI) ---------------------------------------------
# Klíč a model se berou z .env (OPENAI_API_KEY, OPENAI_MODEL). Bez klíče se AI přeskočí.
AI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.4-mini")
AI_REASONING_EFFORT = os.environ.get("OPENAI_REASONING_EFFORT", "low")  # "" = neposílat (ne-reasoning modely)
AI_MIN_REGEX_SCORE = 4  # AI hodnotí jen nabídky, kde regex našel aspoň zmínku o hlavní technologii
AI_MAX_PER_RUN = 150  # strop volání na jeden běh scrapingu (kontrola nákladů)
AI_MAX_DESCRIPTION_CHARS = 8000  # delší popisy se zkrátí (typicky jde o patičky/benefity)
AI_WORKERS = 4
PROFILE_PATH = BASE_DIR / "profile.md"

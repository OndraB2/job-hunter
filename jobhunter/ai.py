"""AI hodnocení relevance nabídek vůči profilu uživatele (OpenAI Responses API)."""
import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Literal

from pydantic import BaseModel, Field

import config
from . import db

log = logging.getLogger(__name__)

INSTRUCTIONS = """\
You evaluate job postings from Czech job portals for one specific candidate.
Compare the posting against the candidate profile below and judge how well it fits.

Key questions:
- Is Python (Django/Flask/FastAPI) a core requirement of the role, only a nice-to-have,
  or barely mentioned (e.g. in a company tech overview or a list of "pluses")?
- What is the actual role: backend, fullstack, frontend, data/BI/analytics, devops/SRE,
  QA/testing, or something else? Judge by the responsibilities, not by keywords.
- Seniority the posting asks for, and anything the profile explicitly rules out
  (location, work mode, technologies, role types).

Scoring (relevance 0-100):
- 80-100: core Python backend/fullstack work that matches the profile well.
- 50-79: relevant, but with a notable mismatch (seniority, location, partial stack).
- 20-49: Python is secondary, or the role type is not what the candidate wants.
- 0-19: not relevant.
verdict: "match" for >= 70, "maybe" for 40-69, "no" below 40.

Write `reason` in Czech: 1-2 short sentences naming the deciding factors.
Base everything only on the posting text; use "unknown" when the posting doesn't say.

<candidate_profile>
{profile}
</candidate_profile>
"""


class Assessment(BaseModel):
    relevance: int = Field(description="0-100, how well the posting fits the candidate profile")
    verdict: Literal["match", "maybe", "no"]
    python_requirement: Literal["required", "nice_to_have", "marginal", "none"]
    role_type: Literal["backend", "fullstack", "frontend", "data", "devops", "qa", "other"]
    seniority: Literal["junior", "medior", "senior", "lead", "unknown"]
    reason: str = Field(description="1-2 sentences in Czech explaining the score")


def enabled() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY"))


def load_profile() -> str:
    path = config.PROFILE_PATH
    if not path.exists():
        path = config.BASE_DIR / "profile.example.md"
        log.warning("Chybí profile.md – AI hodnotí podle profile.example.md")
    return path.read_text()


def _job_text(row) -> str:
    desc = row["description"] or ""
    if len(desc) > config.AI_MAX_DESCRIPTION_CHARS:
        desc = desc[:config.AI_MAX_DESCRIPTION_CHARS] + " […zkráceno]"
    parts = [
        f"Title: {row['title']}",
        f"Company: {row['company']}",
        f"Location: {row['location'] or 'unknown'}",
        f"Work mode (detected): {(row['work_mode'] or '').strip(',') or 'unknown'}",
        f"Salary: {row['salary'] or 'not stated'}",
        f"Description:\n{desc or '(description not available - judge from the title)'}",
    ]
    return "\n".join(parts)


class Assessor:
    def __init__(self, client=None):
        if client is None:
            from openai import OpenAI  # import až tady, ať projekt jde spustit i bez AI
            client = OpenAI(max_retries=3)
        self.client = client
        self.instructions = INSTRUCTIONS.format(profile=load_profile().strip())
        self.input_tokens = 0
        self.output_tokens = 0

    def assess(self, row) -> Assessment:
        kwargs = {}
        if config.AI_REASONING_EFFORT:
            kwargs["reasoning"] = {"effort": config.AI_REASONING_EFFORT}
        response = self.client.responses.parse(
            model=config.AI_MODEL,
            instructions=self.instructions,
            input=_job_text(row),
            text_format=Assessment,
            store=False,
            **kwargs,
        )
        if response.usage:
            self.input_tokens += response.usage.input_tokens
            self.output_tokens += response.usage.output_tokens
        result = response.output_parsed
        if result is None:
            raise ValueError("Model nevrátil strukturovaný výstup")
        result.relevance = max(0, min(100, result.relevance))
        return result


def assess_pending(limit: int = config.AI_MAX_PER_RUN, redo: bool = False,
                   report: Callable[[str], None] = print, assessor: Assessor | None = None) -> dict:
    """Ohodnotí dosud nehodnocené nabídky (nebo všechny při redo). Vrací statistiku."""
    rows = db.jobs_for_ai(config.AI_MIN_REGEX_SCORE, limit, redo)
    if not rows:
        report("AI: nic k hodnocení")
        return {"assessed": 0, "errors": 0}
    assessor = assessor or Assessor()
    report(f"AI: hodnotím {len(rows)} nabídek modelem {config.AI_MODEL}…")

    def work(row):
        try:
            result = assessor.assess(row)
        except Exception as e:  # jedna chyba (rate limit, timeout…) nezastaví ostatní
            log.warning("AI: nabídka %s selhala: %s", row["id"], e)
            return False
        db.save_ai(row["id"], result.relevance, result.verdict,
                   json.dumps(result.model_dump(), ensure_ascii=False), config.AI_MODEL)
        return True

    with ThreadPoolExecutor(config.AI_WORKERS) as pool:
        ok = sum(pool.map(work, rows))
    stats = {"assessed": ok, "errors": len(rows) - ok,
             "input_tokens": assessor.input_tokens, "output_tokens": assessor.output_tokens}
    report(f"AI: ohodnoceno {ok}/{len(rows)} (tokeny: {assessor.input_tokens} in / "
           f"{assessor.output_tokens} out)")
    return stats

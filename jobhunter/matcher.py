import re

import config
from .models import Job
from . import workmode

_PRIMARY = {k: re.compile(rf"(?<![\w.]){v}(?!\w)", re.I) for k, v in config.PRIMARY_TECH.items()}
_SECONDARY = {k: re.compile(rf"(?<![\w.]){v}(?!\w)", re.I) for k, v in config.SECONDARY_TECH.items()}
_ROLES = [(name, re.compile(p, re.I)) for name, p in config.ROLE_PATTERNS]


def classify_role(title: str) -> str:
    for name, rx in _ROLES:
        if rx.search(title):
            return name
    return "other"


def analyze(job: Job, onsite_default: bool = False) -> Job:
    """Doplní tags, role, score a work_mode. Score 0 = nabídka není relevantní."""
    title = job.title
    body = " ".join([job.description, " ".join(job.skills)])
    job.work_mode = workmode.merge(job.work_mode, workmode.detect(f"{title} {job.location} {body}"))
    if not job.work_mode and onsite_default and len(job.description) > 200:
        job.work_mode = ["onsite"]
    tags, score = [], 0
    for tag, rx in _PRIMARY.items():
        in_title, in_body = bool(rx.search(title)), bool(rx.search(body))
        if in_title or in_body:
            tags.append(tag)
            score += 10 if in_title else 4
    if not tags:
        job.tags, job.score, job.role = [], 0, classify_role(title)
        return job
    for tag, rx in _SECONDARY.items():
        if rx.search(title) or rx.search(body):
            tags.append(tag)
            score += 1
    job.role = classify_role(title)
    score += {"backend": 8, "fullstack": 8, "dev": 4, "frontend": 2}.get(job.role, 0)
    job.tags, job.score = tags, score
    return job

"""Rozpoznání režimu práce: remote / hybrid / onsite."""
import re

MODES = ("remote", "hybrid", "onsite")
LABELS = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site", "": "Neuvedeno"}

_FULL_REMOTE = re.compile(
    r"full[y]?[\s-]?remote|100\s?%\s?remote|plně\s+(?:remote|z\s+domova|na\s+dálku|vzdáleně)"
    r"|remote[\s-]?(?:first|only)|work\s+from\s+anywhere"
    r"|práce\s+(?:převážně|plně|pouze|výhradně|jen)\s+z\s+domova", re.I)
_HYBRID = re.compile(
    r"hybrid|home[\s-]?office|částečn\w*\s+(?:práce\s+)?z\s+domova|občasn\w*\s+práce\s+z\s+domova"
    r"|možnost\w*\s+(?:\w+\s+)?práce\s+z\s+domova|\d\s*(?:x|dny|dn[ůy])\s*(?:týdně\s*)?z\s+domova"
    r"|possibility\s+to\s+work\s+remotely|partially\s+remote|remote\s+(?:work\s+)?possible", re.I)
# samotné "remote" jen v pracovním kontextu (ne "remote connectivity", "remote workforces")
_REMOTE = re.compile(
    r"remote(?:ly)?\s+(?:work(?!force)|job|role|position|práce|spolupráce|možn\w*|ok\b)"
    r"|(?:work(?:ing)?|pracovat)\s+remote(?:ly)?|(?:or|nebo)\s+remote|remote\s+(?:or|nebo)\b"
    r"|[|(/]\s*remote\b|\bremote\s*[|)/]|^remote$|na\s+dálku|z\s+domova", re.I | re.M)
_ONSITE = re.compile(r"(?<![\w-])on[\s-]?site(?!\s+parking)|in[\s-]?office|v\s+kanceláři|prezenčně", re.I)


def detect(text: str) -> list[str]:
    """Režimy zmíněné v textu (může jich být víc, např. hybrid + onsite)."""
    modes = []
    if _FULL_REMOTE.search(text):
        modes.append("remote")
    if _HYBRID.search(text):
        modes.append("hybrid")
    if not modes and _REMOTE.search(text):
        modes.append("remote")
    if _ONSITE.search(text):
        modes.append("onsite")
    return modes


def merge(*mode_lists: list[str]) -> list[str]:
    found = {m for lst in mode_lists for m in lst}
    return [m for m in MODES if m in found]


def from_db(value: str) -> list[str]:
    return [m for m in (value or "").strip(",").split(",") if m]


def to_db(modes: list[str]) -> str:
    return "," + ",".join(modes) + "," if modes else ""

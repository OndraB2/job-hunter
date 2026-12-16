"""Tracker oslovených nabídek: fáze výběrového řízení a statistiky trychtýře."""
from datetime import date, datetime, timedelta

import config

# Postup řízením. Pořadí určuje trychtýř – každá fáze zahrnuje i ty předchozí.
STAGES = ("applied", "replied", "call", "interview", "offer", "accepted")
# Konce řízení. Nejsou fáze postupu: zamítnutí po pohovoru pohovor neruší.
OUTCOMES = ("rejected", "declined", "ghosted")
ALL_STAGES = STAGES + OUTCOMES

LABELS = {
    "applied": "Oslovil jsem",
    "replied": "Odpověděli",
    "call": "Telefonát / screening",
    "interview": "Pohovor",
    "offer": "Nabídka",
    "accepted": "Přijal jsem",
    "rejected": "Zamítli mě",
    "declined": "Odmítl jsem",
    "ghosted": "Neozvali se",
}
# Krátké popisky do trychtýře (v kontextu statistiky je delší název zbytečný).
FUNNEL_LABELS = {"applied": "Oslovených", "replied": "Odpovědělo", "call": "Telefonát",
                 "interview": "Pohovor", "offer": "Nabídka", "accepted": "Přijato"}

RANK = {s: i for i, s in enumerate(STAGES, 1)}  # výsledky mají 0 – trychtýřem neposouvají
# Fáze, které znamenají, že firma odpověděla (skok rovnou na pohovor = taky odpověď).
REPLIED_RANK = RANK["replied"]

CHANNELS = ("portal", "email", "linkedin", "referral", "other")
CHANNEL_LABELS = {"portal": "Přes portál", "email": "E-mail", "linkedin": "LinkedIn",
                  "referral": "Doporučení", "other": "Jinak", "": "Neuvedeno"}

# Po kolika dnech bez odpovědi nabídnout follow-up.
FOLLOWUP_DAYS = 10

# Formy spolupráce, na které si můžu říct o peníze (klidně obě zároveň).
FORMS = ("ico", "hpp")
FORM_LABELS = {"ico": "IČO", "hpp": "HPP"}

# Za co ta částka je. Na HPP typicky měsíc, na IČO hodina nebo člověkoden.
UNITS = ("month", "hour", "md")
UNIT_LABELS = {"": "Neuvedeno", "month": "za měsíc", "hour": "za hodinu", "md": "za MD (člověkoden)"}
UNIT_SUFFIX = {"": "", "month": "/měs.", "hour": "/h", "md": "/MD"}


def parse_amount(value: str) -> int | None:
    """Částka z formuláře: '90 000', '90.000 Kč', '90k' se nepočítá – jen číslice rozhodují."""
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    return int(digits) if digits else None


def normalize_range(low: int | None, high: int | None) -> tuple[int | None, int | None]:
    """Hranice k uložení: prohozené se srovnají, jediná částka má horní mez None."""
    amounts = sorted(a for a in (low, high) if a)
    if not amounts:
        return None, None
    return amounts[0], (amounts[-1] if amounts[-1] != amounts[0] else None)


def amount(n: int | None) -> str:
    """90000 → '90 000' (nezlomitelné mezery, ať se číslo nezlomí přes řádek)."""
    return f"{n:,}".replace(",", "\u00a0") if n else ""


def salary_text(low: int | None, high: int | None, ico=False, hpp=False, unit="") -> str:
    """Co jsem řekl, jednou větou: '90 000–110 000 Kč/měs. · HPP'. Bez údajů prázdný řetězec."""
    forms = " / ".join(FORM_LABELS[f] for f, on in zip(FORMS, (ico, hpp)) if on)
    low, high = normalize_range(low, high)
    if low is None:
        return forms  # jen forma spolupráce, částku jsem neřekl
    span = f"{amount(low)}–{amount(high)}" if high else amount(low)
    return (f"{span}\u00a0{config.SALARY_CURRENCY}{UNIT_SUFFIX.get(unit, '')}"
            + (f" · {forms}" if forms else ""))


def today() -> str:
    return date.today().isoformat()


def is_open(stage: str) -> bool:
    """Běží ještě řízení? (false u zamítnutí, odmítnutí i ghostingu)"""
    return stage not in OUTCOMES


def reached_rank(stage: str, history: list[str]) -> int:
    """Nejdál, kam se přihláška kdy dostala – ne kde skončila."""
    return max(RANK.get(s, 0) for s in [stage, *history, "applied"])


def days_since(day: str) -> int | None:
    """Dní od data YYYY-MM-DD (None u prázdné hodnoty)."""
    if not day:
        return None
    try:
        return (date.today() - date.fromisoformat(day[:10])).days
    except ValueError:
        return None


def days_between(start: str, end: str) -> int | None:
    if not start or not end:
        return None
    try:
        return (date.fromisoformat(end[:10]) - date.fromisoformat(start[:10])).days
    except ValueError:
        return None


def dny(n) -> str:
    """České skloňování: 1 den, 2–4 dny, 5+ dní (a desetinné číslo s čárkou)."""
    if n is None:
        return ""
    if isinstance(n, float) and n != int(n):
        return f"{n:.1f}".replace(".", ",") + " dne"
    n = int(n)
    return f"{n} " + ("den" if n == 1 else "dny" if 2 <= n <= 4 else "dní")


def funnel(apps: list[dict]) -> list[dict]:
    """Kolik přihlášek se dostalo aspoň do které fáze, včetně konverze z předchozí."""
    out = []
    prev = 0
    for stage in STAGES:
        rank = RANK[stage]
        count = sum(1 for a in apps if a["reached"] >= rank)
        out.append({
            "key": stage,
            "label": FUNNEL_LABELS[stage],
            "count": count,
            # podíl z oslovených; u první fáze nemá smysl
            "pct": round(100 * count / out[0]["count"]) if out and out[0]["count"] else None,
            # konverze z předchozí fáze – kde to nejvíc drhne
            "pct_prev": round(100 * count / prev) if prev else None,
        })
        prev = count
    out[0]["pct"] = None
    return out


def summarize(apps: list[dict]) -> dict:
    """Souhrn pro stránku trackeru. `apps` jsou dicty s klíči stage, reached, contacted_at, replied_at."""
    total = len(apps)
    replied = [a for a in apps if a["reached"] >= REPLIED_RANK]
    reply_days = [d for d in (days_between(a["contacted_at"], a["replied_at"]) for a in replied)
                  if d is not None and d >= 0]
    open_apps = [a for a in apps if is_open(a["stage"])]
    # čeká na odpověď = běží, firma se ještě neozvala
    waiting = [a for a in open_apps if a["reached"] < REPLIED_RANK]
    return {
        "total": total,
        "funnel": funnel(apps),
        "by_stage": {s: sum(1 for a in apps if a["stage"] == s) for s in ALL_STAGES},
        "open": len(open_apps),
        "replied": len(replied),
        "reply_rate": round(100 * len(replied) / total) if total else 0,
        "avg_reply_days": round(sum(reply_days) / len(reply_days), 1) if reply_days else None,
        "waiting": len(waiting),
        "followup": sum(1 for a in waiting if (days_since(a["contacted_at"]) or 0) >= FOLLOWUP_DAYS),
    }

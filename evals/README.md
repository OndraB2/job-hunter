# Evaluace AI hodnocení

Měří, jestli AI skóre v job hunteru odpovídá tomu, co bys o nabídkách řekl*a sám*a.
Bez téhle sady je každá změna promptu nebo modelu jen dojem.

## Dva soubory, a proč

| soubor | co v něm je | v gitu |
|---|---|---|
| `dataset.jsonl` | plné texty 68 inzerátů | **ne** — repo je veřejné, inzeráty nejsou naše |
| `labels.jsonl` | klíč, název, tvůj verdikt | **ano** |

Dataset je kdykoli znovu sestavitelný z databáze (výběr je seedovaný, takže vyjde
stejný). Hodiny štítkování znovu sestavit nejdou — proto se verzuje jen to.
Spojuje se přes `key` (`zdroj:external_id`), který přežije i přebudování databáze.

## Postup

```bash
# 1. vzorek z databáze (jednorázově, i po přeinstalaci)
python evals/build_dataset.py --db data/jobs-prod-2026-12-10.sqlite3

# 2. ruční označení (dá se přerušit a pokračovat)
python evals/label.py

# 3. jak si vede současné hodnocení — zdarma, nevolá model
python evals/run_eval.py --baseline

# 4. po změně promptu nebo modelu
python evals/run_eval.py --label "novy-prompt"
python evals/run_eval.py --compare evals/results/2026-12-10T18-00-baseline.json
```

## Proč je vzorek stratifikovaný

`match` nabídek je v datech 2,4 %. Náhodných 68 řádků by jich obsahovalo jeden nebo dva
a o záchytu dobrých nabídek by to neřeklo nic. Proto se berou **všechny** `match`,
k nim vzorek `maybe` a hraniční `no` — a každý řádek si nese váhu svého stratu.

Holá přesnost přes vzorek je proto nadhodnocená směrem k těžkým případům.
Populačně vážená přesnost říká, jak by to dopadlo na celé databázi.

| stratum | co to je | populace | ve vzorku |
|---|---|---|---|
| `match` | model říká „tohle chceš" | 26 | 26 |
| `maybe_high` | nejistota blíž k shodě (55–69) | 84 | 12 |
| `maybe_low` | nejistota blíž k odmítnutí (40–54) | 55 | 12 |
| `no_boundary` | odmítnuté těsně pod hranicí (30–39) | 214 | 10 |
| `no_clear` | jasně odmítnuté (< 30) | 695 | 8 |

## Co sledovat

**Propásnuté** (`gold=match`, model `no`) jsou nejdražší chyba — nabídku jsi nikdy neuvidíl*a.
Planý poplach stojí jen pár minut čtení. Když ladíš prompt, hlídej hlavně **záchyt
u třídy `match`**; samotná přesnost jde zvednout tím, že model odmítne všechno.

**Průměrné skóre podle tvého verdiktu** musí klesat (match > maybe > no). Když ne,
model sice třídí, ale jeho číslo nenese informaci a prahy 40/70 v `jobhunter/ai.py`
jsou nastavené špatně.

## Zlaté štítky

Vyplňuje je člověk, ne model. `label.py` ukazuje modelovou odpověď teprve po tvém
rozhodnutí — jinak sada měří shodu s modelem místo správnosti.

Zapisují se do `labels.jsonl` průběžně po každé nabídce, takže se štítkování dá
kdykoli přerušit (`q`) a pokračovat.

Povinný je jen `verdict`; `python_requirement`, `role_type` a `seniority` se dají
přeskočit Enterem a metriky se počítají jen z vyplněných.

Štítky odrážejí `profile.md` v době štítkování. Když profil výrazně změníš,
projdi sadu znovu (`python evals/label.py --redo`) — jinak měříš proti starým preferencím.

# Job Hunter 🇨🇿

Prochází české pracovní portály a hledá **backend / fullstack** nabídky s technologiemi
Python, Django, Flask, FastAPI, Nuxt (+ doplňkové tagy Vue, Celery, Postgres, Docker…).
Nabídky ukládá do SQLite a zobrazuje v lokálním Flask webu s filtry.

| Zdroj | Způsob |
|---|---|
| StartupJobs.cz | JSON API (`back.startupjobs.cz`) + detail se skills |
| Jobs.cz | HTML výpis + detail nabídky |
| Prace.cz | HTML výpis + detail nabídky |
| Cocuma | HTML výpis + detail nabídky |

Inzeráty z Jobs.cz/Prace.cz často vedou na kariérní web firmy (`firma.jobs.cz`), který popis
načítá až JavaScriptem. Popis se proto bere přímo z jeho API (`jobhunter/scrapers/careersite.py`),
jinak by nabídky bez Pythonu v názvu vypadly. Nabídkám, jejichž detail se nepodařilo stáhnout,
se detail zkusí stáhnout znovu při dalším běhu.

## Instalace

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Použití

```bash
python run_scrape.py                      # všechny zdroje, dotazy z config.py
python run_scrape.py --source startupjobs # jen jeden zdroj (lze opakovat)
python run_scrape.py --query vue          # vlastní dotaz (lze opakovat)
python run_scrape.py --rescore            # přepočítat skóre po změně config.py (bez stahování)
python run_scrape.py --refetch            # znovu stáhnout detaily aktivních nabídek (po opravě scraperu)

python app.py                             # web na http://127.0.0.1:5000
```

Ve webu lze filtrovat podle technologie, role, zdroje, stáří, režimu práce, fulltextu; nabídky
označit ★ (zajímavé), skrýt ✕ nebo ✉ založit v [trackeru oslovených](#tracker-oslovených-nabídek);
odkaz **text inzerátu** otevře [detail s celým popisem](#detail-inzerátu). Tlačítko **Spustit scraping** spustí stahování na pozadí.
Stejná nabídka z Jobs.cz i Prace.cz se zobrazí jednou s odkazy na oba zdroje.

## AI hodnocení relevance (OpenAI)

Regexové skóre neumí rozlišit „Python je hlavní náplň“ od „Python výhodou“ ani poznat, že
„Data Analyst s Pythonem“ není backend. Proto se nabídky, kde regex našel aspoň zmínku
o hlavní technologii (skóre ≥ 4), pošlou OpenAI modelu spolu s tvým profilem. Výsledek:

- **AI skóre 0–100** a verdikt *vhodné / možná / nevhodné* (štítek „AI 85“ u nabídky),
- jestli je Python **nutnost / výhodou / okrajově**, skutečný typ role, seniorita,
- **zdůvodnění česky** v 1–2 větách.

Každá nabídka se hodnotí jen jednou (výsledek je v DB), na jeden běh max 150 nabídek
(`AI_MAX_PER_RUN` v `config.py`). Ve webu filtr „AI: vhodné“ a řazení „AI relevance“.
Nabídky s verdiktem *vhodné / možná* se ukážou i pod regexovým prahem – viz
[Jak funguje relevance](#jak-funguje-relevance).

**Nastavení:**

```bash
cp .env.example .env          # doplň OPENAI_API_KEY (platform.openai.com → API keys)
cp profile.example.md profile.md   # popiš, co hledáš a co ne – podle toho AI hodnotí
python run_scrape.py --ai     # ohodnotit, co v DB už je (pak už automaticky po každém scrapingu)
```

- Model: `gpt-5.4-mini` (změna přes `OPENAI_MODEL` v `.env`). U modelů bez reasoningu
  nastav `OPENAI_REASONING_EFFORT=` (prázdné).
- Po změně `profile.md`: `python run_scrape.py --ai-redo` přehodnotí všechno.
- `--limit N` omezí počet hodnocených nabídek (např. na vyzkoušení: `--ai --limit 5`).
- Bez `OPENAI_API_KEY` vše funguje jako dřív, jen bez AI.
- Spotřebované tokeny se vypíší na konci každého hodnocení – podle nich spočítáš cenu
  (ceník: https://openai.com/api/pricing).

## Detail inzerátu

Odkaz **text inzerátu** u každé nabídky (a v trackeru u oslovení) otevře `/jobs/<id>`:
celý popis uložený v databázi, AI hodnocení se zdůvodněním, tagy, režim práce, skóre
a odkazy na všechny portály, kde nabídka visí.

Text se bere z DB, ne ze živé stránky – **zůstane čitelný i poté, co firma inzerát stáhne**,
což se u starších oslovení hodí před pohovorem.

Popis se ukládá s odřádkováním, takže nadpisy („Co budeš dělat“) a odrážky zůstávají
na svých řádcích; uvnitř věty se neláme ani přes `<b>`/`<a>`. Inzeráty stažené dřív jsou
v DB jako jeden odstavec – přeformátuje je až `python run_scrape.py --refetch`.
**Pozor:** refetch změní popisy, což zneplatní jejich AI hodnocení a při dalším běhu
se budou hodnotit znovu (tedy znovu zaplatíš tokeny).

## Tracker oslovených nabídek

Záložka **Tracker** vede evidenci toho, koho jsi oslovil a jak to dopadlo – kolik firem jsi
oslovil, kolik jich odpovědělo, z kolika byl call, pohovor, nabídka.

```
Oslovil jsem → Odpověděli → Telefonát/screening → Pohovor → Nabídka → Přijal jsem
konce řízení:  Zamítli mě · Odmítl jsem · Neozvali se
```

- **Založení záznamu:** tlačítko **✉** u nabídky v seznamu. Firma, pozice a odkaz se zkopírují
  z inzerátu. Ručně přidané (LinkedIn, doporučení, web firmy) přes formulář dole na stránce trackeru.
- **Trychtýř** nahoře ukazuje, kolik přihlášek se dostalo *aspoň* do které fáze, a konverzi
  z předchozí fáze – tam je vidět, kde to nejvíc drhne. Zamítnutí po pohovoru pohovor nemaže:
  počítá se nejdál dosažená fáze, ne ta poslední.
- **Datum první odpovědi** se doplní samo při prvním posunu do fáze „Odpověděli“ a dál;
  z toho se počítá průměrná doba do odpovědi.
- **Follow-up:** co běží a firma mlčí déle než 10 dní (`FOLLOWUP_DAYS` v `jobhunter/pipeline.py`),
  se vypíše nahoře na trackeru i v navigaci. Jedním tlačítkem to jde odepsat jako „Neozvali se“.
- **Platové ohodnocení, které jsi řekl:** částka, nebo rozsah od–do, jednotka
  (za měsíc / za hodinu / za MD) a zaškrtávátka **IČO** / **HPP** (klidně obě zároveň).
  Zapisuje se na detailu záznamu v trackeru
  i rovnou v ručním přidání; vypíše se v seznamu nabídek, u textu inzerátu i v trackeru,
  ať je před dalším kolem vidět, na čem jsi se zastavil. Měna je `SALARY_CURRENCY` v `config.py`.
- **Motivační dopis**, který jsi firmě poslal, se ukládá u záznamu – dá se k němu vrátit
  před pohovorem i při psaní dalšího. V seznamu je u takových záznamů odkaz „motivační dopis“.
- **Historie** u každého záznamu: kdy co proběhlo, plus poznámky bez změny fáze
  („poslal jsem follow-up“). Pole **Další krok** (datum pohovoru) se vypíše v „Nadcházejících krocích“.
- V seznamu nabídek je u oslovených štítek fáze a filtr **Oslovení** – mimo jiné
  „Ještě neoslovené“, ať nekoukáš pořád na to, co už máš odeslané.

Data jsou ve stejné SQLite (tabulky `applications` a `app_events`), takže zálohou souboru
`data/jobs.sqlite3` zálohuješ i tracker.

## Režim práce (Remote / Hybrid / On-site)

U každé nabídky je štítek režimu, víc štítků = firma nabízí víc možností
(např. StartupJobs „hybrid + on-site“). Zdroj informace:

- **StartupJobs** – strukturované pole inzerátu (`locationPreferences`).
- **Jobs.cz** – štítek „Práce převážně z domova“ (remote) / „Možnost občasné práce z domova“
  (hybrid); bez štítku a bez zmínky v popisu → on-site.
- **Prace.cz, Cocuma** + doplnění u všech – rozpoznání z textu popisu
  (`jobhunter/workmode.py`: „hybrid“, „home office 2x týdně“, „fully remote“, „on-site“…).
- **?** = nepodařilo se zjistit (typicky detail nabídky na JS-only kariérním webu firmy).

## Jak funguje relevance

`jobhunter/matcher.py` hledá technologie v názvu, popisu a skills (regexy v `config.py`,
včetně českých tvarů jako „Pythonu“). Skóre: primární technologie v názvu +10, jen v popisu +4,
role backend/fullstack +8, obecný developer +4, každý doplňkový tag +1.
Web defaultně ukazuje nabídky se skóre ≥ `MIN_SCORE` (8) **nebo** ty, které [AI](#ai-hodnocení-relevance-openai)
označila *vhodné / možná* – regexový práh tak nepřebije hodnocení, které četlo celý inzerát.
Nabídka, která se do seznamu dostala jen díky AI, má štítek **vybrala AI**. Přepínač
**I slabé shody** sundá práh úplně (zůstane jen skóre ≥ 1, tedy aspoň jedna zmínka o technologii).
Při zvoleném filtru *AI: …* rozhoduje jen AI.

Při prvním výskytu se stáhne detail nabídky (popis); známé nabídky se jen aktualizují
(`last_seen`). Web defaultně skrývá nabídky, které nebyly vidět posledních 14 dní.

## Struktura

```
config.py               dotazy, technologie, role, limity
run_scrape.py           CLI
app.py                  Flask web
deploy/                 systemd služby + timer, install.sh pro server
jobhunter/
  ai.py                 AI hodnocení relevance (OpenAI)
  db.py                 SQLite (data/jobs.sqlite3)
  matcher.py            tagování + skóre
  pipeline.py           tracker oslovených: fáze řízení a statistika trychtýře
  runner.py             orchestrace scrapingu
  http.py               session s retry a throttlingem
  scrapers/             jeden soubor na portál, registr v __init__.py
tests/                  pytest
```

**Nový zdroj:** vytvoř třídu odvozenou od `BaseScraper` (metody `search()` a volitelně
`fetch_detail()`) v `jobhunter/scrapers/` a přidej ji do `SCRAPERS`.

HTML portály mění strukturu, takže když zdroj začne vracet 0 nabídek, zkontroluj selektory
v jeho scraperu.

## Nasazení na server (VPS + Tailscale)

Web poběží jako systemd služba (gunicorn na `127.0.0.1:5000`), scraping přes systemd timer
(pracovní dny 7, 10, 13, 16, 19 h, víkend 10 h). Ven ho pouští `tailscale serve` – UI je
dostupné **jen z tvých zařízení v Tailscale síti**, s HTTPS, veřejně ne.

Požadavky: Debian/Ubuntu se systemd, Python 3.10+, root nebo uživatel se `sudo`.
Když je port 5000 obsazený jinou aplikací, skript to ohlásí – pak `PORT=5050 bash deploy/install.sh`.

**1. Stáhnout kód na server:**

```bash
ssh uzivatel@vps
git clone git@github.com:OndraB2/job-hunter.git ~/job-hunter
```

(Server potřebuje přístup k repu – u privátního repa přidej SSH klíč serveru jako
[deploy key](https://github.com/OndraB2/job-hunter/settings/keys).)

**2. Instalace na serveru:**

```bash
cd ~/job-hunter && bash deploy/install.sh
```

Chceš přenést i lokální DB (★/skryté nabídky)? Po instalaci z notebooku:
`scp ~/Documents/ai/job-hunter/data/jobs.sqlite3 uzivatel@vps:~/job-hunter/data/`

Skript vytvoří venv, nainstaluje závislosti a systemd služby, nainstaluje Tailscale
(při prvním běhu vypíše odkaz pro přihlášení serveru do tvého účtu) a zapne `tailscale serve`.
Na konci vypíše adresu UI, např. `https://vps.tvuj-tailnet.ts.net`. Pokud `tailscale serve`
hlásí, že HTTPS není povolené, potvrď odkaz, který vypíše (zapne HTTPS certifikáty v tailnetu).

**3. Na notebooku/mobilu** nainstaluj Tailscale, přihlas se stejným účtem a otevři adresu z kroku 2.

**Aktualizace kódu:** `cd ~/job-hunter && git pull && bash deploy/install.sh`

**Užitečné příkazy na serveru:**

```bash
sudo systemctl start jobhunter-scrape      # spustit scraping hned
journalctl -u jobhunter-scrape -f          # log scrapingu
journalctl -u jobhunter-web -f             # log webu
systemctl list-timers jobhunter-scrape     # kdy proběhne další scraping
tailscale serve status                     # adresa UI
```

Rozvrh scrapingu se mění v `deploy/jobhunter-scrape.timer` (pak znovu `install.sh`).

## Testy

```bash
pytest
```

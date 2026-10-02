from .cocuma import CocumaScraper
from .jobscz import JobsCzScraper
from .pracecz import PraceCzScraper
from .startupjobs import StartupJobsScraper

# Nový zdroj = nová třída odvozená od BaseScraper + přidat sem.
SCRAPERS = {s.name: s for s in (StartupJobsScraper, JobsCzScraper, PraceCzScraper, CocumaScraper)}

from jobhunter.scrapers import careersite


class FakeHttp:
    def __init__(self, pages):
        self.pages = pages
        self.posts = []

    def get(self, url):
        return type("R", (), {"text": self.pages[url]})

    def post(self, url, headers, json):
        self.posts.append((headers, json))
        ad = {"headerText": "<p>O firmě</p>",
              "content": {"htmlContent": "<p>Hledáme <b>Python</b> vývojáře.</p>",
                          "sections": [{"title": "Požadujeme", "text": "Django"}]}}
        return type("R", (), {"json": lambda self: {"data": {"widget": {"jobAd": ad}}}})()


WIDGET = '"widgets":{"main-cs":{"id":"01b11361-d99c-47a9-a132-4d3d4e696143","apiKey":"73bd7600326252ef397815e0b0c64883"}}'


def setup_function():
    careersite._widgets.clear()


def test_is_career_site():
    assert careersite.is_career_site("https://firma.jobs.cz/detail-pozice?r=detail&id=1")
    assert not careersite.is_career_site("https://www.jobs.cz/rpd/1/")
    assert not careersite.is_career_site("https://www.prace.cz/nabidka/abc/")


def test_job_ad_id():
    assert careersite._job_ad_id("https://firma.jobs.cz/pd/2001425246/?rps=0") == "2001425246"
    assert careersite._job_ad_id("https://firma.jobs.cz/detail-pozice?r=detail&id=2001425246") == "2001425246"


def test_widget_from_js_bundle_with_redirect():
    page = '<script src="/assets/js/script.min.js?av=1"></script>'
    http = FakeHttp({
        "https://firma.jobs.cz/assets/js/script.min.js?av=1": "<meta http-equiv=\"refresh\" content=\"0;url='https://cdn/x.js'\" />",
        "https://cdn/x.js": "var cfg=" + WIDGET,
    })
    text = careersite.fetch_description(http, "https://firma.jobs.cz/detail-pozice?r=detail&id=42", page)
    headers, body = http.posts[0]
    assert headers["X-API-KEY"] == "73bd7600326252ef397815e0b0c64883"
    assert body["variables"] == {"widgetId": "01b11361-d99c-47a9-a132-4d3d4e696143",
                                 "jobAdId": "42", "host": "firma.jobs.cz"}
    assert text.startswith("Hledáme Python vývojáře.") and "Django" in text and "O firmě" in text


def test_widget_inline_in_html():
    page = ('window.__LMC_CAREER_WIDGET__.push({"apiKey":"4c3c624c5e3262dc17d68990f1dda55a",'
            '"widgetId":"7105d9d4-1c56-4bb4-9795-ea334c6fa000"});')
    http = FakeHttp({})
    careersite.fetch_description(http, "https://anect.jobs.cz/?r=detail&id=7", page)
    assert http.posts[0][0]["X-API-KEY"] == "4c3c624c5e3262dc17d68990f1dda55a"


def test_failure_returns_empty():
    http = FakeHttp({})  # stránka bez konfigurace widgetu
    assert careersite.fetch_description(http, "https://firma.jobs.cz/pd/1", "<html></html>") == ""

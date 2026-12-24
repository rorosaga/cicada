"""The plain reader's words (G164 rung R2, 2026-12-23): a refusal or a sign-in page is recorded and nothing more is
tried; a page with text keeps it; the second extractor reads the same answer. Every page here is made up."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from api.services import link_enrichment, media_ingestor, net_guard, page_text, reading_walls

SAID = ("The harbour council met on Tuesday to agree the new timetable for the island ferry. "
        "Boats will leave every forty minutes, and the last one waits for the evening train. ")
MENU = "".join(f'<li><a href="/{i}">Harbour services and tickets {i}</a></li>' for i in range(80))
COOKIES = ('<div id="cookie-banner"><p>We use cookies to improve your visit and to personalise what you see.</p>'
           "<p>Some of them are set by partners who measure how our pages are used, and you can change this at any time "
           "in your privacy preferences.</p><button>Accept all</button></div>")
SETTINGS = SimpleNamespace(link_enrich_excerpt_chars=2000)


def page(body: str, title: str = "Island ferry", head: str = "") -> str:
    return f"<html><head><title>{title}</title>{head}</head><body>{body}</body></html>"


ARTICLE = page(f"<nav><ul>{MENU}</ul></nav><article><h1>Ferry times</h1><p>{SAID}</p><p>{SAID}</p></article>")
#: The page's own `<main>` is empty and its text sits elsewhere: where Cicada's finder comes back with nothing.
MISPLACED = page(f'<main></main><div class="post"><h2>Ferry times</h2><p>{SAID}</p><p>{SAID}</p></div>')
IN_DATA = page('<div id="root"></div>', head='<script type="application/ld+json">' + json.dumps(
    {"@context": "https://schema.org", "@type": "NewsArticle", "articleBody": SAID * 3}) + "</script>")
MEMBERS = IN_DATA.replace('"@type"', '"isAccessibleForFree": false, "@type"')
EMPTY = page('<div id="root"></div><noscript>You need to enable JavaScript to run this app, and this browser either has it '
             "turned off or does not support it at all.</noscript><script>boot()</script>")
MENU_ONLY = page(f"<div><ul>{MENU}</ul></div>{COOKIES}")
SIGN_IN = page('<h1>Welcome back</h1><form><label>Email</label><input type="email"><label>Password</label>'
               '<input type="password"><button>Continue</button></form>'
               "<p>By continuing you agree to the terms of the island ferry club.</p>", title="Island ferry club")
ASKS_SIGN_IN = page("<div><p>You must be logged in to see this page.</p></div>", title="Members")
CAPTCHA = page('<h1>ferry.example</h1><p>Verify you are human by completing the action below.</p>'
               "<p>ferry.example needs to review the security of your connection before proceeding.</p>"
               "<script>window._cf_chl_opt={}</script>", title="Just a moment...")
REFUSED = page("<h1>Access Denied</h1><p>You don't have permission to access this page on this server. If you think this "
               "is a mistake, write to the site with the reference number below and the time it happened.</p>"
               "<p>Reference 18.2f0a</p>", title="Access Denied")


def answer(monkeypatch, html: str | bytes, *, status: int = 200, headers: dict | None = None) -> list[str]:
    """The real transport over a made-up answer; returns the list of addresses asked for."""
    asked: list[str] = []
    body = html if isinstance(html, bytes) else html.encode()

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(status, content=body, headers={"content-type": "text/html", **(headers or {})})

    async def public(url):
        return True

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: real(**{k: v for k, v in kw.items() if k != "event_hooks"},
                                          transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(net_guard, "is_fetchable_url_async", public)
    return asked


def fetch(url: str = "https://ferry.example/times") -> link_enrichment.FetchResult:
    return asyncio.run(link_enrichment.default_fetch(url, SETTINGS))


@pytest.fixture
def no_extractor(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("no text is looked for on this page")

    monkeypatch.setattr(page_text, "_second", boom)
    monkeypatch.setattr(page_text, "read", boom)


# ---- a page with text -----------------------------------------------------------------------------------------------


def test_a_page_with_text_keeps_exactly_what_cicadas_own_finder_took(monkeypatch):
    monkeypatch.setattr(page_text, "_second", lambda html: pytest.fail("the second extractor is not needed"))
    assert page_text.read(ARTICLE, 2000) == link_enrichment._extract_visible_text(ARTICLE, 2000)


@pytest.mark.parametrize("html", [MISPLACED, IN_DATA])
def test_the_second_extractor_reads_the_same_answer(monkeypatch, html):
    assert len(link_enrichment._extract_visible_text(html, 2000)) < 100
    asked = answer(monkeypatch, html)
    got = fetch()
    assert got.status == "ok" and "every forty minutes" in got.text and len(got.text) <= 2000
    assert asked == ["https://ferry.example/times"], "one request a page"


def test_a_menu_longer_than_the_excerpt_no_longer_hides_the_article():
    html = page(f"<div><ul>{MENU}</ul></div><div><p>{SAID}</p><p>{SAID}</p></div>")
    assert "forty minutes" not in link_enrichment._extract_visible_text(html, 2000)
    assert "forty minutes" in page_text.read(html, 2000)


@pytest.mark.parametrize("text", [
    "島のフェリーの新しい時刻表について、港湾評議会は火曜日に会議を開きました。船は四十分ごとに出発し、最終便は夕方の列車を待ちます。"
    "運賃は変わりませんが、冬の間は朝の便が一本減ります。",
    "Совет гавани во вторник утвердил новое расписание парома на остров. Суда будут отходить каждые сорок минут, "
    "а последнее дождётся вечернего поезда.",
])
@pytest.mark.parametrize("where", ["article", "elsewhere"])
def test_another_language(text, where):
    body = f"<article><p>{text}</p></article>" if where == "article" else f"<main></main><div><p>{text}</p></div>"
    assert text[:20] in page_text.read(page(body), 2000)


def test_a_page_that_names_its_charset_only_in_itself_is_read_in_it(monkeypatch):
    text = "Совет гавани во вторник утвердил новое расписание парома на остров, и суда будут отходить каждые сорок минут."
    answer(monkeypatch, page(f"<p>{text}</p>", head='<meta charset="windows-1251">').encode("windows-1251"))
    assert text in fetch().text


@pytest.mark.parametrize("raw,name", [
    (b'<meta charset="shift_jis">', "shift_jis"), (b"<p>none</p>", "utf-8"), (b'<meta charset="no-such">', "utf-8"),
    (b'<meta charset="utf-16">', "utf-8"), (b'<meta charset="base64">', "utf-8"),
])
def test_declared_charset(raw, name):
    assert link_enrichment._declared_charset(raw) == name


# ---- a page with none -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("html", [MENU_ONLY, EMPTY, "", page(COOKIES), page(f"<main><ul>{MENU}</ul></main>")])
def test_menus_cookie_notices_and_empty_pages_are_not_text(monkeypatch, html):
    assert page_text.read(html, 2000) == ""
    answer(monkeypatch, html)
    assert fetch().status == "failed:empty_body"


def test_a_page_nested_past_pythons_recursion_limit_is_still_read():
    deep = '<div class="x">' * 3000 + f"<p>{SAID}</p><p>{SAID}</p>" + "</div>" * 3000
    assert "forty minutes" in page_text.read(page(deep), 2000)


def test_a_recipe_for_cookies_is_not_a_cookie_notice():
    recipe = "Cream the butter and sugar, fold in the flour, and rest the dough for an hour before you shape the cookies. "
    assert "Cream the butter" in page_text.read(page(f'<div class="cookie-recipe"><p>{recipe * 2}</p></div>'), 2000)


def test_words_the_publisher_marks_as_members_only_are_not_taken_from_its_data():
    assert page_text.read(IN_DATA, 2000) and page_text.read(MEMBERS, 2000) == ""


def test_without_the_second_extractor_the_page_is_as_empty_as_before(monkeypatch):
    import trafilatura

    monkeypatch.setattr(trafilatura, "extract", lambda *a, **k: 1 / 0)
    assert page_text.read(MISPLACED, 2000) == ""
    assert page_text.read(ARTICLE, 2000)


# ---- a wall, before any text is looked for --------------------------------------------------------------------------


@pytest.mark.parametrize("html,status", [(CAPTCHA, "blocked"), (REFUSED, "blocked"), (SIGN_IN, "login_wall"),
                                         (ASKS_SIGN_IN, "login_wall")])
def test_a_wall_answered_200_is_recorded_and_nothing_more_is_tried(monkeypatch, no_extractor, html, status):
    asked = answer(monkeypatch, html)
    got = fetch()
    assert (got.status, got.text) == (status, None)
    assert len(asked) == 1
    assert status in link_enrichment.FINAL_STATUSES, "never asked for again"
    assert reading_walls.wall_kind("https://ferry.example/times", {"fetch_status": status}) in ("refused", "login")
    sites = link_enrichment.SiteRecord(__import__("datetime").date(2026, 12, 23), 30)
    sites.answered("https://ferry.example/times", status)
    assert sites.held("https://ferry.example/other")


def test_a_bot_check_under_any_status_is_a_refusal(monkeypatch, no_extractor):
    answer(monkeypatch, "<html></html>", status=503, headers={"cf-mitigated": "challenge"})
    assert fetch().status == "blocked"


def test_a_page_about_walls_is_a_page():
    about = page(f"<article><h1>Access denied: how captchas took over</h1><p>Sites ask you to verify you are human. "
                 f"{SAID * 8}</p></article>", title="Access denied: how captchas took over")
    beside = page(f'<form><input type="password"></form><article><p>{SAID * 2}</p></article>', title="Ferry times")
    comments = page("<p>Photos of the ferry.</p><p>You must be logged in to post a comment.</p>")
    ordinary = page(f'<p>{SAID}</p><script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>')
    for html in (about, beside, comments, ordinary):
        assert not page_text.refused(html) and not page_text.sign_in(html)


def test_the_save_time_read_records_a_wall_too(monkeypatch):
    async def public(url):
        return True

    monkeypatch.setattr(net_guard, "is_fetchable_url_async", public)

    async def read(html):
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: httpx.Response(200, text=html, headers={"content-type": "text/html"}))) as client:
            return await media_ingestor._enrich_opengraph(
                "https://ferry.example/times", client, media_ingestor.MediaMeta(title="Saved title"))

    said = '<meta property="og:description" content="What the page says of itself.">'
    assert asyncio.run(read(CAPTCHA)).fetch_status == "blocked"
    kept = asyncio.run(read(SIGN_IN.replace("</head>", said + "</head>")))
    assert (kept.fetch_status, kept.description) == ("login_wall", "What the page says of itself.")
    assert asyncio.run(read(ARTICLE)).fetch_status is None


def test_only_the_extractor_of_the_library_is_used():
    api = Path(page_text.__file__).resolve().parents[1]
    users = {p.name: p.read_text() for d in ("services", "routers") for p in (api / d).rglob("*.py")
             if "trafilatura" in p.read_text()}
    code = [ln for text in users.values() for ln in text.splitlines() if "import" in ln and "trafilatura" in ln]
    assert code == ["        from trafilatura import extract"], "its own fetcher would be a second, unguarded request"

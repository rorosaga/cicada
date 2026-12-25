"""What a fetched page says, read from the bytes the plain reader already holds (G164 rung R2, 2026-12-23).

No request is made here, ever: ``link_enrichment._stream_html`` fetched the page once, and everything below reads that
answer. In order:

1. **A refusal answered with status 200** (:func:`refused`): a bot check, a captcha, an "access denied". The transport
   records it as ``blocked`` like a 403, so no reader goes on to the text and the site is not asked again.
2. **A sign-in page at the saved address itself** (:func:`sign_in`), ``login_wall``: as final.
3. **The words** (:func:`read`): Cicada's own finder first, and what it finds stays as it was. Only where that holds no
   real text does trafilatura read the same page. Neither finding any is an empty page.

**What counts as real text** (:func:`_own_words`, :func:`_words_of`): at least :data:`MIN_WORDS_CHARS` characters outside
links, buttons, form choices and menus, in pieces long enough to be a sentence, and outside a cookie notice. A menu, a
cookie banner and a list of links have next to none, however long they are.

Both wall checks fire only on a page with little real text, so an article about captchas, or one beside a small sign-in
form, is read as an article.
"""

from __future__ import annotations

import re

from loguru import logger

#: Fewer characters of real text than this is a page with no text.
MIN_WORDS_CHARS = 100
#: A piece shorter than this is a label, not a sentence (a table cell or a paragraph counts at any length).
MIN_PIECE_CHARS = 25
#: A refusal page explains itself in a few lines. More real text than this is a page about something.
REFUSAL_MAX_CHARS = 1200
#: The same bound where only a sentence of the page, not its title or its code, says it is a refusal or a sign-in.
PHRASE_MAX_CHARS = 200

#: Never the page's words: what is pressed, chosen or never shown.
_NOT_WORDS = frozenset({"a", "button", "label", "select", "option", "textarea", "nav", "footer", "aside", "menu",
                        "noscript", "template", "script", "style", "svg", "head", "title"})
_BLOCKS = frozenset({"p", "div", "li", "td", "th", "dd", "dt", "pre", "blockquote", "section", "article", "main",
                     "body", "header", "figcaption", "h1", "h2", "h3", "h4", "h5", "h6", "form", "ul", "ol", "tr"})
_ANY_LENGTH = frozenset({"p", "td", "th", "dd", "dt", "pre", "blockquote"})
#: Scripts that write without spaces say as much in fewer characters: one of these counts as two and a half.
_DENSE_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f]")

_COOKIE_RE = re.compile(r"\bcookies?\b|クッキー|файл\w* cookie", re.IGNORECASE)
_CONSENT_RE = re.compile(
    r"\bwe use\b|\bthis (web)?site uses\b|accept|consent|privacy|preferences|personali[sz]|"
    r"utilizamos|usamos|aceptar|aceitar|privacidad|utilisons|accepter|confidentialit|verwende[nt]|zustimm|akzeptier|"
    r"datenschutz|utilizziamo|accett", re.IGNORECASE)
_BANNER_NAME_RE = re.compile(r"cookie|consent|gdpr|onetrust|cmp-", re.IGNORECASE)
_BANNER_MAX_CHARS = 2000

#: The code of a bot check. ``/cdn-cgi/challenge-platform/`` alone is not one: Cloudflare puts it in ordinary pages.
_CHECK_CODE_RE = re.compile(
    r"_cf_chl_opt|id=[\"']challenge-(form|error-text|running)|captcha-delivery\.com|id=[\"']px-captcha|"
    r"Incapsula incident ID|window\.gokuProps|sec-if-cpt-container|/\.well-known/sgcaptcha", re.IGNORECASE)
_REFUSAL_TITLE_RE = re.compile(
    r"^\s*(just a moment|un momento|einen moment|un instant|um momento|attention required|"
    r"(error )?(401|403|429)\b.{0,40}|access (to this page (has been |is ))?(denied|blocked)|acceso denegado|"
    r"acesso negado|accès refusé|zugriff verweigert|accesso negato|forbidden|robot check|are you (a )?(robot|human)|"
    r"(human|bot|security) (verification|check)|verify(ing)? (that )?you are (a )?human|pardon our interruption|"
    r"captcha|too many requests)[\s.…!?]*([|\u2013\u2014:-].{0,60})?$", re.IGNORECASE)
_REFUSAL_PHRASE_RE = re.compile(
    r"(verify|confirm|prove|check)(ing)? (that |if )?you('re| are) (a )?(human|not a (ro)?bot)|unusual traffic from your|"
    r"checking (your browser|if the site connection is secure)|complete the (captcha|security check)|"
    r"you have been blocked|you (don't|do not) have permission to access|"
    r"enable javascript and cookies to continue|"
    r"(verifi(ca|que)|confirm[ae]) que (eres|es|no eres|você é) (un |um )?(human|robot)|no soy un robot|"
    r"vérifiez que vous êtes humain|(dass|ob) sie (ein mensch|kein roboter) sind|"
    r"подтвердите, что вы (человек|не робот)|確認您是真人|验证您是真人|ロボットではないことを", re.IGNORECASE)

_SIGN_IN_RE = re.compile(
    r"^\s*(please )?(sign in|sign-in|log ?in|log on|iniciar? sesi[oó]n|inicia sesi[oó]n|acceder|entrar|fazer login|"
    r"faça login|anmelden|einloggen|se connecter|connexion|connectez-vous|accedi|войти|вход|ログイン|登录|登入|로그인)"
    r"([\s.…!?,|\u2013\u2014:-]|$)", re.IGNORECASE)
_SIGN_IN_PHRASE_RE = re.compile(
    r"\b(sign|log) ?in (to|or (sign|create|register|join)\b.{0,30}to) (continue|view|see|read|access)|"
    r"\byou (must|need to|have to) (be (logged|signed) in|(log|sign) in)(?! to (post|leave|comment|reply|vote))\b|"
    r"inici(a|e|ar) sesi[oó]n para|faça login para|connectez-vous pour|(melde[nt]?|loggen) sie sich (an|ein),? um|"
    r"accedi per|войдите, чтобы|ログインして|请(先)?登录", re.IGNORECASE)


def _soup(html: str):
    from bs4 import BeautifulSoup

    return BeautifulSoup(html or "", "html.parser")


def _squash(text: str) -> str:
    return " ".join(text.split())


def _weight(text: str) -> int:
    return len(text) + len(_DENSE_RE.findall(text)) * 3 // 2


def _is_cookie_notice(text: str) -> bool:
    return bool(_COOKIE_RE.search(text) and _CONSENT_RE.search(text))


def _in_banner(tag, memo: dict[int, bool]) -> bool:
    """Whether a block sits in a cookie banner: a box named like one that also talks like one (a recipe's
    ``class="cookie-recipe"`` does not), and small, so a class on the whole page never empties it."""
    walked: list[int] = []
    found = False
    while tag is not None and tag.name not in ("body", "html", "main", "article", "[document]"):
        if id(tag) in memo:
            found = memo[id(tag)]
            break
        walked.append(id(tag))
        if _BANNER_NAME_RE.search(" ".join([str(tag.get("id") or ""), *(tag.get("class") or [])])):
            text = _squash(tag.get_text(" "))
            if len(text) <= _BANNER_MAX_CHARS and _is_cookie_notice(text):
                found = True
                break
        tag = tag.parent
    memo.update(dict.fromkeys(walked, found))
    return found


def _own_words(node, limit: int | None = None) -> int:
    """How much real text ``node`` holds (within its first ``limit`` characters, which are all a reader is given)."""
    from bs4.element import CData, NavigableString

    if node is None:
        return 0
    pieces: dict[int, tuple[object, list[str]]] = {}
    seen = 0
    for string in node.descendants:
        if type(string) not in (NavigableString, CData):
            continue
        text = _squash(string)
        if not text:
            continue
        room = None if limit is None else limit - seen
        if room is not None and room <= 0:
            break
        seen += len(text) + 1
        block = None
        for parent in string.parents:
            if parent.name in _NOT_WORDS:
                break
            if block is None and parent.name in _BLOCKS:
                block = parent
        else:
            block = block or node
            pieces.setdefault(id(block), (block, []))[1].append(text if room is None else text[:room])
    banners: dict[int, bool] = {}
    total = 0
    for block, texts in pieces.values():
        text = " ".join(texts)
        if (_weight(text) >= MIN_PIECE_CHARS or block.name in _ANY_LENGTH) and not _is_cookie_notice(text) \
                and not _in_banner(block, banners):
            total += _weight(text)
    return total


def _words_of(text: str, soup) -> int:
    """How much real text the second extractor found. Its lines no longer say where they stood, so each is looked up
    among what is never the page's words (:data:`_NOT_WORDS`, a cookie banner). Data in a script is not looked up: an
    article is often only there."""
    banners: dict[int, bool] = {}
    aside = [t for t in soup.find_all(True) if t.name in _NOT_WORDS - {"script", "style", "head", "title"}
             or ((t.get("id") or t.get("class")) and _in_banner(t, banners))]
    never = "\n".join("".join(t.get_text().split()) for t in aside)
    total = 0
    for line in text.splitlines():
        line = _squash(line).lstrip("-•*| ")
        if _weight(line) >= MIN_PIECE_CHARS and "".join(line.split()) not in never and not _is_cookie_notice(line):
            total += _weight(line)
    return total


def _headings(soup) -> list[str]:
    title = soup.title.get_text(" ") if soup.title else ""
    return [_squash(t) for t in (title, *(h.get_text(" ") for h in soup.find_all(["h1", "h2"], limit=3))) if t.strip()]


def refused(html: str) -> bool:
    """Whether a page answered with status 200 is a refusal: a bot check, a captcha, an "access denied"."""
    try:
        code = bool(_CHECK_CODE_RE.search(html or ""))
        soup = _soup(html)
        titled = any(_REFUSAL_TITLE_RE.match(h) for h in _headings(soup))
        said = bool(_REFUSAL_PHRASE_RE.search(_squash(soup.get_text(" "))))
        if not (code or titled or said):
            return False
        words = _own_words(soup)
        return words <= (REFUSAL_MAX_CHARS if code or titled else PHRASE_MAX_CHARS)
    except Exception as e:  # noqa: BLE001 — a page that cannot be judged is read as a page
        logger.warning(f"refusal check failed: {type(e).__name__}")
        return False


def sign_in(html: str) -> bool:
    """Whether the page is a sign-in page: it has next to no text of its own, and a password box or a heading or a
    sentence that asks the reader to sign in."""
    try:
        soup = _soup(html)
        if _own_words(soup) > PHRASE_MAX_CHARS:
            return False
        if soup.find("input", attrs={"type": re.compile(r"^password$", re.IGNORECASE)}) is not None:
            return True
        return (any(_SIGN_IN_RE.match(h) for h in _headings(soup))
                or bool(_SIGN_IN_PHRASE_RE.search(_squash(soup.get_text(" ")))))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"sign-in check failed: {type(e).__name__}")
        return False


#: A site saying it could not show the page, as one line or heading. Whole notices, never single words: a post may say
#: that something went wrong too, so :func:`nothing_shown` also asks how much else the page says.
_ERROR_NOTICE = (
    r"something went wrong|an error (has )?occurred|there was (a problem|an error)|we.re having (issues|trouble|problems)|"
    r"(this|the) (page|site) (isn.t|is not) working|this site can.t be reached|"
    r"(we )?(could ?n.t|can ?not|can.t|unable to) load|try (reloading|again later)|internal server error|"
    r"service unavailable|javascript is (not available|disabled|required)|(please )?enable javascript|"
    r"algo (ha salido|salió|fue) mal|se ha producido un error|ocurrió un error|algo deu errado|ocorreu um erro|"
    r"une erreur (est survenue|s.est produite)|(ein|es ist ein) fehler (ist )?aufgetreten|etwas ist schiefgelaufen|"
    r"si è verificato un errore|qualcosa è andato storto")
_THING = (r"(page|post|tweet|content|account|profile|video|reel|story|photo|link|article|community|group|item|"
          r"publication|newsletter|user|pin|board|message)")
_GONE_NOTICE = (
    r"(this |the |that )?" + _THING + r" (you.re looking for |you requested |you followed )?"
    r"((is|was|has been) (currently |temporarily |permanently )?(unavailable|deleted|removed|suspended|private|gone)|"
    r"((is|was) (not|no longer)|isn.t|wasn.t) (currently )?(available|visible|found|here)|(doesn.t|does not|no longer) exists?|"
    r"(can ?not|can.t|could ?n.t) be (displayed|found|shown|loaded)|not found|unavailable|may (be broken|have been removed)|"
    r"is from (a suspended account|an account that no longer exists))|"
    r"(we )?(could ?n.t|can ?not|can.t) find (this|that|the|your) " + _THING + r"|you.re unable to view this " + _THING + r"|"
    r"(error )?404(?=\W*$|\W+(error|(page )?not found))|(esta|la) (página|publicación|cuenta) (no (existe|está disponible)|ya no (existe|está disponible))|"
    r"este contenido no está disponible|página no encontrada|(esta|a) página não (existe|está disponível)|"
    r"página não encontrada|(cette )?page (introuvable|n.existe pas)|ce(tte)? (contenu|publication) n.est (pas|plus) disponible|"
    r"(diese )?seite (nicht gefunden|existiert nicht|ist nicht verfügbar)|pagina non (trovata|disponibile)")
_BEFORE_NOTICE = r"^\W*((oops|uh.?oh|sorry|hmm+|whoops|lo sentimos|désolé|leider|ups)\W+)?"
_ERROR_RE = re.compile(_BEFORE_NOTICE + f"({_ERROR_NOTICE})" + r"\b", re.IGNORECASE)
_GONE_RE = re.compile(_BEFORE_NOTICE + f"({_GONE_NOTICE})" + r"\b", re.IGNORECASE)
#: What a site's frame says around any page: never a sign that the page itself was shown.
_FRAME_RE = re.compile(
    r"^\W*((skip to|go to|back to|return to|ir a|volver a) .{0,40}|\d+ notifications?( total)?|keyboard shortcuts|"
    r"close (jump )?menu|loading|cargando|chargement|please wait|retry|try again|reload|refresh|search|home|menu|post|posts|"
    r"conversation|reply|learn more|help( center)?|cookies?|privacy( policy)?|terms( of service)?)\W*$", re.IGNORECASE)
NEARLY_NOTHING_CHARS = 40
#: A page that says this much beside a notice is about something. A notice in its title or heading weighs more.
_NOTICE_LINE_MAX_CHARS = 300


def nothing_shown(title: str, headings, text: str, *, dated: bool = False) -> str | None:
    """``"error"`` when what a browser showed is the site's own error, ``"gone"`` when it is a "not available" notice,
    ``"empty"`` when only the site's frame is there; None for a page to read. ``dated``: the page carries a post's own date,
    so a line saying that something went wrong is somebody's words, or the replies that did not load."""
    lines = [s for s in (_squash(line) for line in (text or "").split("\n")) if s]
    own = [line for line in lines if not _FRAME_RE.match(line)]
    heads = [_squash(h) for h in [re.split(r" [|\u2013\u2014-] ", title or "")[0], *(headings or [])] if h and h.strip()]
    if not dated:
        for name, notice in (("gone", _GONE_RE), ("error", _ERROR_RE)):
            rest = sum(len(line) for line in own if not notice.match(line))
            # A heading is the notice, not a sentence that begins like one ("Something went wrong with the tide tables").
            headed = any((m := notice.match(h)) and len(h) - m.end() <= 12 for h in heads)
            if (headed and rest <= REFUSAL_MAX_CHARS) or (any(map(notice.match, own)) and rest <= _NOTICE_LINE_MAX_CHARS):
                return name
    return "empty" if sum(map(len, own)) < NEARLY_NOTHING_CHARS else None


def _second(html: str) -> str:
    """trafilatura over the page already held. Its own fetcher is never called (a lint in ``test_page_text``)."""
    try:
        from trafilatura import extract

        return (extract(html, output_format="txt", include_comments=False, include_links=False) or "").strip()
    except Exception as e:  # noqa: BLE001 — missing or failing, the page is as empty as it was before
        logger.warning(f"second extractor failed: {type(e).__name__}")
        return ""


#: The publisher's own mark that the words are for people who signed in or paid. Such a page can still carry them
#: unseen in its data, where the second extractor would find them; what the page shows is all that is read.
_MEMBERS_ONLY_RE = re.compile(r"[\"']isAccessibleForFree[\"']\s*:\s*[\"']?false", re.IGNORECASE)


def read(html: str, limit: int) -> str:
    """The page's words, at most ``limit`` characters, or ``""`` when it has none. Slow on a large page (up to about two
    seconds): call it off the event loop."""
    from api.services.link_enrichment import _extract_visible_text

    own = _extract_visible_text(html, limit)
    soup = _soup(html)
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    lead = sum(len(h.get_text(strip=True)) + 1 for h in soup.find_all(["h1", "h2"]))
    node = soup.find("main") or soup.find("article") or soup.body   # the part `_extract_visible_text` takes
    if len(own) >= MIN_WORDS_CHARS and _own_words(node, max(0, limit - lead)) >= MIN_WORDS_CHARS:
        return own
    if _MEMBERS_ONLY_RE.search(html or ""):
        return ""
    found = _second(html)
    if _words_of(found, _soup(html)) < MIN_WORDS_CHARS:
        return ""
    return _squash(found)[:limit].strip()

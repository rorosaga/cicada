"""One page's text from the person's own signed-in browser, for their own agent (G166, `cicada read pages`).

Run by an agent's shell and by nothing else: `api/cli_app.py` is its one caller, and `test_page_taker.py` holds that no
service, route or backend start names this file (the backend never runs a browser). Stdlib only, like every file here.

Three parts, one file:

* :func:`take_page` runs INSIDE ``browser-harness`` (its source is piped in, with the harness's helpers handed over). It
  opens one background tab of its own, waits for the page, scrolls, takes the visible text and closes the tab. It never
  clicks, types, signs in, takes a picture, reads a cookie, changes a header, opens a second page or brings a tab to the
  front. A sign-in, a code, a captcha or a refusal ends it with no text.
* :func:`guard` is the process between the command and the harness, in a session of its own. When the command dies, however
  it dies, the guard stops the harness's script and closes the tab: a killed command leaves nothing open.
* :func:`run` is what the command calls: one page, one answer.

It only ever uses a browser that is ALREADY connected (``BH_REQUIRE_EXISTING_DAEMON``): a new connection makes Chrome ask
the person and brings it to the front, which is theirs to start.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

SETTLE_CAP_S = 12.0
SCROLLS = 8
#: No new scroll after this long on a page: one that never stops changing is taken as it is.
READ_CAP_S = 18.0
MAX_CHARS = 24_000
#: Past this the page is given up: the tab is closed and the page stays in the queue.
PAGE_TIMEOUT_S = 75.0
CLEANUP_TIMEOUT_S = 15.0

#: What the page is, in facts: read before its text is, and again after the scroll (a wall may come up on scrolling).
LOOK_JS = r"""
(() => {
  const all = (s, r) => Array.from((r || document).querySelectorAll(s));
  const seen = e => { const b = e.getBoundingClientRect(), c = getComputedStyle(e);
    return b.width > 2 && b.height > 2 && c.display !== 'none' && c.visibility !== 'hidden' && c.opacity !== '0'; };
  const nav = (performance.getEntriesByType('navigation') || [])[0] || {};
  const text = (document.body ? document.body.innerText : '') || '';
  const box = e => { const b = e.getBoundingClientRect(); return b.width >= 250 && b.height >= 60 && !e.closest('.grecaptcha-badge'); };
  const asks = /\b(sign|log)[ -]?in\b|\bjoin now\b|inicia(r)? sesi[oó]n/i;
  return JSON.stringify({
    url: location.href, status: nav.responseStatus || 0, size: text.trim().length, head: text.trim().slice(0, 1500),
    title: document.title.replace(/^\u{1F434}\S*\s*/u, ''),
    password: all('input[type=password]').some(seen),
    code: all('input[autocomplete="one-time-code"]').some(seen),
    account: all('input[type=email],input[autocomplete~="username"]').some(seen),
    dialog: all('dialog[open],[role=dialog],[aria-modal=true]').some(d => seen(d) && asks.test(d.innerText || '')
      && d.querySelector('input,a[href*="login"],a[href*="signin"],a[href*="signup"]')),
    captcha: all('iframe[src*="recaptcha"],iframe[src*="hcaptcha"],iframe[src*="challenges.cloudflare.com"],.cf-turnstile,' +
      '#challenge-form,#cf-challenge-running').some(e => seen(e) && box(e)),
  });
})()
"""

#: The page's own part: its main element less the menus and side columns inside it. ``more``: a button that asks for a
#: click to show the rest of a text that is not already there (a text only clamped by its style is whole in innerText).
TEXT_JS = r"""
(() => {
  const all = (s, r) => Array.from((r || document).querySelectorAll(s));
  const seen = e => { const b = e.getBoundingClientRect(), c = getComputedStyle(e);
    return b.width > 1 && b.height > 1 && c.display !== 'none' && c.visibility !== 'hidden'; };
  const words = e => (e && e.innerText || '').trim();
  const best = s => all(s).filter(seen).sort((a, b) => words(b).length - words(a).length)[0];
  let part = best('main,[role=main]') || best('article');
  if (!part || (words(part).length < 200 && words(document.body).length > 1000 && !part.querySelector('img'))) part = document.body;
  const SIDE = 'nav,aside,footer,[role=navigation],[role=complementary],[role=contentinfo]' + (part === document.body ? ',header,[role=banner]' : '');
  const side = all(SIDE, part).filter(e => seen(e) && !e.parentElement.closest(SIDE));
  let text = words(part);
  for (const e of side) { const w = words(e); if (w.length > 1 && text.includes(w)) text = text.replace(w, () => ''); }
  if (text.trim().length < 40) text = words(part);
  const label = b => (words(b) || b.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
  const MORE = /^(…|\.\.\.)?\s*((see|show|read|view|load|ver|mostrar|leer|continue)\s*)?(more|m[aá]s|reading|leyendo)(\s*(…|\.\.\.))?$/i;
  const clamped = b => { let up = b; for (let i = 0; i < 4 && up && up !== part; i++) { up = up.parentElement; if (!up) break;
      if ([up, ...all('*', up).slice(0, 60)].some(e => { const c = getComputedStyle(e);
        return e.scrollHeight > e.clientHeight + 4 && /hidden|clip/.test(c.overflowY) && words(e).length > 40; })) return true; }
    return false; };
  const buttons = all('button,[role=button],a[aria-expanded=false]', part).filter(b => seen(b) && !b.closest(SIDE));
  const meta = n => { const m = document.querySelector(`meta[property="${n}"],meta[name="${n}"]`); return m ? (m.content || '').trim() : ''; };
  return JSON.stringify({
    // By the words it shows: X names every post's own menu "More" for screen readers alone.
    text, more: buttons.some(b => MORE.test(words(b).replace(/\s+/g, ' ')) && !b.hasAttribute('aria-haspopup') && !clamped(b)),
    replies: buttons.some(b => /\b(more|m[aá]s)\b.*(repl|comment|respuesta|comentario)/i.test(label(b))),
    headings: all('h1,h2', part).filter(seen).slice(0, 3).map(e => words(e).slice(0, 200)).filter(Boolean),
    description: (meta('og:description') || meta('description')).slice(0, 600),
    author: meta('author').slice(0, 80),
    times: all('time[datetime]', part).slice(0, 3).map(t => t.getAttribute('datetime').slice(0, 40)),
    pictures: all('img[alt]', part).filter(i => !i.closest(SIDE)).map(i => i.alt.trim()).filter(a => a.length > 15).slice(0, 8)
      .map(a => a.slice(0, 300)),
  });
})()
"""

#: How full the page is, for waiting: its own part's length, -1 while the document loads, and whether it says it is busy.
FULL_JS = r"""
(() => { if (document.readyState === 'loading' || !document.body) return '[-1,true]';
  const m = document.querySelector('main,[role=main],article') || document.body;
  const busy = Array.from(m.querySelectorAll('[role=progressbar],[aria-busy=true]')).some(e => e.getBoundingClientRect().height > 2);
  return JSON.stringify([m.innerText.length, busy]); })()
"""

#: One screen further, in the window or in the page's own scrolling part. Answers [moved, height].
SCROLL_JS = r"""
(jump => { const root = document.scrollingElement || document.documentElement;
  let s = root;
  if (root.scrollHeight <= root.clientHeight + 40)
    s = Array.from(document.querySelectorAll('main,[role=main],div,section')).filter(e => e.scrollHeight > e.clientHeight + 200
        && e.clientHeight > innerHeight * .5 && e.clientWidth > innerWidth * .4 && /auto|scroll/.test(getComputedStyle(e).overflowY))[0] || root;
  const at = s.scrollTop; s.scrollTop = jump ? s.scrollHeight : at + s.clientHeight * .9;
  return JSON.stringify([Math.round(s.scrollTop - at), s.scrollHeight]); })
"""

_SIGN_IN_SEGMENTS = {"login", "log-in", "signin", "sign-in", "signup", "authwall", "checkpoint", "challenge", "uas", "sso",
                     "oauth", "access"}
_SIGN_IN_WORDS = ("sign in to", "log in to", "sign in or", "log in or", "join linkedin", "please sign in", "please log in",
                  "you must be logged in", "inicia sesión para", "iniciar sesión para")
_CODE_WORDS = ("verification code", "enter the code", "código de verificación", "two-factor", "two-step")
_REFUSED_WORDS = ("access denied", "unusual traffic", "unusual activity", "too many requests", "rate limit exceeded",
                  "temporarily restricted", "you have been blocked", "verify you are human", "are you a robot")
_CHECK_TITLES = ("just a moment", "attention required", "security check", "access denied")
#: A page with less text than this is judged by its words too; a real page may mention signing in.
_SHORT = 1500


def _segments(url: str) -> set[str]:
    try:
        return {s.lower() for s in urlsplit(url or "").path.split("/") if s}
    except ValueError:
        return set()


def wall(look: dict, asked: str) -> tuple[str, str] | None:
    """``(outcome, why)`` when the page is a sign-in, a code, a captcha, a refusal or not there; None for a page to read.
    ``why`` is one of our own words, never the page's."""
    status = int(look.get("status") or 0)
    short = int(look.get("size") or 0) < _SHORT
    words = " ".join(str(look.get("head") or "").lower().split())
    title = str(look.get("title") or "").lower()
    if look.get("captcha") or any(t in title for t in _CHECK_TITLES):
        return "blocked", "it asks for a check that a person is there"
    if look.get("code") or (short and any(w in words for w in _CODE_WORDS)):
        return "needs_login", "it asks for a code"
    if status == 401 or look.get("password") or look.get("dialog") or (short and look.get("account")) \
            or (_segments(str(look.get("url") or "")) - _segments(asked)) & _SIGN_IN_SEGMENTS \
            or (short and any(w in words for w in _SIGN_IN_WORDS)):
        return "needs_login", "it asks to sign in"
    if status in (403, 429, 451, 999) or (short and any(w in words for w in _REFUSED_WORDS)):
        return "blocked", "it refused the visit"
    if status in (404, 410):
        return "not_found", "the page is not there"
    if status >= 500:
        return "failed", "the site had an error"
    return None


def merged(kept: str, now: str) -> str:
    """The text so far with what this scroll shows. A page that only grew is taken as it is now, in its own order; one
    that drops what scrolled away (X does) keeps the lines it had, and the new ones follow."""
    old = [line for line in (s.rstrip() for s in kept.split("\n")) if line]
    new = [line for line in (s.rstrip() for s in now.split("\n")) if line]
    held = Counter(old)
    if not held - Counter(new):
        return "\n".join(new)
    met: Counter = Counter()
    for line in new:
        met[line] += 1
        if met[line] > held[line]:
            old.append(line)
    return "\n".join(old)


def take_page(h: dict, url: str, word: str = "") -> dict:
    """Open ``url`` in a background tab of our own, take its text, close the tab. ``h``: the harness's helpers. The tab's
    id is said at once (after ``word``), so the guard can close that very tab if this script is stopped."""
    cdp, js = h["cdp"], h["js"]
    started, tab = time.monotonic(), None
    # ``browser``: this failure is the browser's, not the page's, so the page may be tried another time.
    out: dict = {"outcome": "failed", "why": "the browser could not open it", "browser": True}

    def look() -> dict:
        return json.loads(js(LOOK_JS))

    def settle(cap: float, quiet: float, least: float, first: bool = False) -> None:
        begun = same = time.monotonic()
        last = None
        while (now := time.monotonic()) - begun < cap:
            size, busy = json.loads(js(FULL_JS) or "[-1,true]")
            if size != last:
                last, same = size, now
            elif size >= 0 and now - same > quiet and now - begun > least and (
                    not first or now - begun > 5 or (size >= 40 and not busy) or wall(look(), url)):
                return   # a page still nearly empty gets longer, unless what it shows is a sign-in or a refusal
            time.sleep(0.1)

    try:
        tab = h["new_tab"]()
        print(f"{word} tab {tab}", flush=True)
        for method, params in (("Emulation.setFocusEmulationEnabled", {"enabled": True}),
                               ("Emulation.setDeviceMetricsOverride",
                                {"width": 1280, "height": 1000, "deviceScaleFactor": 1, "mobile": False})):
            try:   # a background tab draws and loads as if it were looked at; without it, a page may load less
                cdp(method, **params)
            except Exception:  # noqa: BLE001
                pass
        if cdp("Page.navigate", url=url).get("errorText"):
            return out
        out.pop("browser")
        settle(SETTLE_CAP_S, 0.8, 1.6, first=True)
        seen = look()
        out.update(final_url=seen["url"], title=seen["title"][:300])
        if found := wall(seen, url):
            out.update(outcome=found[0], why=found[1])
            return out
        page = json.loads(js(TEXT_JS))
        text, height, grew = page["text"], None, 0
        for step in range(SCROLLS + 1):
            moved, tall = json.loads(js(f"({SCROLL_JS})({'true' if step == SCROLLS else 'false'})"))
            grew += height is not None and tall > height
            height = tall
            settle(1.5, 0.3, 0.3)
            now = json.loads(js(TEXT_JS))
            text, before = merged(text, now["text"]), text
            page["more"] |= now["more"]
            page["replies"] |= now["replies"]
            page["pictures"] = list(dict.fromkeys(page["pictures"] + now["pictures"]))[:8]
            page["times"] = page["times"] or now["times"]
            if (not moved and text == before) or time.monotonic() - started > READ_CAP_S:
                break
        else:
            page["endless"] = grew > 1
        if found := wall(look(), url):   # a wall that came up while scrolling: what was behind it is not kept
            out.update(outcome=found[0], why=found[1])
            return out
        cut = []
        if page.pop("more"):
            cut.append("the page asks for a click to show the rest")
        if len(text) > MAX_CHARS:
            cut.append(f"the text is longer than {MAX_CHARS:,} characters")
        text = text[:MAX_CHARS]
        page["more_below"] = bool(page.pop("replies") or page.pop("endless", False))
        out.update({k: v for k, v in page.items() if v}, text=text, cut_off=cut)
        if len(text.strip()) < 40 and not page["pictures"]:
            out.update(outcome="failed", why="it showed almost no text")
            out.pop("text")
        else:
            out.update(outcome="cut_off" if cut else "read")
            out.pop("why")
        return out
    except Exception as exc:  # noqa: BLE001 - one page that failed is an answer, never a second try
        out.update(outcome="failed", why=f"the browser stopped answering ({type(exc).__name__})", browser=True)
        out.pop("text", None)
        return out
    finally:
        out["seconds"] = round(time.monotonic() - started, 1)
        close_own(h, tab)


def close_own(h: dict, tab: str | None) -> None:
    """Close the one tab this run opened, by its id. ``release_tabs`` then covers a run stopped before it could say the id:
    the harness closes the tabs it opened under this run's own name, by the ids it kept, and touches no other tab."""
    for step in (lambda: h["close_tab"](tab) if tab else None, lambda: h["release_tabs"]()):
        try:
            step()
        except Exception:  # noqa: BLE001 - already closed, or the browser is gone
            pass


# --- the process between the command and the harness ------------------------------------------------------------------

def _source() -> str:
    """This file up to here, as the harness runs it."""
    text = Path(__file__).read_text(encoding="utf-8")
    return text[:text.index("# --- the process between")].replace("from __future__ import annotations\n", "")


def guard(harness: str) -> int:
    """Read ``{code, cleanup, word, timeout}`` as one line, run the code in the harness, and stay until it ends or the
    command that asked is gone (its end of our stdin closes). Unless the harness ended by itself and well, close its tab."""
    order = json.loads(sys.stdin.readline())
    child = subprocess.Popen([harness], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    tab: list[str] = []

    def asker_gone() -> None:
        sys.stdin.read()
        child.kill()

    def pass_on() -> None:
        for line in child.stdout:
            if line.startswith(order["word"] + " tab "):
                tab.append(line.split()[-1])
                continue
            try:
                print(line, end="", flush=True)
            except OSError:   # nobody is reading any more; the tab's id still matters
                pass

    threading.Thread(target=asker_gone, daemon=True).start()
    reader = threading.Thread(target=pass_on, daemon=True)
    reader.start()
    try:
        child.stdin.write(order["code"])
        child.stdin.close()
        code = child.wait(timeout=order["timeout"])
    except (OSError, subprocess.TimeoutExpired):
        child.kill()
        code = child.wait() or 1
    reader.join(timeout=5)
    if code:
        try:
            subprocess.run([harness], input=order["cleanup"] + f"\nclose_own(globals(), {tab[0] if tab else None!r})\n", text=True, encoding="utf-8", timeout=CLEANUP_TIMEOUT_S,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            pass
    os._exit(1 if code else 0)   # the waiting thread holds stdin: never join it


def run(harness: str, url: str, *, environ=None, timeout: float = PAGE_TIMEOUT_S) -> dict:
    """One page through the guard. Answers what :func:`take_page` did, or ``{outcome: "no_browser", why}`` when the harness
    never reached a browser (``why`` is the harness's own last line)."""
    word = "page-" + os.urandom(8).hex()
    env = {k: v for k, v in (os.environ if environ is None else environ).items() if k != "BH_DOMAIN_SKILLS"}
    # Its own name in the harness: tabs of its own, apart from the asking agent's. No recording and no usage report.
    env.update(BH_OWNER="cicada-" + word, BH_REQUIRE_EXISTING_DAEMON="1", BH_RECORD="0", BH_TELEMETRY="0")
    source = _source()
    order = {"code": f"{source}\nprint({word!r} + ' page ' + json.dumps(take_page(globals(), {url!r}, {word!r})))\n",
             "cleanup": source, "word": word, "timeout": timeout}
    from api.services import osproc   # only the command comes here; the guard below runs without the package

    proc = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), harness], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env,
                            **osproc.group())
    said: list[str] = []
    errors = threading.Thread(target=lambda: said.extend(proc.stderr), daemon=True)
    errors.start()
    try:
        proc.stdin.write(json.dumps(order) + "\n")
        proc.stdin.flush()               # and left open: closing it is how the guard learns we are gone
        answer = next((line for line in proc.stdout if line.startswith(word + " page ")), None)
        proc.wait(timeout=timeout + CLEANUP_TIMEOUT_S + 5)
        errors.join(timeout=2)
    except (BrokenPipeError, subprocess.TimeoutExpired):
        answer = None
    finally:
        proc.stdin.close()
        proc.stdout.close()
    if answer is not None:
        return json.loads(answer[len(word) + 6:])
    line = next((s.strip() for s in reversed(said) if s.strip()), "")
    if not line:
        return {"outcome": "failed", "why": "the browser took too long", "browser": True}
    return {"outcome": "no_browser", "why": line[:300]}


if __name__ == "__main__":
    guard(sys.argv[1])

"""The browser page a connecting app opens (ruling 32): the code to type into Cicada, the bookworm and the app it is
connecting, and, once the person approves in the app, a green check and the way back.

No page here approves anything: the code is only shown, never sent. The script (one nonce per response) copies the
code and asks ``/authorize/status`` whether the person has answered yet; with scripts off the ``<noscript>`` refresh
does the same through ``/authorize/wait``. The main button copies the code and opens Cicada at the box it goes in
(``OPEN_URL``): the link is the same for everyone and carries nothing, so a link somebody else sends opens an empty box. The app's mark is chosen only from what the server verified about the client
(``oauth.guess_app``: a metadata document fetched from that host), never from the return address, which any
registered client may claim.
"""
from __future__ import annotations

import base64
import html
import secrets
import struct
import zlib
from functools import lru_cache
from pathlib import Path

from starlette.responses import HTMLResponse

#: Seconds between status asks from the page's script, and the no-script refresh.
POLL_MS = 1500
WAIT_REFRESH_S = 3
#: How long the green check shows before the page leaves for the app.
DONE_HOLD_MS = 1400

#: Opens Cicada, on a Mac or a phone, at the box for a code. A constant: no code, no request, no app rides in it, and
#: Cicada ignores anything added to it.
OPEN_URL = "cicada://sign-in"

_MARKS = Path(__file__).with_name("marks")
#: Verified app → its mark (``oauth.guess_app``'s names). Anything else draws the neutral glyph.
_APP_MARKS = {"claude": "claude.svg", "claude-code": "claude.svg", "chatgpt": "openai.svg"}
_APP_NAMES = {"claude": "Claude", "claude-code": "Claude Code", "chatgpt": "ChatGPT"}

#: The menu bar's bookworm (``bookworm-small`` sheet, the ``awake`` clip, 18 × 18): eyes open, and the blink frame.
#: ``A`` is the outline, ``B`` the body. Copied from the app's sprite so the page carries no image file.
_WORM_OPEN = (
    "........AAAAAA....",
    ".......ABBBBBBA...",
    "......ABBBBBBBBA..",
    "..AAAABBBBAAAAAA..",
    ".ABBBBABBABBBBBA..",
    "ABBBBBBAABBBBBBBA.",
    "ABBBABBAABBBABBBA.",
    "ABBAAABAABBAAABBAA",
    "ABBBABBAABBBABBBAA",
    ".ABBBBABBABBBBBA..",
    "..AAAA.ABBAAAAA...",
    "........ABBBBA....",
    ".........ABBBA....",
    ".........ABBBBA...",
    "..........ABBBBA..",
    "...........AAAA...",
)
_WORM_BLINK = _WORM_OPEN[:6] + (
    "ABBBBBBAABBBBBBBA.",
    "ABAAAABAABAAAAABAA",
    "ABBBBBBAABBBBBBBAA",
) + _WORM_OPEN[9:]
_INK = {"A": "#090707", "B": "#acec62"}


def _rects(grid: tuple[str, ...], rows: range) -> str:
    out = []
    for y in rows:
        line, x = grid[y], 0
        while x < len(line):
            ch = line[x]
            if ch == ".":
                x += 1
                continue
            end = x
            while end < len(line) and line[end] == ch:
                end += 1
            out.append(f'<rect x="{x}" y="{y}" width="{end - x}" height="1" fill="{_INK[ch]}"/>')
            x = end
    return "".join(out)


@lru_cache(maxsize=1)
def worm_svg() -> str:
    """The bookworm as crisp pixels: the rows the blink never changes once, the eye rows twice (open, shut)."""
    eyes = range(6, 9)
    still = [y for y in range(len(_WORM_OPEN)) if y not in eyes]
    body = "".join(_rects(_WORM_OPEN, range(y, y + 1)) for y in still)
    return ('<svg class="worm" viewBox="0 0 18 16" aria-hidden="true" shape-rendering="crispEdges">'
            f'<g class="hop">{body}<g class="eyes-open">{_rects(_WORM_OPEN, eyes)}</g>'
            f'<g class="eyes-shut">{_rects(_WORM_BLINK, eyes)}</g></g></svg>')


def _png(scale: int, margin: int = 0, ground: str | None = None) -> bytes:
    """The bookworm as a square PNG of ``18 * scale + 2 * margin`` pixels, on nothing or on ``ground``."""
    side = 18 * scale + 2 * margin
    clear = bytes.fromhex(ground[1:]) + b"\xff" if ground else b"\0\0\0\0"
    ink = {k: bytes.fromhex(v[1:]) + b"\xff" for k, v in _INK.items()} | {".": clear}
    blank = clear * side
    # The sprite is 18 wide and 16 high: one empty row above and one below centre it.
    grid = ("." * 18, *_WORM_OPEN, "." * 18)
    rows = [blank] * margin
    for line in grid:
        rows += [clear * margin + b"".join(ink[ch] * scale for ch in line) + clear * margin] * scale
    rows += [blank] * margin
    chunk = lambda kind, data: (struct.pack(">I", len(data)) + kind + data  # noqa: E731
                                + struct.pack(">I", zlib.crc32(kind + data)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows), 9)) + chunk(b"IEND", b""))


@lru_cache(maxsize=1)
def icon_links() -> str:
    """The tab's icon and a phone's home-screen icon, both inside the page: no request leaves for them."""
    tab = base64.b64encode(_png(4)).decode()
    home = base64.b64encode(_png(8, margin=18, ground="#1c1c1e")).decode()  # a phone draws a clear ground black
    return (f'<link rel="icon" type="image/png" sizes="72x72" href="data:image/png;base64,{tab}">'
            f'<link rel="apple-touch-icon" sizes="180x180" href="data:image/png;base64,{home}">'
            '<meta name="apple-mobile-web-app-title" content="Cicada">')


@lru_cache(maxsize=8)
def _mark_uri(file: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode((_MARKS / file).read_bytes()).decode()


_GENERIC = ('<svg class="glyph" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" '
            'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="4.5" width="17" '
            'height="15" rx="3.5"/><path d="M3.5 9h17"/><circle cx="6.6" cy="6.8" r=".5" fill="currentColor"/>'
            '<circle cx="8.6" cy="6.8" r=".5" fill="currentColor"/></svg>')


def app_tile(app: str | None) -> str:
    file = _APP_MARKS.get(app or "")
    name = _APP_NAMES.get(app or "")
    if file is None:
        return f'<div class="tile">{_GENERIC}</div>'
    return f'<div class="tile"><img src="{_mark_uri(file)}" alt="{html.escape(name or "")}"></div>'


_CHECK = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 12.5l3.6 3.6 7.4-8" fill="none" stroke="#fff" '
          'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>')
_COPY = ('<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" '
         'stroke-linejoin="round"><rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 5.5v-.5a2 2 0 '
         '0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h.5"/></svg>')


def _bridge(app: str | None) -> str:
    """Bookworm · flowing link · the app, and the check that lands on the link."""
    return ('<div class="bridge" aria-hidden="true">'
            f'<div class="tile worm-tile">{worm_svg()}</div>'
            '<div class="link"><svg viewBox="0 0 120 12" preserveAspectRatio="none"><line class="flow" x1="2" y1="6" '
            'x2="118" y2="6"/></svg><span class="arrows"><i></i><i></i><i></i></span>'
            f'<span class="check">{_CHECK}</span></div>'
            f'{app_tile(app)}</div>')


_STYLE = """
:root{color-scheme:light dark;--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--soft:#6e6e73;--ring:rgba(0,0,0,.08);
--tile:#fff;--field:#f2f2f4;--btn:#e8e8ed;--btn-hover:#dcdce1;--green:#30d158;--line:#c7c7cc}
@media (prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--ink:#f5f5f7;--soft:#98989d;
--ring:rgba(255,255,255,.10);--tile:#2c2c2e;--field:#2c2c2e;--btn:#3a3a3c;--btn-hover:#48484a;--line:#48484a}}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Text",
system-ui,sans-serif;-webkit-font-smoothing:antialiased;display:flex;align-items:center;justify-content:center;padding:24px}
main{width:100%;max-width:420px;background:var(--card);border-radius:22px;box-shadow:0 0 0 1px var(--ring);
padding:36px 32px 30px;text-align:center}
h1{font-size:21px;font-weight:600;letter-spacing:-.01em;margin:22px 0 6px}
p{margin:0;color:var(--soft)}
.bridge{display:flex;align-items:center;justify-content:center;gap:10px}
.tile{width:72px;height:72px;border-radius:18px;background:var(--tile);box-shadow:0 0 0 1px var(--ring);display:flex;
align-items:center;justify-content:center;flex:none;color:var(--soft)}
.tile img{width:40px;height:40px}
.tile .glyph{width:30px;height:30px}
.worm{width:54px;height:48px;overflow:visible}
.eyes-shut{opacity:0}
.link{position:relative;width:96px;height:28px;display:flex;align-items:center;color:var(--line)}
.link>svg{position:absolute;inset:8px 0;width:100%;height:12px}
.flow{stroke:var(--line);stroke-width:2;stroke-linecap:round;stroke-dasharray:1 7;transition:stroke .3s}
.arrows{position:absolute;inset:0}
.arrows i{position:absolute;top:9px;left:14px;width:10px;height:10px;border-top:2px solid var(--soft);
border-right:2px solid var(--soft);transform:rotate(45deg)}
.arrows i:nth-child(2){left:40px}.arrows i:nth-child(3){left:66px}
.check{position:absolute;left:50%;top:50%;width:30px;height:30px;margin:-15px 0 0 -15px;border-radius:50%;
background:var(--green);display:flex;align-items:center;justify-content:center;transform:scale(0);opacity:0}
.check svg{width:20px;height:20px}
.code-row{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:10px;margin:22px 0 18px}
.code{font:600 30px/1 ui-monospace,"SF Mono",Menlo,monospace;letter-spacing:.12em;background:var(--field);
border-radius:12px;padding:14px 10px 14px 18px;user-select:all;-webkit-user-select:all}
.copy{font:inherit;font-weight:500;color:var(--ink);background:var(--btn);border:0;border-radius:10px;height:44px;
padding:0 14px;display:none;align-items:center;gap:6px;cursor:pointer}
.js .copy{display:inline-flex}
.copy:hover{background:var(--btn-hover)}
.copy:focus-visible{outline:2px solid AccentColor;outline-offset:2px}
.copy svg{width:17px;height:17px}
.open{display:flex;align-items:center;justify-content:center;height:46px;border-radius:12px;background:var(--ink);
color:var(--card);font-weight:600;text-decoration:none}
.open:hover{opacity:.88}
.open:focus-visible{outline:2px solid AccentColor;outline-offset:2px}
.js .plain{display:none}.scripted{display:none}.js .scripted{display:inline}
.where{margin-top:12px;font-size:13px}
.where b{color:var(--ink);font-weight:500}
.small{font-size:13px;margin-top:18px;padding-top:14px;border-top:1px solid var(--ring)}
.after{display:none}
.done .before{display:none}.done .after{display:block}
.done .code-row{opacity:.35}.done .small{visibility:hidden}
.done .flow{stroke:var(--green);stroke-dasharray:none}
.done .arrows{display:none}
.done .check{transform:scale(1);opacity:1}
@media (max-width:440px){body{padding:12px}main{padding:28px 18px 24px}.code{font-size:26px}}
@media (prefers-reduced-motion:no-preference){
.hop{animation:hop 4.2s steps(1) infinite}
.eyes-open{animation:open 4.2s steps(1) infinite}.eyes-shut{animation:shut 4.2s steps(1) infinite}
.flow{animation:flow 1.1s linear infinite}
.arrows i{opacity:0;animation:slide 2.1s cubic-bezier(.4,0,.6,1) infinite}
.arrows i:nth-child(2){animation-delay:.7s}.arrows i:nth-child(3){animation-delay:1.4s}
.check{transition:transform .38s cubic-bezier(.34,1.56,.64,1),opacity .2s}
.done .hop{animation:cheer .5s steps(1) 2}
.code-row{transition:opacity .3s}}
@keyframes hop{0%,78.5%{transform:none}78.6%,85.6%{transform:translateY(1px)}85.7%{transform:none}}
@keyframes open{0%,42.8%{opacity:1}42.9%,45.1%{opacity:0}45.2%{opacity:1}}
@keyframes shut{0%,42.8%{opacity:0}42.9%,45.1%{opacity:1}45.2%{opacity:0}}
@keyframes flow{to{stroke-dashoffset:-8}}
@keyframes slide{0%{left:2px;opacity:0}20%{opacity:1}75%{opacity:1}100%{left:80px;opacity:0}}
@keyframes cheer{0%{transform:translateY(-2px)}50%{transform:none}}
"""

_SCRIPT = """
(function(){
var b=document.body,r=b.getAttribute('data-r'),code=b.getAttribute('data-code');
b.classList.add('js');
var btn=document.getElementById('copy'),label=document.getElementById('copy-label'),open=document.getElementById('open');
function copy(then){
 function shown(){label.textContent='Copied';setTimeout(function(){label.textContent='Copy'},1600);then()}
 function fallback(){var s=window.getSelection(),g=document.createRange();g.selectNodeContents(document.querySelector('.code'));
  s.removeAllRanges();s.addRange(g);try{if(document.execCommand('copy')){shown();return}}catch(e){}then()}
 if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(code).then(shown,fallback)}else{fallback()}
}
if(btn)btn.addEventListener('click',function(){copy(function(){})});
if(open)open.addEventListener('click',function(e){e.preventDefault();copy(function(){location.href=open.href})});
if(!r)return;
var wait='/authorize/wait?r='+encodeURIComponent(r),delay=%(poll)d,left=false;
function go(){if(!left){left=true;location.replace(wait)}}
function ask(){
 fetch('/authorize/status?r='+encodeURIComponent(r),{cache:'no-store',credentials:'same-origin'})
 .then(function(x){return x.json()}).then(function(s){
  if(s.state==='pending'){delay=%(poll)d;setTimeout(ask,delay);return}
  if(s.state==='approved'){b.classList.add('done');
   var still=window.matchMedia('(prefers-reduced-motion: reduce)').matches;setTimeout(go,still?500:%(hold)d);return}
  go()})
 .catch(function(){delay=Math.min(delay*2,15000);setTimeout(ask,delay)})}
setTimeout(ask,delay);
})();
"""


def _headers(nonce: str | None) -> dict:
    script = f"'nonce-{nonce}'" if nonce else "'none'"
    return {"Cache-Control": "no-store", "Pragma": "no-cache",
            "Content-Security-Policy": ("default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                                        f"script-src {script}; connect-src 'self'; frame-ancestors 'none'; "
                                        "base-uri 'none'; form-action 'none'"),
            "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


def _doc(title: str, body: str, *, head: str = "", body_attrs: str = "", script: str = "", nonce: str | None = None
         ) -> str:
    tail = f'<script nonce="{nonce}">{script}</script>' if script and nonce else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{html.escape(title)} · Cicada</title>{icon_links()}{head}'
            f'<style>{_STYLE}</style></head><body{body_attrs}><main>{body}</main>{tail}</body></html>')


def message_page(title: str, text: str, *, status: int = 200) -> HTMLResponse:
    """Every page that is not the wait: the bookworm alone, a title and one line."""
    body = (f'<div class="bridge" aria-hidden="true"><div class="tile worm-tile">{worm_svg()}</div></div>'
            f'<h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>')
    return HTMLResponse(_doc(title, body), status_code=status, headers=_headers(None))


def wait_page(handle: str, user_code: str, *, app: str | None, return_host: str) -> HTMLResponse:
    """The code, a Copy button, and the wait for the person's yes in Cicada. Names the app only by its verified mark;
    the words say where the page returns, the one thing the person can check in the address bar afterwards."""
    nonce = secrets.token_urlsafe(18)
    h, code, host = html.escape(handle), html.escape(user_code), html.escape(return_host)
    refresh = f'<noscript><meta http-equiv="refresh" content="{WAIT_REFRESH_S};url=/authorize/wait?r={h}"></noscript>'
    body = (
        f"{_bridge(app)}"
        '<div class="before"><h1>Paste this code in Cicada</h1>'
        "<p>Press Approve there and this page finishes.</p></div>"
        f'<div class="after" role="status"><h1>Connected</h1><p>Taking you back to {host}.</p></div>'
        f'<div class="code-row"><div class="code">{code}</div>'
        f'<button class="copy before" id="copy" type="button">{_COPY}<span id="copy-label">Copy</span></button></div>'
        f'<div class="before"><a class="open" id="open" href="{OPEN_URL}"><span class="plain">Open Cicada</span>'
        '<span class="scripted">Copy code and open Cicada</span></a>'
        "<p class=\"where\">Nothing opened? In Cicada on your Mac: <b>Agents</b>, <b>Enter a code</b>. "
        "On your phone: <b>Settings</b>, <b>Devices</b>, <b>Connected apps</b>.</p></div>"
        f'<p class="small">Returns to {host}. Didn\'t start this? Close the page: nothing connects without the '
        "code.</p>")
    script = _SCRIPT % {"poll": POLL_MS, "hold": DONE_HOLD_MS}
    return HTMLResponse(_doc("Paste this code in Cicada", body, head=refresh,
                             body_attrs=f' data-r="{h}" data-code="{code}"', script=script, nonce=nonce),
                        headers=_headers(nonce))

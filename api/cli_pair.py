"""What a person reads when they pair a device in a terminal (`cicada device pair`, `cicada setup`, `cicada ui`).

The owner, 2026-12-11: a QR to scan, the address and the code each alone on a line to copy, a local time, and nothing a
person cannot use (no JSON, no route to post to). It fits a phone's terminal, about 50 columns. `--json` is the
machine's answer and is not made here.
"""
from __future__ import annotations

import os
import shutil
import sys
import textwrap
from datetime import datetime

WIDTH = 50
_DARK_ON_LIGHT, _RESET = "\x1b[38;5;16;48;5;231m", "\x1b[0m"


def until(pairing: dict) -> str:
    """"good for 10 minutes, until 02:19": this computer's own clock and timezone."""
    try:
        end = datetime.fromisoformat(str(pairing.get("expiresAt")).replace("Z", "+00:00"))
    except ValueError:
        return "works once"
    start = pairing.get("createdAt")
    try:
        made = datetime.fromisoformat(str(start).replace("Z", "+00:00")) if start else datetime.now(end.tzinfo)
        minutes = round((end - made).total_seconds() / 60)
    except (ValueError, TypeError):
        minutes = 0
    span = f"good for {minutes} minute{'' if minutes == 1 else 's'}, " if minutes > 0 else ""
    return f"{span}until {end.astimezone().strftime('%H:%M')}"


def qr(payload: dict, columns: int) -> str | None:
    """The payload as a QR of half blocks, always dark on light (a dark terminal would invert it). None when it cannot
    be drawn: too narrow a terminal, or an install from before the encoder."""
    import json

    try:
        import segno
    except ImportError:
        return None
    made = segno.make(json.dumps(payload, separators=(",", ":")), error="l", micro=False, boost_error=False)
    border = next((b for b in (4, 2) if made.symbol_size(border=b)[0] <= columns), None)
    if border is None:
        return None
    rows = [list(row) for row in made.matrix_iter(border=border)]
    if len(rows) % 2:
        rows.append([0] * len(rows[0]))
    blocks = {(0, 0): " ", (1, 0): "▀", (0, 1): "▄", (1, 1): "█"}
    return "\n".join(
        _DARK_ON_LIGHT + "".join(blocks[(int(bool(a)), int(bool(b)))] for a, b in zip(rows[i], rows[i + 1])) + _RESET
        for i in range(0, len(rows), 2))


def when(stamp, now: datetime | None = None) -> str:
    """A stored time as a person says it, on this computer's clock: "today 02:19", "yesterday 21:40", "Dec 4th 18:05",
    "Dec 4th, 2025". What is not a time comes back as it was."""
    try:
        at = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return str(stamp)
    now = (now or datetime.now()).astimezone()
    days = (now.date() - at.date()).days
    if days in (0, 1, -1):
        return f"{ {0: 'today', 1: 'yesterday', -1: 'tomorrow'}[days]} {at:%H:%M}"
    from api.services import day_words

    said = day_words.say(at.date(), today=now.date(), short=True)
    return f"{said} {at:%H:%M}" if at.year == now.year else said


def wrap(text: str, columns: int, indent: str = "", first: str | None = None, limit: int = WIDTH) -> str:
    return textwrap.fill(text, width=max(24, min(limit, columns)), initial_indent=indent if first is None else first,
                         subsequent_indent=indent, break_long_words=False, break_on_hyphens=False)


def card(answer: dict, *, stream=None, columns: int | None = None) -> str:
    """The whole answer of `POST /devices/pairing`, for a person. The QR is drawn only on a terminal."""
    from api.services.device_tokens import PHONE_CAN

    stream = stream or sys.stdout
    terminal = bool(getattr(stream, "isatty", lambda: False)())
    columns = columns or shutil.get_terminal_size((WIDTH, 24)).columns
    plain = not terminal or "NO_COLOR" in os.environ

    def bold(text: str) -> str:
        return text if plain else f"\x1b[1m{text}{_RESET}"

    phone = (answer.get("kind") or "capture") == "capture"
    payload, reach = answer.get("qr") or {}, answer.get("reach") or {}
    url, code = payload.get("url"), answer.get("code") or ""
    out: list[str] = [""]
    drawn = qr(payload, columns) if url and terminal else None
    if drawn:
        out += [drawn, ""]
    if url:
        out += ["Address", bold(str(url)), ""]
    out += ["Code", bold(code), "",
            wrap(f"Works once, {until(answer.get('pairing') or {})}.", columns)]
    if url:
        device = "phone" if phone else "new device"
        how = "scan the QR, or type the address and the code" if drawn else "type the address and the code"
        out.append(wrap(f"In the Cicada app on the {device}, {how}.", columns))
    left_out = [s for s in reach.get("skipped") or [] if isinstance(s, dict) and s.get("why")]
    for s in left_out:
        out += ["", "Not used:" if s.get("url") else wrap("Not used: Cicada's own Tailscale address.", columns)]
        out += [str(s["url"])] if s.get("url") else []
        out.append(wrap(str(s["why"]), columns))
    if not url:
        command = reach.get("serveCommand")
        if command:
            out += ["", wrap("There is no address for the device to reach yet. To give this computer one on your "
                             "Tailscale network only, run this yourself, then pair again:", columns), str(command)]
        else:
            out += ["", wrap("There is no address for the device to reach yet. Pass one with --url, or connect "
                             "Tailscale in the Cicada app under Settings, Devices.", columns)]
    out += ["", wrap("The phone can:" if phone else "The computer can read and change this memory.", columns)]
    if phone:
        out += [wrap(words, columns, indent="    ", first="  • ") for words, _ in PHONE_CAN]
    out += ["", wrap("To end its access:", columns), "cicada device list", "cicada device revoke <id>", ""]
    return "\n".join(out)

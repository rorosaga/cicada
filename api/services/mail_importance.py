"""Which mail is worth remembering: one rule for every mailbox reader (Gmail, Apple Mail), decided with no model.

The owner, 2026-12-01: read the mail he sent and the threads he replied to; read received mail too, but only what an
importance filter keeps, and drop newsletters and notifications. Other people's words stay theirs (the readers mark
each message's turn by its sender; this module only decides *whether* a message is read at all).

**The rule** (:func:`decide`), in order:

1. **His own.** A message he sent (``sent``: Gmail's ``SENT`` label, a Sent mailbox) from one of his addresses is kept.
   A ``From:`` of his own address alone proves nothing: mail "from yourself" is a common forgery, so an Inbox message
   claiming his address is judged as received mail (2026-12-01).
2. **A thread he answered.** Any message in a thread where he wrote is kept (``replied-thread``): the conversation he
   took part in, both sides.
3. **Received mail** must pass every gate:
   - not a bulk category: Gmail's ``CATEGORY_PROMOTIONS``, ``CATEGORY_SOCIAL``, ``CATEGORY_FORUMS``,
     ``CATEGORY_UPDATES``, or ``SPAM`` / ``TRASH`` (Apple Mail's junk is passed as ``SPAM``);
   - no list or robot header: ``List-Id``, ``List-Unsubscribe``, ``Precedence: bulk|list|junk``, an
     ``Auto-Submitted`` other than ``no``;
   - not from a robot address (``noreply``, ``no-reply``, ``notifications``, ``mailer-daemon``, …), unless he has
     written to it or Cicada knows it;
   - addressed to him directly, in ``To`` or ``Cc`` (a Bcc or a list delivery is not);

   and then at least one sign that it matters:
   - Gmail marked it ``IMPORTANT``, or he starred or flagged it (``STARRED``), or Apple Mail's VIP (``VIP``);
   - the sender is someone he has written to;
   - the sender is a person Cicada already knows (an address the caller passes in ``known``).

Everything else is skipped and never stored. Addresses are compared lower-cased and trimmed, nothing else; the reason a
message was kept or skipped is a short word for the reader's counts, never a sender or subject.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from email.utils import getaddresses

BULK_LABELS = frozenset({"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS", "CATEGORY_UPDATES", "SPAM",
                         "TRASH"})
SIGNAL_LABELS = frozenset({"IMPORTANT", "STARRED", "VIP"})
_BULK_PRECEDENCE = frozenset({"bulk", "list", "junk"})
#: The local part of an address no person reads (matched on the part before ``@``, as a whole word).
_ROBOT_LOCAL = re.compile(r"(?i)^(?:no[-_.]?reply|do[-_.]?not[-_.]?reply|donotreply|notifications?|notify|alerts?|"
                          r"mailer[-_.]?daemon|postmaster|bounces?|newsletters?|news|updates|marketing|"
                          r"info|hello|support|billing|receipts?|team)(?:[-_+.].*)?$")

KEEP_SENT, KEEP_THREAD, KEEP_SIGNAL, KEEP_CORRESPONDENT, KEEP_KNOWN = (
    "sent", "replied-thread", "marked", "correspondent", "known-person")
SKIP_BULK, SKIP_LIST, SKIP_ROBOT, SKIP_NOT_TO_HIM, SKIP_NO_SIGNAL = (
    "bulk-category", "list-or-robot-header", "robot-sender", "not-addressed-to-him", "no-sign-it-matters")


@dataclass
class Message:
    """What a reader knows about one message, source-agnostic. ``headers`` keys are lower-case."""

    sender: str = ""
    to: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    labels: frozenset[str] = frozenset()
    headers: dict[str, str] = field(default_factory=dict)
    #: True when another message of the same thread is one he sent.
    thread_has_his_reply: bool = False
    #: True only when the mailbox itself says he sent it (Gmail's SENT label, a Sent mailbox), never from ``From:``.
    sent: bool = False


def address(raw) -> str:
    """The bare address of a header value or a ``Name <a@b>`` string, lower-cased; "" when there is none."""
    pairs = getaddresses([str(raw or "")])
    for _, addr in pairs:
        addr = addr.strip().lower()
        if "@" in addr:
            return addr
    return ""


def addresses(values) -> list[str]:
    """Every bare address in a list of header values (each may hold several)."""
    out: list[str] = []
    for value in values if isinstance(values, (list, tuple)) else [values]:
        for _, addr in getaddresses([str(value or "")]):
            addr = addr.strip().lower()
            if "@" in addr and addr not in out:
                out.append(addr)
    return out


def is_robot(addr: str) -> bool:
    local = addr.split("@", 1)[0] if "@" in addr else addr
    return bool(_ROBOT_LOCAL.match(local))


def _list_or_robot(headers: dict[str, str]) -> bool:
    h = {str(k).lower(): str(v or "").strip() for k, v in (headers or {}).items()}
    if h.get("list-id") or h.get("list-unsubscribe") or h.get("list-post"):
        return True
    if h.get("precedence", "").lower() in _BULK_PRECEDENCE:
        return True
    auto = h.get("auto-submitted", "").lower()
    return bool(auto) and auto != "no"


def decide(msg: Message, *, mine: set[str] | frozenset[str], correspondents: set[str] | frozenset[str] = frozenset(),
           known: set[str] | frozenset[str] = frozenset()) -> tuple[bool, str]:
    """(read it, why) for one message. ``mine`` are his own addresses; ``correspondents`` the addresses he has written
    to; ``known`` the addresses of people Cicada already knows. Every set holds lower-cased bare addresses."""
    sender = address(msg.sender)
    if msg.sent and sender and sender in mine:
        return True, KEEP_SENT
    if msg.thread_has_his_reply:
        return True, KEEP_THREAD
    labels = {str(x).upper() for x in msg.labels}
    if labels & BULK_LABELS:
        return False, SKIP_BULK
    if _list_or_robot(msg.headers):
        return False, SKIP_LIST
    if not sender or (is_robot(sender) and sender not in correspondents and sender not in known):
        return False, SKIP_ROBOT          # a role address he writes to (``team@``, ``hello@``) is a person's
    if not (set(addresses(msg.to)) | set(addresses(msg.cc))) & set(mine):
        return False, SKIP_NOT_TO_HIM
    if labels & SIGNAL_LABELS:
        return True, KEEP_SIGNAL
    if sender in correspondents:
        return True, KEEP_CORRESPONDENT
    if sender in known:
        return True, KEEP_KNOWN
    return False, SKIP_NO_SIGNAL

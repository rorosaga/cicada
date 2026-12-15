"""G148: what `tools/list` costs an agent on every request, whatever it asks.

A client that loads every tool schema pays this each time, so the stdio table's size is held: it was 103,111
characters (58 tools, `len(json.dumps(TOOLS))`) before the descriptions were cut to what changes an agent's choice or
its arguments, and 73,956 after. The bound below is that size plus about 5%. A new tool or a longer description has to
fit in it, or shorten something else; raise it only with a reason in the PR, never by habit.
"""
import json

from _stdio_server import stdio_server

AFTER = 73_956
#: Raised with a reason (2026-11-30): G251's `cicada_follow_chat`, the owner's ask that an agent hearing about a chat can
#: ask to follow it, at its shortest (546 characters). The 5% had been spent by then, and the longest descriptions left
#: belong to areas other sessions own.
FOLLOW_CHAT = 546
#: Raised with a reason (2026-11-30): G252's `cicada_github`, the owner's ask that agents read the repositories, issues
#: and pull requests of the GitHub he connected; one tool for all seven reads rather than seven (800 characters).
GITHUB = 800
#: Raised with a reason (2026-12-04): ruling 98 (D)'s `cicada_forget`, the owner's ask that an agent asked to delete
#: something files it for the person to confirm and that the request itself is never remembered (400 characters).
FORGET = 400
#: Raised with a reason (2026-12-04): G257's `cicada_search_conversations` and `cicada_sources`' turn window, the owner-
#: approved raw-log door (rec #2 of the bitter-lesson analysis): the tool at its shortest (675 characters) and the two
#: window arguments (135).
SEARCH_CONVERSATIONS = 810
#: Raised with a reason (2026-12-05): G260 S3's `cicada_find_saved`, the owner's look-alikes "from every source" on the
#: agents' door as well as the app's card, at its shortest (349 characters). Raised again with S8 (2026-12-05): the
#: same tool also finds saves by words or by a picture (three asks, four arguments more), at its shortest (440).
FIND_SAVED = 440
#: Raised with a reason (2026-12-09): G272's `cicada_remind` and `cicada_reminders` (ruling 108), the owner's ask that a
#: "remind me" said to any assistant is kept and that always-on assistants read today's list, at their shortest (900).
REMINDERS = 900
#: Raised with a reason (2026-12-11): `cicada_capture_turns`' `earlier`, so a chat Cicada joins midway keeps its start.
EARLIER = 150
#: Raised with a reason (2026-12-15): ruling 108's amendment, the owner's ask that a reminder can repeat every few hours
#: until an end, and that a late "done" moves the times after it: `cicada_remind`'s six schedule arguments (300).
SCHEDULES = 300
BOUND = (int(AFTER * 1.05) + FOLLOW_CHAT + GITHUB + FORGET + SEARCH_CONVERSATIONS + FIND_SAVED + REMINDERS + EARLIER
         + SCHEDULES)


def test_the_tool_list_stays_small():
    size = len(json.dumps(stdio_server().TOOLS))
    assert size <= BOUND, (
        f"tools/list is {size:,} characters, over {BOUND:,} (G148). Cut a description to what changes an agent's "
        "choice or arguments (when to use it, a rail, the shape of a non-obvious argument), not the structure.")


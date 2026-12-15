"""G148 on the remote door: what `tools/list` costs claude.ai or ChatGPT on every step of a turn.

The stdio table has been held since G148 (`test_mcp_schema_size.py`); the connector's table never was. Measured
2026-12-02 (mcp_speed): 46,145 characters with every scope (38 tools, `len(json.dumps(...))`), 42,367 on a default
connection (34 tools). Most of it is argument guidance on the write tools, which a client reads to fill them in, so it
was held rather than cut. The bound is that size plus about 5%: a new tool or a longer description fits in it or
shortens something else; raise it only with a reason in the PR.
"""
import json

from api.remote import catalog, tools

AFTER = 46_145
#: G272 (2026-12-09): two new tools, the reminder an assistant records and today's list an always-on assistant reads
#: (about 1,300 characters with their `conversation` argument), after the 5% had already been spent.
G272 = 1_000
#: Ruling 108 amended (2026-12-15): `cicada_remind`'s six schedule arguments, so an always-on assistant can set a course
#: every few hours to an end and log when a dose was really taken (about 300 characters).
SCHEDULES = 300
BOUND = int(AFTER * 1.05) + G272 + SCHEDULES


def test_the_remote_tool_list_stays_small():
    size = len(json.dumps(tools.tool_defs_for(catalog.SCOPES)))
    assert size <= BOUND, (
        f"the remote tools/list is {size:,} characters, over {BOUND:,} (G148). Cut a description to what changes an "
        "agent's choice or arguments, not the structure.")

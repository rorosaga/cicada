"""G274 — the standing rules every agent's session starts with: list, reword, remove (`cicada rules`).

A reword or a removal is the person's own act: the command refuses an agent's shell, the write goes to their block
(``_preferences.md``) inside the bank's write admission, and is committed alone as theirs. The rules themselves are
`api/services/working_rules.py`; no model is called here.
"""
from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from api.config import Settings, get_settings
from api.models.schemas import CamelModel
from api.services import demo_guard, handshake, working_rules, write_admission
from api.services.sleep_refusal import SleepWriting

router = APIRouter()

BUSY = "Sleep is writing memory right now. Try again in a moment."
_write_lock = write_admission.TransactionLock()


@router.get("/memory/rules")
async def list_rules(settings: Settings = Depends(get_settings)):
    """Every rule in the order a session is shown them: its id, words, day, whose note it comes from and which notes,
    whether it is in the person's own words, and whether the note a session starts with has room for it."""
    found = await run_in_threadpool(working_rules.rules, settings.memory_path)
    return {"rules": [{"id": working_rules.rule_id(r), "rule": r["rule"], "day": r["day"], "agent": r.get("agent") or "",
                       "notes": r["from"], "own": bool(r.get("own")), "shown": i < handshake.RULES_SHOWN}
                      for i, r in enumerate(found)]}


class RuleBody(CamelModel):
    rule: str = Field(..., max_length=1000)


async def _run(settings: Settings, fn, *args) -> dict:
    if demo_guard.is_demo(settings.memory_path):
        raise HTTPException(409, demo_guard.REFUSAL)
    async with _write_lock:
        try:
            return await asyncio.to_thread(fn, settings.memory_path, *args, today=date.today().isoformat())
        except working_rules.RuleError as exc:
            raise HTTPException(422, str(exc)) from None


@router.put("/memory/rules/{rule_id}")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def change_rule(rule_id: str, body: RuleBody, settings: Settings = Depends(get_settings)):
    return await _run(settings, working_rules.change, rule_id, body.rule)


@router.delete("/memory/rules/{rule_id}")
@write_admission.route(refuse=lambda: SleepWriting(BUSY))
async def remove_rule(rule_id: str, settings: Settings = Depends(get_settings)):
    return await _run(settings, working_rules.remove, rule_id)

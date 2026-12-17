"""``GET /agents/wiring`` (Track I T3) and ``GET /agents/setup`` (round 4 C5).
Request/response, not sync domains: no ETag, nothing cached. See
``api/services/agent_wiring.py`` for why both only read."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.config import Settings, get_settings
from api.models.schemas import AgentLiveResponse, AgentSetupResponse, AgentWiringResponse
from api.services import agent_browser, agent_harness, agent_live, agent_wiring

router = APIRouter()


@router.get("/agents/wiring", response_model=AgentWiringResponse)
async def wiring(settings: Settings = Depends(get_settings)) -> AgentWiringResponse:
    data = await agent_wiring.probe(home=Path.home(), memory_root=settings.memory_root)
    return AgentWiringResponse(**data)


@router.get("/agents/setup", response_model=AgentSetupResponse)
async def setup(harness: str = Query(..., max_length=40),
                settings: Settings = Depends(get_settings)) -> AgentSetupResponse:
    """Round 4 C5 (G76's in-app half): what to hand an agent so it connects
    itself. Engine-free and static per machine — no probe, no subprocess, no
    harness file read — so no ETag (not a Store domain)."""
    data = agent_wiring.setup(harness, home=Path.home(), memory_root=settings.memory_root)
    if data is None:
        raise HTTPException(404, f"No setup for {harness!r}")
    return AgentSetupResponse(**data)


@router.get("/agents/live", response_model=AgentLiveResponse)
def live() -> AgentLiveResponse:
    """Round 4 C8: the live ✓. Engine-free, subprocess-free, never persisted —
    see api/services/agent_live.py for the three signals and the one rule."""
    return AgentLiveResponse(**agent_live.snapshot(home=Path.home()))


@router.get("/agents/browser")
def browser() -> dict:
    """ROR-162: the browser kept only for agents — is it set up, does its port answer, do agents use it by default,
    the command that starts it and the sites agents read with where to sign in to each. Asks the loopback port and
    nothing else; **never starts it** (the app's click or an agent's shell runs the launcher). Not a Store domain."""
    return agent_browser.status()


class AgentBrowserChange(BaseModel):
    for_agents: bool | None = Field(default=None, alias="forAgents")
    carry_signins: bool | None = Field(default=None, alias="carrySignins")


@router.put("/agents/browser")
def browser_change(change: AgentBrowserChange) -> dict:
    """The person's switch: do agents use the browser kept for them by default (``BU_CDP_URL`` in each new Claude Code
    session, Cicada's own agent's signed-in reads)? On unless turned off. And the person's *Allow* to carry their everyday
    Chrome's sign-ins to the sites agents read over (``carrySignins``; recorded only — the app copies them)."""
    if change.for_agents is not None:
        agent_browser.set_for_agents(change.for_agents)
    if change.carry_signins is not None:
        agent_browser.set_carry_signins(change.carry_signins)
    return agent_browser.status()


@router.get("/agents/harness")
async def harness() -> dict:
    """G92 (owner 2026-12-05): *Let agents use your computer* and *Let agents use your browser*: each choice on or off,
    the browser's profile (``separate`` or ``own``), and each harness's card (its repository, the reviewed tag and
    commit, what is installed). Reads files and asks uv for versions; never a permission (only the app checks those)."""
    return await agent_harness.status()


class AgentHarnessChange(BaseModel):
    computer: bool | None = None
    browser: bool | None = None
    browser_profile: str | None = Field(default=None, alias="browserProfile")


@router.put("/agents/harness")
async def harness_change(change: AgentHarnessChange) -> dict:
    """The person's click on a choice. On puts the harness's skill in every agent (a job when uv installs the harness
    first); off takes it out, set aside. The profile is the agent browser's own switch. Returns the new status and the
    job, if one started."""
    job = None
    try:
        if change.browser_profile is not None:
            agent_harness.set_profile(change.browser_profile)
        for kind in ("computer", "browser"):
            value = getattr(change, kind)
            if value is not None:
                job = agent_harness.set_choice(kind, value)["job"] or job
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from None
    return {**await agent_harness.status(), "job": job}


@router.get("/providers")
def providers() -> dict:
    """G217: the one table of who connects to Cicada — an umbrella per provider with its logo slug, the ways each of
    its products connects (stdio and hooks, the remote connector, the HTTP API, Messages, an export), their setup ids,
    the ``clientInfo`` words that recognise them, and the plans and keys that can run Sleep. Static per release (no
    probe, no file read), so no ETag: the app fetches it once per launch and caches it in memory."""
    from api.services import agent_catalog

    return agent_catalog.snapshot()

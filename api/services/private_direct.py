"""The files that still open a memory's conversations themselves, while they move to ``private_store`` (G281 stage 2,
slice 1). This list only shrinks: a file comes off it in the PR that moves it, and a new file is never added (the lint,
``test_private_store_lint``, refuses both a new direct reader and an entry that no longer needs to be here). Empty, it
goes, and the tripwire raises everywhere."""

STILL_DIRECT = frozenset({
    # main.py
    "api/main.py",
    # routers
    "api/routers/entities.py",
    # scripts
    "api/scripts/history_index_dry_run.py",
    "api/scripts/numbers_rule_dry_run.py",
    "api/scripts/saved_join_backfill.py",
    "api/scripts/saves_night_report.py",
    # services
    "api/services/agent_memory_notes.py",
    "api/services/agentic_write.py",
    "api/services/ask_sources.py",
    "api/services/awake_read.py",
    "api/services/continuity.py",
    "api/services/decisions.py",
    "api/services/explore_plan.py",
    "api/services/git_service.py",
    "api/services/history_index.py",
    "api/services/hub_builder.py",
    "api/services/inbox_service.py",
    "api/services/inbox_tend.py",
    "api/services/keep_as_page.py",
    "api/services/mcp_tools.py",
    "api/services/page_blocks.py",
    "api/services/page_citations.py",
    "api/services/page_read.py",
    "api/services/progress.py",
    "api/services/public_handle.py",
    "api/services/search_index.py",
    "api/services/sleep_cycle.py",
    "api/services/sleep_parked.py",
    "api/services/source_refresh.py",
    "api/services/vector_index.py",
    "api/services/web_context.py",
    "api/services/web_lookup.py",
    "api/services/working_rules.py",
    # web
    "api/web/test/smoke.py",
})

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
    "api/services/ask_sources.py",
    "api/services/continuity.py",
    "api/services/git_service.py",
    "api/services/web_context.py",
    "api/services/web_lookup.py",
    # web
    "api/web/test/smoke.py",
})

"""G117 — Task 4's install-gap fix: a byok install that never chose an
engine gets an honest reason, not a diagnosis of a key nobody entered."""
from api.services import engine_select
from api.services.sleep_cycle import _stage1_failure_message


def test_no_engine_chosen_reads_as_a_choice_not_a_diagnosis():
    msg = _stage1_failure_message("litellm", engine_detail="no Sleep engine chosen: using the configured API model")
    assert "no engine chosen" in msg.lower()
    # G139 A3 moved the engine picker to Settings → Intelligence; the message must
    # send people to the page that actually has the control.
    assert "Settings → Intelligence" in msg
    assert "credit" not in msg.lower()


def test_auto_with_no_engine_says_the_owners_words_and_reads_as_a_choice():
    """The copy is the owner's (main, 2026-12-04; ruling 36 D1: no "local rung"), and a cycle carrying it, with the
    notes Auto appends, still reads as nothing chosen."""
    assert engine_select.NO_ENGINE == ("No engine for Sleep yet. Sign in to a plan, or choose a key or a local model "
                                       "in Settings → Intelligence.")
    msg = _stage1_failure_message("litellm", engine_detail=engine_select.NO_ENGINE + " Cursor is signed out.")
    assert "no engine chosen" in msg.lower() and "credit" not in msg.lower()


def test_a_real_key_failure_keeps_the_diagnostic_copy():
    msg = _stage1_failure_message("litellm", engine_detail=None)
    assert "credit" in msg.lower()

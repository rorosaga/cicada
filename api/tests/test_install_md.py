"""G76 (round 4): `install.md` is the fresh-Mac path a person pastes into an
agent — it names real commands, real Make targets, the README's clone URL and no
machine's paths."""
from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEXT = (REPO / "install.md").read_text(encoding="utf-8")


def test_it_names_the_real_steps():
    for command in ("./install.sh", "make install-app", "open ~/Applications/Cicada.app",
                    "http://127.0.0.1:8000/healthz"):
        assert command in TEXT, command
    clone = re.search(r"git clone (\S+)", (REPO / "README.md").read_text(encoding="utf-8")).group(1)
    assert f"git clone {clone}" in TEXT
    targets = set(re.findall(r"^([a-z][a-z-]*):", (REPO / "Makefile").read_text(encoding="utf-8"), re.M))
    for target in re.findall(r"make ([a-z][a-z-]*)", TEXT):
        assert target in targets, target


def test_it_never_loops_the_doctor_and_names_no_machine():
    assert "/Users/" not in TEXT and "/home/" not in TEXT
    assert "in a loop" in TEXT  # the fresh-bank doctor checks fail until the first Sleep (G76 prereq)


# --- the prompt a person pastes into their agent (G76, owner 2026-12-22) --------------------------------------------

README = (REPO / "README.md").read_text(encoding="utf-8")


def _prompt(text: str) -> str:
    return re.search(r"```text\n(Set up Cicada on this computer for me\..*?)\n```", text, re.S).group(1)


def test_the_readme_and_install_md_carry_the_same_prompt():
    assert _prompt(README) == _prompt(TEXT)


def test_the_prompt_names_only_our_own_addresses_and_pipes_nothing_to_a_shell():
    prompt = _prompt(TEXT)
    for url in re.findall(r"https?://\S+", prompt):
        assert re.match(r"https://(github\.com|raw\.githubusercontent\.com)/rorosaga/cicada(/|$)", url), url
    assert not re.search(r"\|\s*(ba|z)?sh\b", prompt)
    assert "wait for my yes" in prompt and "when I say yes" in prompt


def test_the_prompt_runs_scripts_and_flags_that_exist():
    prompt = _prompt(TEXT)
    from api.services import cli_map

    for script, flags in re.findall(r"/main/(scripts/\S+\.sh) -o \"\$f\" && bash \"\$f\"([^\n]*)", prompt):
        body = (REPO / script).read_text(encoding="utf-8")
        for flag in flags.split():
            assert f"    {flag})" in body.replace("      ", "    "), (script, flag)
    row = next(r for r in cli_map.rows() if r.command == ("connect",))
    assert "yes" in {a.prop for a in row.args} and not row.person

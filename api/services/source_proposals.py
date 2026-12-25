"""G61 "Where to check" (G208, ruling 36 D5, 2026-10-22) — the links already on the record, proposed as sources.

The owner, 2026-10-22: update sources are "of extreme importance, so any agent and cicada as well can provide/have a
heads up as to where to check the info … it might as well be a personal website, a google scholar account or anything".
Their name in every surface is **Where to check**; the stored key stays ``sources:`` (``fact_sources``).

Measured on the owner's bank before this step: 0 of 277 person pages carried a source, because every writer was
type-restricted, predicate-restricted or forbidden to infer, and every non-owner picture rung keys on a source. This
module is the inferred path that never writes the person's trust:

- :func:`candidates` — engine-free, no fetch. A **person** page's profile links (GitHub, X, Instagram, LinkedIn, Google
  Scholar, ORCID — :func:`profile_of`) written in the page's own text, or in a line of the person's OWN turn, in a
  conversation the page rests on, that also names the page; never a line that ties a LinkedIn address
  naming another person by a short name alone (:func:`somebody_elses`). A **project** or **tool** page's GitHub repository when the
  repository's name is the page's own name. Never a URL guessed from a name, never a handle read off a saved post.
  And (vision item 1, 2026-10-28) on a **project, company, concept, tool or place** page, every link the person saved
  whose read is about the page (:func:`saved_link_hits`): a save Stage 1 wrote one of the page's live claims from, or
  a saved-link page whose ``about`` claim names it (link recon) — the saved URL as it is on the record, linked to the
  saved-link page (``entity:``), its evidence the person's reason when they gave one. Never on a person's page (their
  sources are their own accounts), never a walled or secret-bearing link, never a page created.
- :func:`propose` — Sleep's tail step: each candidate lands as a held entry (``proposed: true`` plus where it was
  found, ``evidence``), respecting ``sources_removed`` and the caps; then :func:`adopt_on` takes every held entry the
  record backs beyond doubt — an agent's too (``cicada_add_source(inferred=true)``) — as Cicada's own (``adopted:
  <reason>``, ruling 90, owner 2026-12-01). Nothing is asked: what stays held is never drawn and never a question, and
  :func:`retire_items` removes the older "Confirm N links" review. Idempotent: a second run writes nothing.
- :func:`answer` / :func:`settle_rule` — kept only for an older item the person took a settle back on.
- :func:`link_kind` — what the entity card's chips draw for any source.

A held proposal is never trusted (``fact_sources.trusted``), never the person's own account (``person_photo``), never
re-checked (``source_refresh.tracked``). An adopted one is all three, like one the person took — except a saved link,
which is listed and never visited again (:data:`UNVISITED`). The person's Remove is the quiet "no": a tombstone no
writer re-adds, and a higher bar for that kind of link on that page (:func:`adopt_reason`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from loguru import logger

from api.services import agent_name
from api.services import authorship, fact_sources, markdown_parser, page_lock, person_photo, text_fold

ASKS = "sources"
YES = "yes"
NO = "no"
TRIGGER = "sleep/where-to-check"
AUTHOR = fact_sources.CICADA
UNCERTAINTY = "where_to_check"
PERSON_TYPES = frozenset({"person"})
REPO_TYPES = frozenset({"project", "tool"})
#: Proposals written on one page in one run, and conversations read per page (the newest).
MAX_PER_PAGE = 4
MAX_EPISODES = 40
MAX_LINE_CHARS = 400
#: The predicates a proposal is filed under — each a profile predicate `person_photo.is_own_account` accepts once taken.
PROFILE_KINDS = ("github", "x", "instagram", "linkedin", "scholar", "orcid")
REPO = "repo"
#: Pages a saved link can be where to check (vision item 1): what a page can be "about" (`link_recon.RELATABLE_TYPES`)
#: less a person — a person's sources are accounts that are theirs, never an article someone wrote about them.
SAVED_LINK_TYPES = frozenset({"project", "company", "concept", "tool", "location"})
#: A saved link's proposal is filed under no predicate: where to check the page as a whole.
SAVED = ""

_ORCID_RE = re.compile(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]")
_SCHOLAR_ID_RE = re.compile(r"[A-Za-z0-9_-]{6,20}")


# ---- what a link is ------------------------------------------------------------------------------------------------


def _scholar_id(ref: str) -> str | None:
    try:
        parsed = urlparse(ref.strip())
        host = (parsed.hostname or "").lower()
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not re.fullmatch(r"scholar\.google\.[a-z.]{2,8}", host):
        return None
    if parsed.path.rstrip("/") != "/citations":
        return None
    user = (parse_qs(parsed.query).get("user") or [""])[0]
    return user if _SCHOLAR_ID_RE.fullmatch(user) else None


def _orcid(ref: str) -> str | None:
    parts = person_photo._profile_parts(ref, ("orcid.org", "www.orcid.org"))
    if not parts or len(parts) != 1 or not _ORCID_RE.fullmatch(parts[0]):
        return None
    return parts[0]


def github_repo(ref) -> tuple[str, str] | None:
    """``(owner, repo)`` of a GitHub repository's own URL (`https://github.com/<owner>/<repo>`) — None otherwise."""
    parts = person_photo._profile_parts(ref, ("github.com", "www.github.com"))
    if not parts or len(parts) != 2:
        return None
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if person_photo.github_username(f"https://github.com/{owner}") is None or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}",
                                                                                                 repo):
        return None
    return owner, repo


def profile_of(ref) -> tuple[str, str, str] | None:
    """``(kind, canonical ref, label)`` for a profile link of one of :data:`PROFILE_KINDS` — None for anything else
    (a post, a repository, a site page, another host). The canonical ref is the one form every writer stores, so one
    profile is never listed twice under two spellings."""
    if not isinstance(ref, str):
        return None
    if (name := person_photo.github_username(ref)) is not None:
        return "github", f"https://github.com/{name}", f"@{name}"
    if (name := person_photo.x_handle(ref)) is not None:
        return "x", f"https://x.com/{name}", f"@{name}"
    if (name := person_photo.instagram_handle(ref)) is not None:
        return "instagram", f"https://www.instagram.com/{name}", f"@{name}"
    if (name := person_photo.linkedin_slug(ref)) is not None:
        return "linkedin", f"https://www.linkedin.com/in/{name}", "LinkedIn"
    if (name := _scholar_id(ref)) is not None:
        return "scholar", f"https://scholar.google.com/citations?user={name}", "Google Scholar"
    if (name := _orcid(ref)) is not None:
        return "orcid", f"https://orcid.org/{name}", "ORCID"
    return None


def link_kind(source: dict) -> tuple[str, str]:
    """``(kind, label)`` the entity card draws for one source — a chip's glyph and its words. ``kind`` is one of
    the :data:`PROFILE_KINDS`, ``repo``, ``contacts``, ``website``, ``app``, ``path`` or ``note``. Derived at read,
    never stored."""
    from api.services import reading_hosts

    ref = str(source.get("ref") or "").strip()
    kind = str(source.get("kind") or "").strip().lower()
    if ref.startswith("addressbook://"):
        return "contacts", "Contacts"
    if kind == fact_sources.KIND_NOTE:
        return "note", ref if len(ref) <= 40 else ref[:39].rstrip() + "…"
    if kind in fact_sources.LOCAL_KINDS:
        return "path", Path(ref).name or ref
    if kind == fact_sources.KIND_APP:
        return "app", ref
    if (profile := profile_of(ref)) is not None:
        return profile[0], profile[2]
    if (repo := github_repo(ref)) is not None:
        return REPO, f"{repo[0]}/{repo[1]}"
    try:
        site = reading_hosts.site_of(ref)
    except Exception:  # noqa: BLE001 — an odd ref is still a chip
        site = ""
    if site == "x":
        # UI review of #422: an X link the strict parser refuses (a hyphen, a post) is still X on the chip — `@` and
        # its first path segment, display only. Anything that asks for a picture keeps `person_photo.x_handle`, so the
        # avatar proxy is only ever handed a valid handle.
        try:
            first = next((p for p in urlparse(ref).path.split("/") if p), "")
        except ValueError:
            first = ""
        return "x", f"@{first}" if first else "X"
    return "website", site or ref


# ---- finding them on the record ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    ref: str
    predicate: str
    #: ``{"page": true}`` (the page's own text), ``{"episode", "start", "end"}`` (the person's own line) or
    #: ``{"episode", "kind": "save"}`` (a saved link with no reason: the save itself).
    evidence: dict
    #: The page that knows more about the link (``fact_sources`` ``entity:``): a saved link's own page.
    entity: str = ""


def _names(fm: dict) -> list[str]:
    out = [str(fm.get("name") or "").strip()]
    out += [str(a).strip() for a in fm.get("aliases") or [] if str(a).strip()]
    return [n for n in out if len(n) >= 2]


def names_page(text: str, fm: dict) -> bool:
    """The page's name or one of its aliases, whole-word, in ``text``."""
    from api.services import evidence

    return any(evidence.locate(text, name, whole_word=True) for name in _names(fm))


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text_fold.fold(text))


def _name_words(text: str) -> list[str]:
    from api.services import given_names

    return [w for w in re.findall(r"[^\W\d_]+", text_fold.fold(text))
            if len(w) > 1 and w not in given_names._SMALL and w not in given_names._TITLES]


def somebody_elses(ref: str, fm: dict, line: str) -> bool:
    """A LinkedIn profile whose own address names another person (2026-12-25, a real night: a page also called by a short
    name was given the profile of a stranger who has that short name for a surname, since the address alone "named" it).

    LinkedIn writes a member's name into the address (``/in/<given>-<surname>-1a2b3c``). When its first name can be none of
    the page's given names (`given_names.could_be`: a short form, another language's form and a typo can) and it carries no
    surname of the page's, one given name or nickname ties nothing: only a full name of the page's beside the link in
    ``line`` does. An address of one word names nobody and is left as it was, and so is a link in the page's own text."""
    from api.services import given_names

    slug = person_photo.linkedin_slug(ref)
    parts = [w for p in re.split(r"[-_.]+", unquote(slug or "")) if not any(ch.isdigit() for ch in p) for w in _name_words(p)]
    names = [w for w in map(_name_words, _names(fm)) if w]
    if len(parts) < 2 or not names:
        return False
    full = [n for n in names if len(n) > 1]
    given = {w for n in full for w in n[:-1]} | {n[0] for n in names if len(n) == 1}
    if set(parts) & {w for n in full for w in n[1:]} or any(given_names.could_be(parts[0], g) for g in given):
        return False
    said = fact_sources._URL_RE.sub(" ", line or "")
    return not any(names_page(said, {"name": n}) for n in _names(fm) if len(_name_words(n)) > 1)


def _person_line_hits(memory_path: Path, fm: dict) -> list[Candidate]:
    """Profile links in a line of the person's own turn that names the page, across the page's newest conversations."""
    from api.services import evidence, inbox_tend

    out: list[Candidate] = []
    episodes = [str(e) for e in fm.get("source_episodes") or [] if str(e).startswith("ep_")]
    for ep in sorted(set(episodes))[-MAX_EPISODES:]:
        doc = evidence.source_document(memory_path, ep)
        if doc is None:
            continue
        ep_fm, text = doc
        for turn in evidence.turns(text, override=authorship.of(ep_fm), gaps=evidence.gap_ranges(ep_fm, text)):
            if turn.role != "user":   # an agent's saved note is `assistant` (ruling 50, `authorship.of`)
                continue
            pos = turn.content_start
            for line in text[turn.content_start:turn.end].split("\n"):
                start, end = pos, pos + len(line)
                pos = end + 1
                if "http" not in line or len(line.strip()) > MAX_LINE_CHARS or not names_page(line, fm):
                    continue
                for url in fact_sources.urls_in(line):
                    if (profile := profile_of(url)) is not None and not somebody_elses(profile[1], fm, line):
                        lead = len(line) - len(line.lstrip())
                        tail = len(line.rstrip())
                        out.append(Candidate(profile[1], profile[0],
                                             {"episode": ep, "start": start + lead, "end": start + tail}))
    return out


def _save_of(memory_path: Path, episode_id: str) -> tuple[str, str] | None:
    """``(url, saved-link page id)`` when ``episode_id`` is a saved link's episode (``media_ingestor`` stamps both),
    else None. Cached frontmatter only."""
    from api.services import bank_index

    if not str(episode_id).startswith("ep_"):
        return None
    f = bank_index.file(Path(memory_path), "episodes", f"{episode_id}.md")
    fm = (f.frontmatter or {}) if f is not None else {}
    url, media_id = str(fm.get("url") or "").strip(), str(fm.get("media_entity_id") or "").strip()
    return (url, media_id) if url.startswith(("http://", "https://")) and media_id else None


#: Search engines: a results page is where the person looked, never where to check a thing.
_SEARCH_HOSTS = ("google.", "bing.com", "duckduckgo.com", "search.yahoo.com", "search.brave.com", "yandex.",
                 "baidu.com", "ecosia.org", "kagi.com", "startpage.com")


def _is_search_page(ref: str) -> bool:
    try:
        parsed = urlparse(ref)
    except ValueError:
        return True
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if not any(host.startswith(h) or host == h.rstrip(".") for h in _SEARCH_HOSTS):
        return False
    return parsed.path.startswith("/search") or "q" in parse_qs(parsed.query)


def _saved_ref(url: str) -> str | None:
    """The saved URL as a source may store it — or None. Secret-free (``clean_text``), no fragment, at most
    ``MAX_REF_CHARS``, and a page anyone can open: not a walled host (only the person's signed-in session opens it), a
    private workspace, a secret-bearing link, a video, a paper or an AI app's page (``reading_hosts.classify``, the
    reader's own structural verdict), nor a search engine's results page."""
    from api.services import reading_hosts

    try:
        ref = fact_sources.clean_text(url.split("#", 1)[0].strip())
    except fact_sources.InvalidSource:
        return None
    if not ref or len(ref) > fact_sources.MAX_REF_CHARS:
        return None
    verdict = reading_hosts.classify(ref)
    if not verdict.ok or verdict.walled or _is_search_page(ref):
        return None
    return ref


def _save_candidate(memory_path: Path, episode_id: str, url: str, media_id: str) -> Candidate | None:
    from api.services import saved_why

    ref = _saved_ref(url)
    if ref is None:
        return None
    span = saved_why.reason_span(memory_path, episode_id)
    evidence = ({"episode": episode_id, "start": span[0], "end": span[1]} if span
                else {"episode": episode_id, "kind": "save"})
    return Candidate(ref, SAVED, evidence, entity=media_id)


#: An ``about`` claim in either fence form (a JSON line, or a legacy YAML list).
_ABOUT_RE = re.compile(r'"predicate":\s*"about"|predicate:\s*about\b')


def about_index(memory_path: Path) -> dict[str, list[tuple[str, str]]]:
    """``{page id: [(saved-link page id, its first episode)]}`` — every live ``about`` claim on a saved-link page (link
    recon, G102), read once per run: a plain substring test on each saved-link file first, so only a page that holds
    an ``about`` claim is parsed."""
    from api.services.claims import parse_claims

    out: dict[str, list[tuple[str, str]]] = {}
    for path in sorted((Path(memory_path) / "entities").glob("media-*.md")):
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
            if not _ABOUT_RE.search(raw):
                continue
            parsed = markdown_parser.parse(path)
            claims = parse_claims(parsed.body, strict=False)
        except Exception:  # noqa: BLE001 — an unreadable page relates nothing
            continue
        episodes = [str(e) for e in (parsed.frontmatter or {}).get("source_episodes") or [] if str(e).startswith("ep_")]
        for c in claims:
            if c.predicate == "about" and c.valid_to is None and c.object and episodes:
                out.setdefault(str(c.object), []).append((path.stem, episodes[0]))
    return out


def saved_link_hits(memory_path: Path, page_id: str, fm: dict, body: str,
                    about: dict[str, list[tuple[str, str]]] | None = None) -> list[Candidate]:
    """The links the person saved whose read is about this page (see the module docstring), newest save first."""
    from api.services.claims import parse_claims

    if str(fm.get("type") or "").strip().lower() not in SAVED_LINK_TYPES or not page_id:
        return []
    try:
        claims = [c for c in parse_claims(body or "", strict=False) if c.valid_to is None]
    except Exception:  # noqa: BLE001
        claims = []
    cited: set[str] = set()
    for c in claims:
        cited |= {str(e) for e in c.source_episodes or []}
        cited |= {str(ev.episode) for ev in c.evidence or [] if getattr(ev, "episode", None)}
    out: list[Candidate] = []
    for ep in sorted({str(e) for e in fm.get("source_episodes") or []} & cited, reverse=True)[:MAX_EPISODES]:
        save = _save_of(memory_path, ep)
        if save is not None and save[1] != page_id and (cand := _save_candidate(memory_path, ep, *save)) is not None:
            out.append(cand)
    for media_id, ep in (about or {}).get(page_id, []):
        save = _save_of(memory_path, ep)
        if save is not None and save[1] == media_id and (cand := _save_candidate(memory_path, ep, *save)) is not None:
            out.append(cand)
    return out


def candidates(memory_path: Path, fm: dict, body: str, *, page_id: str = "",
               about: dict[str, list[tuple[str, str]]] | None = None) -> list[Candidate]:
    """What the record already says this page can be checked at — see the module docstring. Deduplicated by ref (the
    person's own line wins over the page's text: it carries their words), in the order found."""
    kind = str(fm.get("type") or "").strip().lower()
    found: list[Candidate] = []
    if kind in PERSON_TYPES:
        found += _person_line_hits(memory_path, fm)
        for url in fact_sources.urls_in(body or ""):
            if (profile := profile_of(url)) is not None:
                found.append(Candidate(profile[1], profile[0], {"page": True}))
    elif kind in REPO_TYPES:
        own = {_squash(n) for n in _names(fm)} - {""}
        for url in fact_sources.urls_in(body or ""):
            repo = github_repo(url)
            if repo is not None and _squash(repo[1]) in own:
                found.append(Candidate(f"https://github.com/{repo[0]}/{repo[1]}", REPO, {"page": True}))
    found += saved_link_hits(memory_path, page_id, fm, body, about)
    out: list[Candidate] = []
    for cand in found:
        if all(c.ref.lower() != cand.ref.lower() for c in out):
            out.append(cand)
    return out


def _listed(fm: dict, ref: str) -> bool:
    """Already a source under any fact, or removed under any fact (whoever removed it)."""
    key = ref.lower().rstrip("/")
    for s in fact_sources.as_sources(fm.get("sources")):
        if str(s.get("ref") or "").strip().lower().rstrip("/") == key:
            return True
        theirs = profile_of(str(s.get("ref") or ""))
        if theirs is not None and theirs[1].lower() == key:
            return True
    for tomb in fm.get(fact_sources.REMOVED_KEY) or []:
        if isinstance(tomb, dict):
            other = str(tomb.get("ref") or "").strip()
            theirs = profile_of(other)
            if other.lower().rstrip("/") == key or (theirs is not None and theirs[1].lower() == key):
                return True
    return False


def propose_on(fm: dict, cands: list[Candidate], *, today: str | None = None, limit: int = MAX_PER_PAGE) -> int:
    """Put each candidate on ``fm`` as a proposal by Cicada (pure over the dict; the caller writes). Never over a
    listed or removed key, never past a cap. Returns how many were added."""
    added = 0
    for cand in cands:
        if added >= limit:
            break
        existing = [s for s in (fm.get("sources") or []) if isinstance(s, dict)]
        if _listed(fm, cand.ref):
            continue
        if len(existing) >= fact_sources.MAX_SOURCES or sum(
                1 for s in existing if fact_sources.same_predicate(s.get("predicate"), cand.predicate)) \
                >= fact_sources.MAX_PER_PREDICATE:
            break
        entry = {"ref": cand.ref, "kind": fact_sources.KIND_URL}
        if cand.predicate:
            entry["predicate"] = cand.predicate
        entry.update({"added_by": AUTHOR, "added_at": today or str(date.today()), fact_sources.PROPOSED: True,
                      "evidence": dict(cand.evidence)})
        if cand.entity:
            entry["entity"] = cand.entity
        fm["sources"] = existing + [entry]
        added += 1
    return added


def withdraw_on(memory_path: Path, fm: dict) -> int:
    """Take back a held guess of Cicada's own that it would no longer make (:func:`somebody_elses`): never one anybody
    took, added or was matched to. It was never shown, so nothing is remembered as removed. Returns how many left."""
    rows = fm.get("sources")
    if not isinstance(rows, list) or str(fm.get("type") or "").strip().lower() not in PERSON_TYPES:
        return 0

    def wrong(s) -> bool:
        if not isinstance(s, dict) or not fact_sources.is_proposed(s) or s.get("added_by") != AUTHOR or s.get(_MATCHED_KEY):
            return False
        got = _span_words(memory_path, s.get("evidence"))
        return got is not None and somebody_elses(str(s.get("ref") or ""), fm, got[0])

    kept = [s for s in rows if not wrong(s)]
    if len(kept) == len(rows):
        return 0
    if kept:
        fm["sources"] = kept
    else:
        fm.pop("sources")
    return len(rows) - len(kept)


def pending(fm: dict) -> list[dict]:
    """The page's proposals still waiting for the person, in file order."""
    return [s for s in fact_sources.as_sources(fm.get("sources")) if fact_sources.is_proposed(s)]


# ---- adopting: Cicada takes what the record ties to the page (ruling 90) --------------------------------------------
#
# Owner 2026-12-01: "i dont see why cheat sheet links should be reviewed or approved by me manually. this is what cicada
# should literally do." A waiting link the record ties to its page beyond doubt is ADOPTED by Cicada itself
# (``adopted: <reason>``, its ``evidence`` kept): trusted, drawn and re-checked like one the person took. Anything less
# stays a quiet proposal — never drawn, never asked — that a later run takes once the record backs it. The person's
# quiet Remove leaves a tombstone no writer re-adds, and raises the bar for that kind of link on that page.

#: The account's name is the page's own name or alias ("Bob Example" <-> ``bob-example``, ``bobexample-1a2b3c``).
ADOPT_NAMED = "named_account"
#: An id-only profile (ORCID, Scholar) the person's own located line gives, naming this one page.
ADOPT_OWN_WORDS = "your_words"
#: The owner's page: the GitHub account that owns the repositories the person's connected GitHub lists as theirs.
ADOPT_YOUR_GITHUB = "your_github"
#: A project's or tool's repository named as the page.
ADOPT_REPO = "repo_name"
#: A link the person saved whose read is about the page.
ADOPT_SAVED = "saved_about"
#: An agent's located evidence names the page and carries the link.
ADOPT_AGENT = "agent_found"
ADOPT_REASONS = (ADOPT_NAMED, ADOPT_OWN_WORDS, ADOPT_YOUR_GITHUB, ADOPT_REPO, ADOPT_SAVED, ADOPT_AGENT)
#: Adopted links that are references, not places to look again: a saved link's read is already in the bank.
UNVISITED = frozenset({ADOPT_SAVED})
#: A profile kind a person keeps ONE of: a second account of that kind is never adopted beside a trusted one.
ONE_PER_PAGE = frozenset(PROFILE_KINDS)
#: Writers whose proposals are judged by their own rulings (a connection matched by alias, a follow matched by name):
#: never adopted here.
_MATCHED_KEY = "match"
#: A name this short (squashed) matches too many accounts to stand alone.
_MIN_NAME_CHARS = 6


@dataclass(frozen=True)
class Context:
    """What one run reads once: the bank's page names (another page named in a line) and the owner's GitHub login."""

    page_names: frozenset[str] = frozenset()
    owner_github: str = ""


def context(memory_path: Path) -> Context:
    from api.services import inbox_tend

    try:
        names = inbox_tend._page_names(Path(memory_path))
    except Exception:  # noqa: BLE001 — no names: a line naming another page cannot be told, so nothing rests on one
        names = frozenset()
    return Context(names, owner_github(memory_path))


def owner_github(memory_path: Path) -> str:
    """The GitHub login that owns most of the repositories the person's connected GitHub lists as their own — "" when
    nothing is connected. Read from the synced records, never asked of GitHub."""
    from collections import Counter

    from api.services import github_repos

    try:
        rows = github_repos.owned(Path(memory_path))
    except Exception:  # noqa: BLE001 — no sync, no login
        return ""
    owners = Counter(str(r.get("full_name") or "").split("/", 1)[0].lower() for r in rows if "/" in str(
        r.get("full_name") or ""))
    return owners.most_common(1)[0][0] if owners else ""


def _handle_forms(handle: str) -> set[str]:
    """The handle squashed, and again without trailing parts that carry a digit (LinkedIn's ``-1a2b3c`` suffix)."""
    parts = [p for p in re.split(r"[-_.]+", handle.lower()) if p]
    out = {_squash(handle)}
    while parts and any(ch.isdigit() for ch in parts[-1]):
        parts.pop()
    if parts:
        out.add(_squash("".join(parts)))
    return out - {""}


def handle_is_named(ref: str, fm: dict) -> bool:
    """The link's account name is the page's name or an alias, squashed — a full name or one long enough to stand
    alone (a bare "Sam" matches too many accounts)."""
    handle = handle_of(ref)
    if handle is None:
        return False
    own = {_squash(n) for n in _names(fm) if len(n.split()) >= 2 or len(_squash(n)) >= _MIN_NAME_CHARS} - {""}
    return bool(_handle_forms(handle) & own)


def _span_words(memory_path: Path, ev: dict) -> tuple[str, str] | None:
    """``(words, turn kind)`` of a stored span, read again from its episode — None when it no longer reads."""
    from api.services import evidence

    if not isinstance(ev, dict) or not str(ev.get("episode") or "").startswith("ep_"):
        return None
    doc = evidence.source_document(Path(memory_path), str(ev["episode"]))
    if doc is None:
        return None
    try:
        words = doc[1][int(ev["start"]):int(ev["end"])]
    except (KeyError, TypeError, ValueError):
        return None
    return (words, str(ev.get("kind") or "user")) if words else None


def _only_this_page(words: str, fm: dict, page_names: frozenset[str]) -> bool:
    """``words`` name this page and no other page."""
    if not names_page(words, fm):
        return False
    line = f" {_norm(fact_sources._URL_RE.sub(' ', words))} "
    mine = {_norm(n) for n in _names(fm)} | {_norm(str(fm.get("name") or ""))}
    for name in page_names:
        folded = _norm(name)
        if folded and folded not in mine and f" {folded} " in line and not any(
                f" {folded} " in f" {m} " for m in mine):
            return False
    return True


def _same_link(url: str, ref: str) -> bool:
    """``url`` (as written) is the entry's link: the same profile in its canonical form, else the same address."""
    if (theirs := profile_of(ref)) is not None:
        return (mine := profile_of(url)) is not None and mine[1] == theirs[1]
    return url.split("#", 1)[0].rstrip("/").lower() == ref.rstrip("/").lower()


def _own_line(memory_path: Path, fm: dict, source: dict, page_names: frozenset[str]) -> bool:
    """The entry's evidence is the person's own located line, naming this one page and carrying this very link."""
    from api.services import inbox_tend

    ev = source.get("evidence")
    got = _span_words(memory_path, ev) if isinstance(ev, dict) else None
    if got is None:
        return False
    words, _kind = got
    ref = str(source.get("ref") or "")
    if not any(_same_link(u, ref) for u in fact_sources.urls_in(words)) or not _only_this_page(words, fm, page_names):
        return False
    return inbox_tend.persons_span(Path(memory_path), str(ev["episode"]), words) is not None


def _removed_by_person(fm: dict, predicate: str) -> bool:
    """The person removed an entry of this kind from this page before: Cicada learned to ask more of the next one."""
    for tomb in fm.get(fact_sources.REMOVED_KEY) or []:
        if isinstance(tomb, dict) and str(tomb.get("by") or "") == fact_sources.USER and fact_sources.same_predicate(
                tomb.get("predicate"), predicate):
            return True
    return False


def adopt_reason(memory_path: Path, page_id: str, fm: dict, source: dict, ctx: Context | None = None) -> str | None:
    """Why Cicada may take this waiting entry itself (one of :data:`ADOPT_REASONS`), or None — it then stays a quiet
    proposal. Never one the person removed (the caller's tombstone check), never another writer's matched guess.

    * a person's profile link: its account name is the page's name (:func:`handle_is_named`); an id-only profile
      (ORCID, Scholar) the person's own located line gives while naming this one page; or — the owner's page — the
      GitHub account that owns the person's own repositories. After the person removed one of that kind here, only a
      named account in the person's own line;
    * a project's or tool's repository whose name is the page's own;
    * a link the person saved whose read is about the page (after the person removed one here: only one saved with
      their own reason);
    * an agent's find whose located words name this one page and carry the link (a profile: as for any profile).
    """
    ctx = ctx or context(memory_path)
    if source.get(_MATCHED_KEY) or fact_sources.trusted(source):
        return None
    ref = str(source.get("ref") or "").strip()
    predicate = str(source.get("predicate") or "")
    who = str(source.get("added_by") or fact_sources.USER).strip() or fact_sources.USER
    page_type = str(fm.get("type") or "").strip().lower()
    removed = _removed_by_person(fm, predicate)
    profile = profile_of(ref)
    if profile is not None and page_type in PERSON_TYPES:
        named = handle_is_named(ref, fm)
        own = _own_line(memory_path, fm, source, ctx.page_names)
        if removed:
            return ADOPT_NAMED if named and own else None
        if named:
            return ADOPT_NAMED
        if own and handle_of(ref) is None:
            # Only an id-only profile (ORCID, Scholar) rests on the person's line alone: a line naming Bob can carry
            # Carol's handle ("Bob told me to follow <carol's link>", the review of #422), and a handle that is not
            # the page's name is never taken.
            return ADOPT_OWN_WORDS
        if (profile[0] == "github" and fm.get("owner") is True and ctx.owner_github
                and (handle_of(ref) or "").lower() == ctx.owner_github):
            return ADOPT_YOUR_GITHUB
        return None
    if who == AUTHOR:
        if predicate == REPO and page_type in REPO_TYPES and (repo := github_repo(ref)) is not None:
            own_names = {_squash(n) for n in _names(fm)} - {""}
            return ADOPT_REPO if _squash(repo[1]) in own_names and not removed else None
        if predicate == SAVED and source.get("entity") and page_type in SAVED_LINK_TYPES:
            ev = source.get("evidence") if isinstance(source.get("evidence"), dict) else {}
            if removed and ev.get("kind") == "save":
                return None
            return ADOPT_SAVED if _saved_ref(ref) == ref else None
        return None
    if who == fact_sources.USER or profile is not None:
        return None
    # An agent's find (`cicada_add_source(inferred=true)`): its located words name this page alone and carry the link.
    got = _span_words(memory_path, source.get("evidence"))
    if got is None or removed:
        return None
    words = got[0]
    if not any(_same_link(u, ref) for u in fact_sources.urls_in(words)):
        return None
    return ADOPT_AGENT if _only_this_page(words, fm, ctx.page_names) else None


def _strength(reason: str) -> int:
    return {ADOPT_NAMED: 0, ADOPT_YOUR_GITHUB: 1, ADOPT_OWN_WORDS: 2}.get(reason, 3)


def adopt_on(memory_path: Path, page_id: str, fm: dict, ctx: Context | None = None,
             held: frozenset[str] = frozenset()) -> int:
    """Adopt every waiting entry on ``fm`` that :func:`adopt_reason` backs (pure over the dict; the caller writes) —
    one account per profile kind on a person's page, the best-backed one, never beside one already trusted. ``held``:
    refs the person took a settle back on, which stay theirs to decide. Returns how many were adopted."""
    ctx = ctx or context(memory_path)
    entries = [s for s in (fm.get("sources") or []) if isinstance(s, dict)]
    is_person = str(fm.get("type") or "").strip().lower() in PERSON_TYPES
    have: set[str] = set()
    if is_person:
        for s in entries:
            if fact_sources.trusted(s) and (p := profile_of(str(s.get("ref") or ""))) is not None:
                have.add(p[0])
    picks: list[tuple[int, int, str]] = []
    for i, s in enumerate(entries):
        if not fact_sources.is_proposed(s) or str(s.get("ref") or "") in held:
            continue
        reason = adopt_reason(memory_path, page_id, fm, s, ctx)
        if reason is not None:
            picks.append((_strength(reason), i, reason))
    adopted = 0
    for _rank, i, reason in sorted(picks):
        s = entries[i]
        kind = (profile_of(str(s.get("ref") or "")) or ("",))[0] if is_person else ""
        if kind in ONE_PER_PAGE:
            if kind in have:
                continue
            have.add(kind)
        s.pop(fact_sources.PROPOSED, None)
        s[fact_sources.ADOPTED] = reason
        adopted += 1
    if adopted:
        fm["sources"] = entries
    return adopted


@page_lock.locked
def adopt_page(memory_path: Path, page_id: str, *, ctx: Context | None = None) -> int:
    """Adopt what the record backs on one page now (an agent's ``cicada_add_source(inferred=true)``); the caller
    commits. Holds the page lock."""
    page = Path(memory_path) / "entities" / f"{page_id}.md"
    if not page.is_file():
        return 0
    parsed = markdown_parser.parse(page)
    fm = parsed.frontmatter
    n = adopt_on(memory_path, page_id, fm, ctx)
    if n:
        markdown_parser.write(page, fm, parsed.body)
    return n


# ---- older items -----------------------------------------------------------------------------------------------
#
# Before ruling 90 every waiting link was a row of ONE grouped review ("Confirm N links", ``review: true``) or, for a
# link Sleep could settle under ruling 29, a one-row item. :func:`retire_items` removes them; one the person took a
# settle back on stays theirs, and these helpers keep answering it.

REVIEW = "review"


def _items(memory_path: Path) -> list[tuple[Path, dict]]:
    inbox = Path(memory_path) / "inbox"
    out = []
    if not inbox.is_dir():
        return out
    for path in sorted(inbox.glob("inbox-*.md")):
        try:
            fm = markdown_parser.parse(path).frontmatter
        except Exception:  # noqa: BLE001 — an unreadable item is no question
            continue
        if str(fm.get("asks") or "") == ASKS:
            out.append((path, dict(fm)))
    return out


def _review_words(rows: list[dict]) -> tuple[str, list[dict]]:
    n = len(rows)
    title = "Confirm 1 link" if n == 1 else f"Confirm {n} links"
    return title, [{"key": YES, "label": "Yes, keep them all" if n > 1 else "Yes, keep it"},
                   {"key": NO, "label": "No, remove them all" if n > 1 else "No, remove it"}]


def _single_words(row: dict) -> tuple[str, list[dict]]:
    name = row["page_name"]
    if row.get("page_type") == "person":
        return f"Is this {name}'s own account?", [{"key": YES, "label": "Yes, keep it"},
                                                  {"key": NO, "label": "No, not theirs"}]
    return f"Is this where to check for {name}?", [{"key": YES, "label": "Yes, keep it"},
                                                   {"key": NO, "label": "No, remove"}]


def _body(rows: list[dict]) -> str:
    lines = ["Where to check (links already on the record, waiting for you):", ""]
    for r in rows:
        ev = r.get("evidence") or {}
        where = (f"in your own words, {ev['episode']}" if ev.get("episode") and ev.get("kind", "user") == "user"
                 else f"a link you saved, {ev['episode']}" if ev.get("episode") and ev.get("kind") == "save"
                 else f"in {ev['episode']}" if ev.get("episode")
                 else f"listed as its official site on Wikidata ({ev.get('item')})" if ev.get("lookup") == "wikidata"
                 else "in the page's own text" if ev.get("page") else f"added by {agent_name.name(r.get('added_by'))}")
        lines.append(f"- {r['page_name']}: {r['label']} ({r['link_kind']}) {r['ref']}: {where}")
    return "\n".join(lines) + "\n"


def _write_item(path: Path, item: dict, rows: list[dict], *, review: bool) -> None:
    title, options = _review_words(rows) if review else _single_words(rows[0])
    item.update({"title": title, "question": title, "options": options, "rows": rows})
    if review:
        item[REVIEW] = True
        item.pop("entity_id", None)
        item.pop("entity_name", None)
    else:
        item.pop(REVIEW, None)
        item["entity_id"] = rows[0]["page"]
        item["entity_name"] = rows[0]["page_name"]
        ev = rows[0].get("evidence") or {}
        if ev.get("episode"):
            item["source_episode"] = ev["episode"]
    path.parent.mkdir(parents=True, exist_ok=True)
    markdown_parser.write(path, item, _body(rows))


def held_refs(memory_path: Path) -> dict[str, frozenset[str]]:
    """``{page id: refs}`` an older where-to-check item still holds because the person took Sleep's settle back: theirs
    to decide, never adopted."""
    from api.services import inbox_tend

    out: dict[str, set[str]] = {}
    for _path, fm in _items(Path(memory_path)):
        if str(fm.get(inbox_tend.UNDONE_KEY) or "") == "undone":
            for r in fm.get("rows") or []:
                if isinstance(r, dict) and r.get("page"):
                    out.setdefault(str(r["page"]), set()).add(str(r.get("ref") or ""))
    return {k: frozenset(v) for k, v in out.items()}


def retire_items(memory_path: Path, report: "Report", skip: frozenset[str] = frozenset()) -> None:
    """Ruling 90: no where-to-check question is asked any more. Every older item goes — the grouped "Confirm N links"
    review and each one-row question — except one the person took a settle back on (theirs, as it is) and one dirty
    before the run."""
    from api.services import inbox_tend

    memory_path = Path(memory_path)
    for path, fm in _items(memory_path):
        rel = path.relative_to(memory_path).as_posix()
        if rel in skip or str(fm.get(inbox_tend.UNDONE_KEY) or "") == "undone":
            continue
        if str(fm.get("status") or "pending") != "pending":
            continue   # an answered item is the person's record of their answer
        report.touch(memory_path, rel)
        path.unlink()


# ---- the Sleep step ------------------------------------------------------------------------------------------------


@dataclass
class Report:
    paths: list[str] = field(default_factory=list)
    proposed: int = 0
    #: Waiting links Cicada took itself this run (ruling 90).
    adopted: int = 0
    #: Its own held guesses it would no longer make, taken back (:func:`withdraw_on`).
    withdrawn: int = 0
    pages: int = 0
    #: Every file the step wrote, with its bytes before (None: it did not exist) — :func:`restore` puts them back.
    before: dict[str, bytes | None] = field(default_factory=dict)
    #: The bank the step ran on (set by :func:`propose`), for the commit's manifest verbs.
    root: str = ""

    def touch(self, memory_path: Path, rel: str) -> None:
        if rel not in self.before:
            p = Path(memory_path) / rel
            self.before[rel] = p.read_bytes() if p.exists() else None
        if rel not in self.paths:
            self.paths.append(rel)


def _pages(memory_path: Path):
    for path in sorted((Path(memory_path) / "entities").glob("*.md")):
        try:
            parsed = markdown_parser.parse(path)
        except Exception:  # noqa: BLE001 — an unreadable page proposes nothing
            continue
        yield path, parsed


def plan(memory_path: Path) -> list[tuple[str, list[Candidate]]]:
    """What :func:`propose` would add, per page — read-only (the dry-run script's body)."""
    out = []
    about = about_index(memory_path)
    for path, parsed in _pages(memory_path):
        fm = dict(parsed.frontmatter)
        if str(fm.get("status") or "") in ("archived", "dropped"):
            continue
        cands = [c for c in candidates(memory_path, fm, parsed.body, page_id=path.stem, about=about)
                 if not _listed(fm, c.ref)][:MAX_PER_PAGE]
        if cands:
            out.append((path.stem, cands))
    return out


def propose(memory_path: Path, skip: frozenset[str] = frozenset(), report: Report | None = None,
            *, today: str | None = None) -> Report:
    """Sleep's tail step (engine-free, no fetch): write each page's new proposals, then keep the review in step
    (:func:`sync_items`). Pages and items dirty before the run (``skip``) are not written. The caller commits
    ``report.paths``."""
    memory_path = Path(memory_path)
    report = report or Report()
    report.root = str(memory_path)
    about = about_index(memory_path)
    ctx = context(memory_path)
    held = held_refs(memory_path)
    for path, parsed in _pages(memory_path):
        rel = f"entities/{path.name}"
        fm = parsed.frontmatter
        if str(fm.get("status") or "") in ("archived", "dropped") or rel in skip:
            continue   # a page dirty before the run is not written
        cands = candidates(memory_path, fm, parsed.body, page_id=path.stem, about=about)
        withdrawn = withdraw_on(memory_path, fm) if pending(fm) else 0
        added = propose_on(fm, cands, today=today) if cands else 0
        took = adopt_on(memory_path, path.stem, fm, ctx, held.get(path.stem, frozenset())) if pending(fm) else 0
        if added or took or withdrawn:
            report.touch(memory_path, rel)
            markdown_parser.write(path, fm, parsed.body)
            report.proposed += added
            report.adopted += took
            report.withdrawn += withdrawn
            report.pages += 1
    retire_items(memory_path, report, skip)
    # A touch whose file ended byte-identical (a question already in step) is no change.
    for rel in list(report.paths):
        p = memory_path / rel
        now = p.read_bytes() if p.exists() else None
        if now == report.before.get(rel):
            report.paths.remove(rel)
            report.before.pop(rel, None)
    return report


def restore(memory_path: Path, report: Report) -> None:
    """Undo every file the step wrote (a failed commit must not leave its pages for another writer to sweep)."""
    for rel, data in report.before.items():
        p = Path(memory_path) / rel
        if data is None:
            p.unlink(missing_ok=True)
        else:
            p.write_bytes(data)


def commit_message(report: Report, day: date) -> str:
    from api.services import git_service

    def verb(rel: str) -> str:
        if report.before.get(rel) is None:
            return "created"
        return "removed" if not (Path(report.root) / rel).exists() else "updated"

    lines = [f"{rel}: {verb(rel)} (trigger: {TRIGGER})" for rel in report.paths]
    return git_service.build_commit_message(f"Where to check {day.isoformat()}", lines, authors=[AUTHOR])


# ---- answering it --------------------------------------------------------------------------------------------------


def _norm(text: str) -> str:
    """Folded words, single-spaced: what a whole-word name test compares."""
    return " ".join(re.findall(r"[a-z0-9]+", text_fold.fold(text or "")))


def handle_of(ref: str) -> str | None:
    """The account name a profile link carries (GitHub, X, Instagram, LinkedIn) — None for an id-only profile
    (Scholar, ORCID) or anything else."""
    for parse in (person_photo.github_username, person_photo.x_handle, person_photo.instagram_handle,
                  person_photo.linkedin_slug):
        if (name := parse(ref)) is not None:
            return name
    return None


def strict_quote(memory_path: Path, page_fm: dict, source: dict) -> dict | None:
    """Ruling 29, as strict as the review of #422 asked: may Sleep take this waiting link as the person's own word that
    it is THIS page's account? Only when ALL hold — else None, and the person decides:

    * its evidence is a located line of the person's own turn (``persons_span``, never an agent's words);
    * that line carries this very link;
    * the line names exactly ONE page — this one (no other page's name or alias appears in it);
    * the link's account name matches the page's name or one of its aliases, normalised ("Bob Example" ↔
      ``bob-example``, ``bob_example``, ``bob.example``) — co-occurrence is never proof ("Bob told me to follow
      <carol's link>" names Bob and carries Carol's account).

    Returns ``{"episode", "quote"}`` — the person's words, located again at settle time — when it holds."""
    from api.services import evidence, inbox_tend

    ev = source.get("evidence")
    ref = str(source.get("ref") or "")
    if not isinstance(ev, dict) or not ev.get("episode") or not ref:
        return None
    handle = handle_of(ref)
    own = {_squash(n) for n in _names(page_fm)} - {""}
    if handle is None or _squash(handle) not in own:
        return None
    doc = evidence.source_document(Path(memory_path), str(ev["episode"]))
    if doc is None:
        return None
    try:
        words = doc[1][int(ev["start"]):int(ev["end"])]
    except (KeyError, TypeError, ValueError):
        return None
    if not words or not names_page(words, page_fm):
        return None
    if not any((p := profile_of(u)) is not None and p[1] == ref for u in fact_sources.urls_in(words)):
        return None
    line = f" {_norm(fact_sources._URL_RE.sub(' ', words))} "
    mine = {_norm(n) for n in _names(page_fm)} | {_norm(str(page_fm.get("name") or ""))}
    for name in inbox_tend._page_names(Path(memory_path)):
        folded = _norm(name)
        if folded and folded not in mine and f" {folded} " in line and not any(
                f" {folded} " in f" {m} " for m in mine):
            return None   # another page is named in the same line: whose account it is, only the person says
    if inbox_tend.persons_span(Path(memory_path), str(ev["episode"]), words) is None:
        return None
    return {"episode": str(ev["episode"]), "quote": words}


def settle_rule(memory_path: Path, item_id: str, fm: dict):
    """Ruling 29 for a where-to-check item: ``(Decision, "")`` — ``named_account``, "yes" — only for a one-row item
    whose link still waits and still passes :func:`strict_quote`; the grouped review, and anything else, is
    ``(None, "person_only")``, so no engine and no other rule ever reads it."""
    from api.services import inbox_tend

    rows = [r for r in fm.get("rows") or [] if isinstance(r, dict)]
    if fm.get(REVIEW) or len(rows) != 1:
        return None, "person_only"
    row = rows[0]
    page = Path(memory_path) / "entities" / f"{row.get('page')}.md"
    if not page.is_file():
        return None, "person_only"
    page_fm = markdown_parser.parse(page).frontmatter
    source = next((s for s in pending(page_fm) if str(s["ref"]) == str(row.get("ref"))), None)
    quote = strict_quote(memory_path, page_fm, source) if source is not None else None
    if quote is None:
        return None, "person_only"
    return inbox_tend.Decision(item_id, "clarification", "named_account", {"action": "resolve", "option_key": YES},
                               answer="Yes", quote=quote, guard=inbox_tend._guard(memory_path, str(row["page"]))), ""


def answer_rows(memory_path: Path, rows: list[dict], take: bool) -> list[str]:
    """Answer each row on its own page (:func:`answer`); returns the pages that changed, in order."""
    pages: list[str] = []
    for page_id in dict.fromkeys(str(r.get("page") or "") for r in rows):
        refs = [str(r.get("ref") or "") for r in rows if r.get("page") == page_id]
        if page_id and answer(memory_path, page_id, refs, take):
            pages.append(page_id)
    return pages


@page_lock.locked
def answer(memory_path: Path, page_id: str, refs: list[str], take: bool) -> int:
    """The person's answer on a page: ``take`` makes each listed, still-waiting proposal theirs (``accepted``); else
    each is removed and remembered as removed by the person. Returns how many entries changed. Holds the page lock
    (re-entrant in one thread); the caller commits."""
    page = Path(memory_path) / "entities" / f"{page_id}.md"
    if not page.is_file():
        return 0
    parsed = markdown_parser.parse(page)
    fm = parsed.frontmatter
    wanted = {str(r) for r in refs}
    kept: list[dict] = []
    changed = 0
    for s in [s for s in (fm.get("sources") or []) if isinstance(s, dict)]:
        if str(s.get("ref") or "") in wanted and fact_sources.is_proposed(s):
            changed += 1
            if take:
                s = dict(s)
                s["accepted"] = True
                s.pop(fact_sources.PROPOSED, None)
            else:
                fact_sources._push_tombstone(fm, s, by=fact_sources.USER, reason="not where to check")
                continue
        kept.append(s)
    if not changed:
        return 0
    if kept:
        fm["sources"] = kept
    else:
        fm.pop("sources", None)
    markdown_parser.write(page, fm, parsed.body)
    logger.debug(f"where to check: {changed} answered")   # a count only — never a ref
    return changed

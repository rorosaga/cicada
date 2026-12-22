"""G245 (owner 2026-12-21, his folders made and changed in bulk by an agent he asked): Cicada's folders are the site's folders
as they are now. A folder renamed, emptied, deleted, or a post moved out of one, is followed by the next read, and a read
that stopped early is told from a post that left. Synthetic lists, placeholder names."""
from __future__ import annotations

import pytest

from _reading_fixtures import porcelain, reading  # noqa: F401 — `reading` is a fixture
from test_more_lists_g245 import _episode, _on, _record
from api.services import folder_pass, history_index, save_folders, saved_lists, saved_why

#: platform -> the i-th made-up post of that site: every site whose list has folders of its own.
SITES = {
    "x": lambda i: f"https://x.com/alice_example/status/{1000000000000000100 + i}",
    "instagram": lambda i: f"https://www.instagram.com/p/AAAAA{i:05d}/",
    "pinterest": lambda i: f"https://www.pinterest.com/pin/{10000000 + i}/",
    "tiktok": lambda i: f"https://www.tiktok.com/@alice_example/video/{1000000000 + i}",
}


@pytest.fixture(params=sorted(SITES))
def site(request, reading, monkeypatch):  # noqa: F811
    server, memory = reading
    monkeypatch.setattr(saved_lists, "DAILY_READS", 999)
    _on(request.param)
    return Site(server, memory, request.param)


@pytest.fixture
def ig(reading, monkeypatch):  # noqa: F811
    server, memory = reading
    monkeypatch.setattr(saved_lists, "DAILY_READS", 999)
    _on("instagram")
    return Site(server, memory, "instagram")


class Site:
    def __init__(self, server, memory, key):
        self.server, self.memory, self.key = server, memory, key

    def url(self, i):
        return SITES[self.key](i)

    def rows(self, ids):
        return [{"url": self.url(i), "author": "alice_example", "text": f"words {i}"} for i in ids]

    def all(self, ids, names=None, **kw):
        extra = {} if names is None else {"folder_names": names}
        return _record(self.server, self.key, items=self.rows(ids), reached_end=True, **extra, **kw)

    def folder(self, name, ids, end=True):
        return _record(self.server, self.key, items=self.rows(ids), folder=name, continues=True, reached_end=end)

    def held(self):
        origin = saved_lists.PLATFORMS[self.key].origin
        return {n: len(ids) for n, ids in save_folders.held_in(self.memory, origin).items()}

    def of(self, i):
        return [n for _, n in save_folders.folders_of(_episode(self.memory, self.url(i)).frontmatter)]


def test_folders_made_and_changed_in_bulk_are_followed(site):
    """Every case at once, on every site with folders: renamed, emptied, deleted, moved, in two, in none, brand new."""
    site.all(range(20), ["Old name", "To empty", "Stays", "To delete"])
    site.folder("Old name", [0, 1, 2]), site.folder("To empty", [3, 4])
    site.folder("Stays", [5, 6, 0]), site.folder("To delete", [7])
    assert site.of(0) == ["Old name", "Stays"] and site.of(8) == []

    def read():
        out = [site.all(range(20), ["New name", "To empty", "Stays", "Fresh"])]
        return out + [site.folder(n, ids) for n, ids in (("New name", [0, 1, 2]), ("To empty", []), ("Stays", [5]), ("Fresh", [6, 8]))]

    out = read()      # what is new is filed at once; what is missing waits, however little it is
    assert "2 folder(s) memory holds were not on this list" in out[0] and not any("taken out" in o for o in out)
    assert site.held() == {"Old name": 3, "New name": 3, "To empty": 2, "Stays": 3, "To delete": 1, "Fresh": 2}
    out = read()      # the next read says the same: now it is so
    assert "2 folder(s) memory held are not on" in out[0] and "still saved" in out[0]
    assert "2 post(s) held in \u201cTo empty\u201d are not in it" in out[2]
    assert "2 post(s) held in \u201cStays\u201d are not in it" in out[3]
    assert site.held() == {"New name": 3, "Stays": 1, "Fresh": 2}
    assert [site.of(i) for i in (0, 3, 5, 6, 7, 8)] == [["New name"], [], ["Stays"], ["Fresh"], [], ["Fresh"]]
    # every post is still a save, nothing is withdrawn, and git holds it all
    assert not any(history_index.unsaved_at(_episode(site.memory, site.url(i)).frontmatter) for i in range(20))
    assert porcelain(site.memory) == ""


def test_a_folder_page_that_stopped_early_takes_nothing_out(ig):
    ig.all(range(60), ["Big"])
    ig.folder("Big", range(40))
    assert ig.held() == {"Big": 40}
    ig.all(range(60), ["Big"])
    assert "taken out" not in ig.folder("Big", range(10), end=False)       # it never said it reached the end
    out = ig.folder("Big", range(10))                                       # it said so, and thirty are missing
    assert "one read alone does not say they left" in out and ig.held() == {"Big": 40}
    # the next read goes as far and shows the same: now they left
    ig.all(range(60), ["Big"])
    assert "30 post(s) held in" in ig.folder("Big", range(10)) and ig.held() == {"Big": 10}


def test_a_doubt_the_next_read_answers_is_dropped(ig):
    ig.all(range(60), ["Big"])
    ig.folder("Big", range(40))
    ig.all(range(60), ["Big"])
    ig.folder("Big", range(10))
    ig.all(range(60), ["Big"])
    ig.folder("Big", range(40))
    assert ig.held() == {"Big": 40}
    assert "folder_doubt" not in saved_lists.last(ig.memory, "instagram")


def test_the_sites_own_number_tells_the_end_from_an_early_stop(ig):
    ig.all(range(60), [{"name": "Big", "count": 40}])
    ig.folder("Big", range(40))
    # thirty moved out at once, and the site says ten are left: settled on this one read
    ig.all(range(60), [{"name": "Big", "count": 10}])
    assert "30 post(s) held in" in ig.folder("Big", range(10)) and ig.held() == {"Big": 10}
    # the site says ten and only nine were shown: one short is not one gone
    ig.all(range(60), [{"name": "Big", "count": 10}])
    out = ig.folder("Big", range(9))
    assert "says it holds 10 while 9 were shown" in out and ig.held() == {"Big": 10}


def test_with_no_number_from_the_site_one_missing_post_leaves_only_on_the_second_read(site):
    """Orchestrator 2026-12-22: two complete reads in a row, whenever the site gives no count, however few are missing."""
    site.all(range(20), ["Few"])
    site.folder("Few", range(8))
    site.all(range(20), ["Few"])
    assert "taken out" not in site.folder("Few", range(7)) and site.held() == {"Few": 8}
    # shown again: the doubt is gone, and a later miss starts from one
    site.all(range(20), ["Few"])
    site.folder("Few", range(8))
    for left in (8, 7):
        site.all(range(20), ["Few"])
        site.folder("Few", range(7))
        assert site.held() == {"Few": left}


def test_a_folder_missing_from_one_list_of_folders_keeps_its_posts(site):
    site.all(range(20), ["One", "Two"])
    site.folder("One", range(5)), site.folder("Two", range(5, 9))
    held = site.held()
    site.all(range(20), ["Two"]), site.all(range(20), ["One", "Two"]), site.all(range(20), ["Two"])   # never twice in a row
    assert site.held() == held
    # the same read listing the folders again is no second read
    _record(site.server, site.key, items=site.rows([0]), folder_names=["Two"], continues=True)
    assert site.held() == held
    assert "1 folder(s) memory held are not on" in site.all(range(20), ["Two"]) and site.held() == {"Two": 4}


def test_a_folder_that_changed_is_read_to_its_end_again(ig):
    names = ["One", "Two"]
    ig.all(range(30), [{"name": "One", "count": 10}, {"name": "Two", "count": 5}])
    ig.folder("One", range(10)), ig.folder("Two", range(10, 15))
    assert all(saved_lists.folder_whole(ig.memory, "instagram", n) for n in names)
    ig.all(range(30), [{"name": "One", "count": 10}, {"name": "Two", "count": 9}])     # only Two's number moved
    assert [saved_lists.folder_whole(ig.memory, "instagram", n) for n in names] == [True, False]
    ig.folder("Two", range(10, 19))
    ig.all(range(30), ["One", "Two", "Three"])                                          # a folder was made: any may have changed
    assert not any(saved_lists.folder_whole(ig.memory, "instagram", n) for n in names)


def test_a_folder_page_met_with_no_open_read_says_nothing_about_what_it_did_not_show(ig):
    ig.all(range(10), ["Few"])
    ig.folder("Few", [0, 1, 2])
    with saved_lists._locked() as data:      # the read ended long ago
        data["banks"][ig.memory.name]["instagram"]["pass"]["at"] = "2026-01-01T00:00:00+00:00"
    ig.folder("Few", [0])
    assert ig.held() == {"Few": 3}


def test_a_save_missing_from_cicadas_own_short_list_is_not_taken_away(site, monkeypatch):
    """Cicada's list of its own files once came back short (2026-12-22, `bank_index`). Whatever it lacks, nothing leaves a
    folder and nothing counts as unsaved: what is taken out is what the site's page did not show, never what a list lacks."""
    from api.services import bank_index

    site.all(range(40), ["Big", "Small"])
    site.folder("Big", range(20)), site.folder("Small", range(20, 23))
    held, real = {i: site.of(i) for i in range(40)}, bank_index.files

    def short(memory, sub):
        return [f for n, f in enumerate(real(memory, sub)) if sub != "episodes" or n % 3]   # a third is missing

    monkeypatch.setattr(bank_index, "files", short)
    assert site.held()["Big"] < 20
    site.all(range(40), ["Big", "Small"])
    out = site.folder("Big", range(20)) + site.folder("Small", range(20, 23))
    monkeypatch.undo()
    assert "taken out" not in out
    assert {i: site.of(i) for i in range(40)} == held
    assert not any(history_index.unsaved_at(_episode(site.memory, site.url(i)).frontmatter) for i in range(40))


def test_a_save_missing_from_one_answer_of_the_site_is_not_taken_away(site):
    """A read is many answers. One that lacks a post says nothing: another of the same read shows it, or the read never
    said it reached the end."""
    site.all(range(30), ["Big"])
    site.folder("Big", range(20))
    site.all(range(30), ["Big"])
    assert "taken out" not in site.folder("Big", [i for i in range(12) if i != 5], end=False)   # one answer without it
    assert "taken out" not in site.folder("Big", range(12, 20), end=False)                      # nor in the next
    assert site.held() == {"Big": 20}
    assert "taken out" not in site.folder("Big", [5], end=True)                                 # shown late: all of them
    assert site.held() == {"Big": 20}
    # the All page the same: a post in no answer of a read that did not reach the end is still saved
    _record(site.server, site.key, items=site.rows(range(1, 30)))
    assert not history_index.unsaved_at(_episode(site.memory, site.url(0)).frontmatter)


def test_no_folders_named_takes_none_away(ig):
    ig.all(range(5), ["Few"])
    ig.folder("Few", [0, 1])
    assert "an empty list takes none of them away" in ig.all(range(5), [])
    assert ig.held() == {"Few": 2}


def test_a_long_list_of_folders_is_taken_whole(ig):
    names = [f"Folder {i:02d}" for i in range(45)]
    out = ig.all(range(5), names)
    assert "45 folder(s) on this list" in out and saved_lists.folder_count(ig.memory, "instagram") == 45
    assert len(saved_lists.next_folders(ig.memory, names, "instagram")) == folder_pass.FOLDERS_PER_PASS


def test_a_read_he_asked_for_opens_every_folder(ig):
    names = [f"Folder {i:02d}" for i in range(20)]
    ig.all(range(30), names)
    assert saved_lists.ask_whole(ig.memory, "instagram")
    out = ig.all(range(30), names)
    assert "(all of them)" in out and "Folder 19" in out
    for i, name in enumerate(names):
        ig.folder(name, [i])
    assert ig.held() == {n: 1 for n in names}


def test_a_folder_is_its_id_and_its_new_name_reaches_every_save_and_his_reason(ig):
    ig.all(range(20), [{"name": "Mine", "id": "901"}, {"name": "Two", "id": "902"}, {"name": "No id"}])
    ig.folder("Mine", [0, 1, 2]), ig.folder("Two", [3, 4, 0]), ig.folder("No id", [5])
    for name in ("Mine", "No id"):
        save_folders.set_reason(ig.memory, site="instagram", folder=name,
                                answer=saved_why.Answer(reasons=[], project=None, project_name=None, text=f"for the {name}"))
    # "Mine" takes a new name, "Two" takes the name "Mine" had, and a folder with no id is only gone
    now = [{"name": "Renamed", "id": "901"}, {"name": "Mine", "id": "902"}, "Another"]
    out = ig.all(range(20), now)                             # a new name is followed at once: its id is known
    assert "2 folder(s) have a new name" in out and ig.held() == {"Renamed": 3, "Mine": 3, "No id": 1}
    assert "1 folder(s) memory held are not on" in ig.all(range(20), now)
    assert ig.held() == {"Renamed": 3, "Mine": 3}            # before any folder's page was opened again
    table = save_folders.load(ig.memory)["instagram-saved"]
    assert {n: r["text"] for n, r in table.items()} == {"Renamed": "for the Mine", "No id": "for the No id"}
    assert save_folders.reason_state(ig.memory, _episode(ig.memory, ig.url(1)).frontmatter) == "folder"
    assert save_folders.reason_state(ig.memory, _episode(ig.memory, ig.url(3)).frontmatter) is None
    assert porcelain(ig.memory) == ""


def test_machine_state_keeps_no_folder_name(ig):
    ig.all(range(60), [{"name": "Secret garden", "count": 3, "id": "777001"}, "Plain"])
    ig.folder("Secret garden", [0, 1, 2]), ig.folder("Plain", range(40))
    ig.all(range(60), ["Plain"])
    ig.folder("Plain", range(5))
    state = saved_lists.path().read_text()
    assert "Secret" not in state and "Plain" not in state and "777001" not in state and "folder_doubt" in state

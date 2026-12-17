"""G171: a page's provenance keeps its source keys across writes (synthetic sources only).

`encode` numbered sources by first use, so one fact added or dropped near the top renumbered every row after it: on a
real page, 190 of 340 sources for 4 new, and a Sleep batch's commit was mostly that renumbering (40,258 of 55,612 entity
diff lines over one night). A kept source now keeps its key; a new one takes a key no longer cited, then the next number.
"""
import yaml

from api.services import section_provenance as sp
from api.services.claims import Evidence


def _ev(n: int, hash_: str | None = None) -> Evidence:
    return Evidence(episode=f'ep_2026-10-{n % 28 + 1:02d}_{n:03d}', hash=hash_ or f'{n:012x}', kind='user',
                    start=0, end=5)


def _records(sources: list[Evidence]) -> dict:
    # One item per source, keyed by its source (as a page's items are by their text), so dropping one moves no other.
    return {'key_facts': {ev.hash[::-1]: (ev.hash, [ev]) for ev in sources}}


def _diff_lines(a: dict, b: dict) -> int:
    la = yaml.dump(a, default_flow_style=False, sort_keys=False).splitlines()
    lb = yaml.dump(b, default_flow_style=False, sort_keys=False).splitlines()
    return len(set(la) ^ set(lb))


def test_a_source_dropped_at_the_top_leaves_every_other_key_as_it_was():
    evs = [_ev(n) for n in range(40)]
    before = sp.encode(_records(evs))
    records = _records(evs[1:])
    after = sp.encode(records, before)
    assert sp.decode(after) == sp.decode(sp.encode(records))   # the same rows, whatever the keys
    kept = {v: k for k, v in before['sources'].items()}
    assert all(kept[v] == k for k, v in after['sources'].items())
    assert _diff_lines(before, after) <= 4   # the dropped source's table line and its one row; the rest unchanged


def test_a_new_source_takes_a_freed_key_then_the_next_number():
    evs = [_ev(n) for n in range(5)]
    before = sp.encode(_records(evs))
    # A revised conversation: its new body replaces the old one's rows; it takes the freed key.
    revised = _ev(2, 'abcdefabcdef')
    after = sp.encode(_records([evs[0], evs[1], revised, evs[3], evs[4], _ev(9)]), before)
    by_value = {v: k for k, v in after['sources'].items()}
    assert by_value[f'{revised.episode} {revised.hash}'] == 's2'
    assert by_value[f'{_ev(9).episode} {_ev(9).hash}'] == 's5'
    assert list(after['sources']) == [f's{n}' for n in range(6)]   # the table stays in key order


def test_no_previous_record_or_an_unreadable_one_numbers_from_zero():
    evs = [_ev(n) for n in range(3)]
    for previous in (None, {}, {'v': 1, 'sources': ['bad']}, {'v': 1, 'sources': {'x1': 'a b'}}):
        assert list(sp.encode(_records(evs), previous)['sources']) == ['s0', 's1', 's2']


def test_refresh_keeps_keys_when_a_fact_is_added_above_the_others():
    body = '## Key Facts\n' + '\n'.join(f'- Fact number {n}.' for n in range(30))
    items = sp.scan(body)['key_facts']
    fm = {sp.FIELD: sp.encode({'key_facts': {item.key: (item.text_hash, [_ev(n)]) for n, item in enumerate(items)}})}
    before = dict(fm[sp.FIELD])
    new_body = body.replace('## Key Facts\n', '## Key Facts\n- A brand new fact.\n')
    entity = {sp.INPUTS: [{'field': 'key_facts', 'text': 'A brand new fact.', 'evidence': [_ev(99).to_dict()]}]}
    sp.refresh(fm, body, new_body, entity)
    after = fm[sp.FIELD]
    assert len(sp.matched(fm, new_body)['key_facts']) == 31
    old_keys = {v: k for k, v in before['sources'].items()}
    assert all(old_keys.get(v, k) == k for k, v in after['sources'].items())
    assert _diff_lines(before, after) <= 4

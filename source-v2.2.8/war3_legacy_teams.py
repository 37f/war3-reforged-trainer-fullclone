"""Session-scoped diplomacy changes shared by the pair and team editors."""
from dataclasses import dataclass


@dataclass(frozen=True)
class AllianceEdit:
    team: int | None
    pairs: dict[tuple[int, int], int]


def pair_relation(rows, pair):
    a, b = pair
    return ((rows[a] >> b) & 1) | (((rows[b] >> a) & 1) << 1)


def flip_directions(value):
    return ((value & 1) << 1) | ((value & 2) >> 1)


class LegacyAllianceHistory:
    def __init__(self):
        self.clear()

    def clear(self):
        self.handles = ()
        self.teams = ()
        self.originals = {}
        self.edits = {}
        self.pending = {}

    def observe(self, state):
        if state['handles'] != self.handles:
            self.clear()
            self.handles = state['handles']
            self.teams = state['teams']

    def template(self, slot):
        key = ('team', slot)
        edit = self.edits.get(key)
        return edit.team if edit and key not in self.pending else None

    def has(self, key):
        return key in self.edits or key in self.pending

    def plan(self, rows, remove, new_key=None, new_edit=None):
        edits = self.edits.copy()
        originals = self.originals.copy()
        affected = set()
        for key in remove:
            previous = edits.pop(key, None)
            if previous:
                affected.update(previous.pairs)
            affected.update(self.pending.get(key, ()))
        if new_edit is not None:
            edits[new_key] = new_edit
            affected.update(new_edit.pairs)

        writes = {}
        for pair in sorted(affected):
            current = pair_relation(rows, pair)
            original = originals.setdefault(pair, current)
            wanted = next((edit.pairs[pair] for edit in reversed(edits.values()) if pair in edit.pairs), original)
            if current != wanted:
                writes[pair] = (current, wanted)
        return edits, originals, affected, writes

    def commit(self, plan, removed):
        self.edits, originals, _, _ = plan
        for key in removed:
            self.pending.pop(key, None)
        remaining = {pair for edit in self.edits.values() for pair in edit.pairs}
        remaining.update(pair for pairs in self.pending.values() for pair in pairs)
        self.originals = {pair: originals[pair] for pair in remaining}

    def preserve_partial(self, keys, plan):
        _, originals, affected, _ = plan
        self.originals.update((pair, originals[pair]) for pair in affected)
        for key in keys:
            previous = self.edits.get(key)
            pairs = affected if len(keys) == 1 else set(previous.pairs if previous else ()) & affected
            self.pending.setdefault(key, set()).update(pairs)

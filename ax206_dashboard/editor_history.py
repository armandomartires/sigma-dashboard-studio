"""Bounded layout history; sensor samples and view preferences are not edits."""

from copy import deepcopy
import json


class EditorHistory:
    def __init__(self, limit=100):
        self.limit = limit
        self.reset()

    def reset(self):
        self.current = None
        self.undo = []
        self.redo = []

    @staticmethod
    def snapshot(widgets, selection, selected):
        from ax206_dashboard.compound import layout_copy
        items = layout_copy(widgets)
        # Keep example values in the snapshot, but ignore live values when
        # deciding whether an edit occurred.
        signature = layout_copy(items, signature=True)
        return (json.dumps(signature, sort_keys=True), items, set(selection), selected)

    def remember(self, widgets, selection, selected):
        state = self.snapshot(widgets, selection, selected)
        if self.current is not None and state[0] != self.current[0]:
            self.undo.append(self.current)
            del self.undo[:-self.limit]
            self.redo.clear()
        self.current = state

    def step(self, redo=False):
        source, destination = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if not source or self.current is None:
            return None
        destination.append(self.current)
        self.current = source.pop()
        return deepcopy(self.current[1:])

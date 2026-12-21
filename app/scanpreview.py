"""Bounded read-only gallery while the definitive cross-source join is pending."""

import heapq
import json
import os
from collections import Counter, defaultdict

from .db import connect
from .metadata import entry, join_files
from .sources import decorate, indexed_entry

WALK_PREVIEW_DELAY = 1.25


def walk_preview(path, rows, sources, read, allowed):
    """Make a small safe page even when enumerating the entire volume is slow."""
    feed = Preview(rows, sources)
    fresh = {}
    records = []
    with connect(path) as db:
        for p, st, key, source, root in rows:
            if not allowed():
                return feed, fresh
            found = db.execute("SELECT meta FROM files WHERE id=?", (key,)).fetchone()
            if found:
                meta = json.loads(found[0])
            else:
                meta = read(p, st)
                fresh[key] = meta
            records.append(indexed_entry(entry(p, st, meta), source, root))
        assets = feed.prepare(records)
        for a in assets:
            state = db.execute("SELECT state FROM assets WHERE id=?", (a["id"],)).fetchone()
            if state:
                a.update(json.loads(state[0]))
        feed.add(assets)
        if fresh:
            db.executemany(
                "INSERT OR REPLACE INTO files VALUES(?,?)",
                [(key, json.dumps(meta)) for key, meta in fresh.items() if not meta["err"]],
            )
    return feed, fresh


def stem(entry):
    return os.path.splitext(str(entry[0]))[0].casefold()


def leading_files(entries):
    """Visit a small recent window first, keeping still/movie siblings together.
    Leave the remainder in directory order to avoid random seeks across a USB disk.
    """
    if len(entries) < 96:
        return entries
    recent = heapq.nlargest(40, entries, key=lambda r: r[1].st_mtime_ns)
    wanted = {stem(r) for r in recent}
    front, rest = [], []
    for row in entries:
        (front if stem(row) in wanted else rest).append(row)
    front.sort(key=lambda r: r[1].st_mtime_ns, reverse=True)
    return front + rest


class Preview:
    """Publish only completed same-folder identities; no provisional edits or trash."""

    def __init__(self, entries, sources):
        self.sources = sources
        self.remaining = Counter(stem(r) for r in entries)
        self.waiting = defaultdict(list)
        self.visible = {}
        self.ids = []

    def prepare(self, records):
        ready = []
        for rec in records:
            key = rec["key"]
            self.waiting[key].append(rec)
            self.remaining[key] -= 1
            if not self.remaining[key]:
                ready.extend(self.waiting.pop(key))
        if not ready:
            return []
        grouped = join_files(ready, ready[0]["_root"])
        items = [
            a
            for a in grouped
            if (
                a["status"] == ""
                or a["status"] == "package"
                or (a["kind"] == "live" and a["status"] == "id" and a["_file"]["key"] == a["_clip"]["key"])
            )
        ]
        decorate(items, self.sources)
        return items

    def add(self, items):
        for item in items:
            if item["id"] not in self.visible:
                self.ids.append(item["id"])
                self.visible[item["id"]] = item

    def page(self, first, limit):
        return [self.visible[k] for k in self.ids[first : first + limit]]

"""Local, ordered album references. Operations here never write to the media folders."""

import time
import unicodedata
import uuid

from .db import connect

ALBUM_SCHEMA = """
CREATE TABLE IF NOT EXISTS album_nodes(
    id TEXT PRIMARY KEY, space TEXT NOT NULL, parent TEXT NOT NULL, kind TEXT NOT NULL,
    name TEXT NOT NULL, canonical TEXT NOT NULL, cover TEXT NOT NULL DEFAULT '',
    ordering TEXT NOT NULL DEFAULT 'recent', created REAL NOT NULL,
    UNIQUE(space,parent,canonical)
);
CREATE TABLE IF NOT EXISTS album_members(
    album TEXT NOT NULL REFERENCES album_nodes(id) ON DELETE CASCADE,
    asset TEXT NOT NULL, position INTEGER NOT NULL, PRIMARY KEY(album,asset)
);
CREATE INDEX IF NOT EXISTS album_order ON album_members(album,position);
CREATE INDEX IF NOT EXISTS asset_albums ON album_members(asset);
CREATE TABLE IF NOT EXISTS album_versions(space TEXT PRIMARY KEY, revision INTEGER NOT NULL);
"""


def normalized(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("请输入名称")
    name = unicodedata.normalize("NFC", name).strip()
    if not name or len(name) > 80 or any(ord(ch) < 32 for ch in name):
        raise ValueError("名称需要 1 至 80 个可显示字符")
    return name, unicodedata.normalize("NFKC", name).casefold()


def change_revision(db, space):
    db.execute(
        "INSERT INTO album_versions VALUES(?,1) ON CONFLICT(space) DO UPDATE SET revision=revision+1",
        (space,),
    )


def forget_purged(db, asset):
    spaces = list(
        db.execute(
            "SELECT DISTINCT n.space FROM album_nodes n JOIN album_members m ON n.id=m.album WHERE m.asset=?",
            (asset,),
        )
    )
    db.execute("UPDATE album_nodes SET cover='' WHERE cover=?", (asset,))
    db.execute("DELETE FROM album_members WHERE asset=?", (asset,))
    for (space,) in spaces:
        change_revision(db, space)


class Albums:
    def __init__(self, lib):
        self.lib = lib

    @property
    def space(self):
        state = self.lib.state
        return "practice" if state.get("practice") else "demo" if state.get("demo") else "local"

    def check(self, g):
        if type(g) is not int or self.lib.counter != g or self.lib.state.get("phase") != "ready":
            raise ValueError("图库已变化，请重新打开相簿")

    def _revision(self, db):
        rec = db.execute("SELECT revision FROM album_versions WHERE space=?", (self.space,)).fetchone()
        return rec[0] if rec else 0

    def _snapshot(self, db):
        entries = {}
        for key, kind, name, parent, cover, order in db.execute(
            "SELECT id,kind,name,parent,cover,ordering FROM album_nodes WHERE space=? ORDER BY created,id",
            (self.space,),
        ):
            entries[key] = {
                "id": key,
                "kind": kind,
                "name": name,
                "parent": parent,
                "cover": cover,
                "order": order,
                "ids": [],
                "missing": 0,
                "trashed": 0,
            }
        if entries:
            hidden = {
                key for (key,) in db.execute("SELECT json_extract(payload,'$._asset') FROM clean_baskets")
            }
            for key, asset in db.execute(
                "SELECT m.album,m.asset FROM album_members m JOIN album_nodes n ON n.id=m.album "
                "WHERE n.space=? ORDER BY m.album,m.position",
                (self.space,),
            ):
                row = entries[key]
                if asset in hidden:
                    row["trashed"] += 1
                elif asset in self.lib.items:
                    row["ids"].append(asset)
                else:
                    row["missing"] += 1
        for row in entries.values():
            keys = row["ids"]
            if row["order"] != "manual":
                keys.sort(
                    key=lambda k: (self.lib.items[k]["date"], self.lib.items[k]["name"], k),
                    reverse=row["order"] == "recent",
                )
            if row["cover"] not in keys:
                row["cover"] = keys[0] if keys else ""
        return {"revision": self._revision(db), "albums": list(entries.values())}

    def snapshot(self, g):
        with self.lib.gate, connect(self.lib.db) as db:
            self.check(g)
            db.execute("BEGIN")
            return self._snapshot(db)

    def member_ids(self, key):
        with connect(self.lib.db) as db:
            if not db.execute(
                "SELECT 1 FROM album_nodes WHERE id=? AND space=? AND kind='album'", (key, self.space)
            ).fetchone():
                raise ValueError("当前相簿不存在，请返回精选集")
            return {asset for (asset,) in db.execute("SELECT asset FROM album_members WHERE album=?", (key,))}

    def affected(self, ids):
        """Include album identities and names in the one-use review, so changes invalidate it."""
        if not ids:
            return []
        rows = {}
        with connect(self.lib.db) as db:
            db.execute("BEGIN")
            paths = {
                key: (name, parent)
                for key, name, parent in db.execute(
                    "SELECT id,name,parent FROM album_nodes WHERE space=?", (self.space,)
                )
            }
            if not paths:
                return []
            for i in range(0, len(ids), 300):
                keys = ids[i : i + 300]
                markers = ",".join("?" * len(keys))
                for album, name, asset in db.execute(
                    "SELECT a.id,a.name,m.asset FROM album_members m JOIN album_nodes a ON a.id=m.album "
                    f"WHERE a.space=? AND m.asset IN ({markers})",
                    (self.space, *keys),
                ):
                    rows.setdefault(album, {"id": album, "name": name, "ids": []})["ids"].append(asset)
            for key, row in rows.items():
                parts = []
                while key and key in paths and len(parts) <= len(paths):
                    name, key = paths[key]
                    parts.append(name)
                row["name"] = " / ".join(reversed(parts))
        return [{**rows[k], "ids": sorted(rows[k]["ids"])} for k in sorted(rows)]

    def apply(self, data):
        if not isinstance(data, dict) or not data.get("op"):
            raise ValueError("相簿操作无效")
        with self.lib.gate, connect(self.lib.db) as db:
            self.check(data.get("g"))
            db.execute("BEGIN IMMEDIATE")
            if type(data.get("revision")) is not int or data["revision"] != self._revision(db):
                raise ValueError("相簿刚刚发生了变化，请重新核对")
            space = self.space
            key = data.get("id")
            op = data.get("op")
            nodes = {
                a: (kind, name, parent, order)
                for a, kind, name, parent, order in db.execute(
                    "SELECT id,kind,name,parent,ordering FROM album_nodes WHERE space=?", (space,)
                )
            }
            if op != "create" and (not isinstance(key, str) or key not in nodes):
                raise ValueError("找不到当前相簿或文件夹")
            if op in ("create", "move", "rename"):
                parent = data.get("parent", "") if op != "rename" else nodes[key][2]
                if not isinstance(parent, str) or (
                    parent and (parent not in nodes or nodes[parent][0] != "folder")
                ):
                    raise ValueError("请选择有效的相簿文件夹")
                name, canonical = normalized(data.get("name") if op != "move" else nodes[key][1])
                for other, (_, other_name, other_parent, _) in nodes.items():
                    if (
                        (op == "create" or other != key)
                        and parent == other_parent
                        and normalized(other_name)[1] == canonical
                    ):
                        raise ValueError("这里已有同名相簿或文件夹，请换一个名称")
                if op == "create":
                    kind = data.get("kind")
                    if kind not in ("album", "folder") or (kind == "folder" and data.get("ids")):
                        raise ValueError("相簿类型无效")
                    key = uuid.uuid4().hex
                    db.execute(
                        "INSERT INTO album_nodes(id,space,parent,kind,name,canonical,created) VALUES(?,?,?,?,?,?,?)",
                        (key, space, parent, kind, name, canonical, time.time()),
                    )
                    if "trip" in data:
                        if kind != "album" or data.get("ids"):
                            raise ValueError("只能将一段旅程保存为相簿")
                        members = self.lib.places.for_album(
                            db,
                            space,
                            data["trip"],
                            data.get("tripRevision"),
                            include_transit=data.get("includeTransit") is not False,
                        )
                        db.execute("UPDATE album_nodes SET ordering='manual' WHERE id=?", (key,))
                        db.executemany(
                            "INSERT INTO album_members VALUES(?,?,?)",
                            [(key, asset, i) for i, asset in enumerate(members)],
                        )
                    elif data.get("ids"):
                        self._members(db, key, "add", data)
                else:
                    seen = {key}
                    cursor = parent
                    while cursor:
                        if cursor in seen:
                            raise ValueError("不能把文件夹移入自身或它的子文件夹")
                        seen.add(cursor)
                        cursor = nodes[cursor][2]
                    db.execute(
                        "UPDATE album_nodes SET parent=?,name=?,canonical=? WHERE id=?",
                        (parent, name, canonical, key),
                    )
            elif op == "delete":
                # Dissolving a folder lifts its children one level. Albums and files survive.
                parent = nodes[key][2]
                children = {normalized(n)[1] for _, n, p, _ in nodes.values() if p == key}
                if any(
                    p == parent and other != key and normalized(n)[1] in children
                    for other, (_, n, p, _) in nodes.items()
                ):
                    raise ValueError("上一级有同名相簿或文件夹，请先改名再解散")
                db.execute("DELETE FROM album_nodes WHERE id=?", (key,))
                db.execute("UPDATE album_nodes SET parent=? WHERE parent=? AND space=?", (parent, key, space))
            elif nodes[key][0] != "album":
                raise ValueError("请先选择一本相簿")
            elif op == "sort":
                order = data.get("order")
                if order not in ("recent", "oldest", "manual"):
                    raise ValueError("排列顺序无效")
                db.execute("UPDATE album_nodes SET ordering=? WHERE id=?", (order, key))
            elif op in ("add", "remove", "cover", "reorder"):
                self._members(db, key, op, data)
            else:
                raise ValueError("不支持的相簿操作")
            change_revision(db, space)
            return {**self._snapshot(db), "changed": key}

    def _members(self, db, key, op, data):
        ids = data.get("ids")
        if (
            not isinstance(ids, list)
            or not 0 < len(ids) <= 6000
            or not all(isinstance(k, str) and k in self.lib.items for k in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("请选择当前图库中的 1 至 6,000 项")
        current = [
            k
            for (k,) in db.execute("SELECT asset FROM album_members WHERE album=? ORDER BY position", (key,))
        ]
        if op == "add":
            last = db.execute(
                "SELECT coalesce(max(position),-1) FROM album_members WHERE album=?", (key,)
            ).fetchone()[0]
            db.executemany(
                "INSERT OR IGNORE INTO album_members VALUES(?,?,?)",
                [(key, asset, last + i + 1) for i, asset in enumerate(ids)],
            )
            return
        if not set(ids).issubset(current):
            raise ValueError("相簿成员已变化，请重新选择")
        if op == "remove":
            db.executemany("DELETE FROM album_members WHERE album=? AND asset=?", [(key, k) for k in ids])
            db.executemany("UPDATE album_nodes SET cover='' WHERE id=? AND cover=?", [(key, k) for k in ids])
            return
        if len(ids) != 1:
            raise ValueError("请只选择一项")
        asset = ids[0]
        if op == "cover":
            db.execute("UPDATE album_nodes SET cover=? WHERE id=?", (asset, key))
            return
        if db.execute("SELECT ordering FROM album_nodes WHERE id=?", (key,)).fetchone()[0] != "manual":
            raise ValueError("请先切换到自定顺序")
        target = data.get("target")
        if (
            not isinstance(target, str)
            or target == asset
            or target not in current
            or target not in self.lib.items
        ):
            raise ValueError("请将照片拖到同一相簿中的其他照片")
        index = current.index(target)
        current.remove(asset)
        current.insert(index, asset)
        db.executemany(
            "UPDATE album_members SET position=? WHERE album=? AND asset=?",
            [(pos, key, k) for pos, k in enumerate(current)],
        )

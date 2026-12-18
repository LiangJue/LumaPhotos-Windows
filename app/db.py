"""Short transactional connections shared by the local catalog and albums."""

import contextlib
import sqlite3


@contextlib.contextmanager
def connect(path):
    con = sqlite3.connect(path, timeout=12)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        with con:
            yield con
    finally:
        con.close()

"""The 0.5.5 and 0.5.6 atlases must draw identical geometry at every zoom."""

import gzip
import hashlib
import struct
from contextlib import closing

from app.atlas import atlas_db, expand_tile
from scripts.build_atlas import compact_tile


def test_public_tile_payloads_match_baseline():
    expected = "5f8cc9dbd67900105e57de6081fd4e545ccd90992f160fe1f9f2ceb5586b2175"
    checksum = hashlib.sha256()
    with closing(atlas_db()) as db:
        assert db.execute("SELECT count(*) FROM tiles").fetchone()[0] == 11328
        for z, x, y, data in db.execute("SELECT z,x,y,data FROM tiles ORDER BY z,x,y"):
            raw = gzip.decompress(expand_tile(data))
            checksum.update(struct.pack("<BBBI", z, x, y, len(raw)))
            checksum.update(raw)
    assert checksum.hexdigest() == expected


def test_tile_offsets_reset_for_every_path_and_accept_legacy_gzip():
    raw = b"[[1,[[400,500,-12,0,16000,1800],[8,20,11,6]]],[2,[[3,1,2,4]]]]"
    old = gzip.compress(raw)
    assert expand_tile(old) == old
    assert gzip.decompress(expand_tile(compact_tile(raw))) == raw
    assert (
        gzip.decompress(
            expand_tile(
                b"D1" + gzip.compress(b"[[1,[[400,500,-412,-500,16012,1800],[8,20,3,-14]]],[2,[[3,1,-1,3]]]]")
            )
        )
        == raw
    )

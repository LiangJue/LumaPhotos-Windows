"""Coordinate structure for future local places. Fixtures use made-up values."""

import piexif
import pytest
from PIL import Image

from app.location import capture_location
from app.media import details
from tests.test_photos import scan


def test_capture_location_precedence_and_signed_dms():
    photo = {"date": "2025-12-31T23:59:59", "dated": True, "dateFrom": "拍摄时间"}
    gps = {1: b"S", 2: (23, 15, 0), 3: "W", 4: (78, 30, 0)}
    result = capture_location(photo, gps, "+02.0+013.0/")
    assert result == {"latitude": -23.25, "longitude": -78.5, "via": "photo", "capturedAt": photo["date"]}


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {1: "N", 2: (68, 4, 2)},
        {1: "", 2: (50, 0, 0), 3: "E", 4: (86, 0, 0)},
        {1: "N", 2: (91, 0, 0), 3: "E", 4: (86, 0, 0)},
        {1: "S", 2: (44, 60, 0), 3: "E", 4: (86, 0, 0)},
        {1: "N", 2: (float("nan"), 0, 0), 3: "W", 4: (9, 0, 0)},
    ],
)
def test_incomplete_or_invalid_gps_uses_verified_movie_only(bad):
    a = {"date": "2026-01-01T00:00:10", "dated": True, "dateFrom": "文件名"}
    assert capture_location(a, bad, "+91.0-181.0/") is None
    point = capture_location(a, bad, "+24.123456-030.500000+036.5/")
    assert point == {"latitude": 24.123456, "longitude": -30.5, "via": "movie", "capturedAt": None}


def test_unified_info_reads_photo_location_only_on_demand(tmp_path):
    file = tmp_path / "旅程.JPG"
    exif = {
        "GPS": {1: b"N", 2: ((40, 1), (12, 1), (0, 1)), 3: b"E", 4: ((112, 1), (3, 1), (0, 1))},
        "Exif": {36867: b"2025:12:31 12:13:14"},
    }
    Image.new("RGB", (320, 200)).save(file, exif=piexif.dump(exif))
    item = scan(tmp_path)[0]
    assert "gps" not in item and "location" not in item
    detail = details(item)
    assert detail["location"]["latitude"] == 40.2
    assert detail["location"]["longitude"] == 112.05
    assert detail["location"]["capturedAt"] == "2025-12-31T12:13:14"

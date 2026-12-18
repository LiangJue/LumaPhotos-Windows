"""Prepare clean-room practice inputs from Luma's own screenshots and redistributable demo footage."""

import shutil
import sys
from pathlib import Path

from app.exporter import save_photo
from app.media import frame_image


def prepare(screens: Path):
    target = Path("practice")
    target.mkdir(exist_ok=True)
    for shot, stamp in [
        ("01-home", "2024-11-15"),
        ("02-gallery", "2025-04-23"),
        ("05-edit", "2025-04-29"),
        ("07-color", "2025-06-20"),
        ("08-styles", "2025-06-22"),
        ("09-crop", "2025-07-25"),
        ("13-collections", "2025-09-01"),
        ("14-filters", "2025-09-10"),
    ]:
        shutil.copyfile(screens / (shot + ".png"), target / f"截屏 {stamp} 18.02.50.png")
    for film, name, date, frames in [
        ("花开", "花开时分", "2025-07-16T11:58:", [14, 29, 43, 57, 69]),
        ("南极光", "极光", "2025-03-06T19:48:", [15, 24, 39, 52]),
        ("入夜", "夜幕", "2024-10-04T22:13:", [55, 58, 60]),
    ]:
        for i, f in enumerate(frames):
            im = frame_image(Path("demo") / (film + ".MOV"), f, 1140)
            item = {"_file": {"still": False}, "dated": True, "date": date + str(20 + i)}
            save_photo(im, target / (name + "_" + str(i + 1) + ".JPG"), item)
    for stem in ("午后的咖啡", "发射"):
        p = Path("demo") / (stem + ".JPG")
        shutil.copyfile(p, target / p.name)
        shutil.copyfile(p, target / (stem + " - 副本.JPG"))
    for name in ("花开.HEIC", "花开.MOV"):
        shutil.copyfile(Path("demo") / name, target / name)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))

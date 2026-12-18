"""Build the bundled offline demo library from redistributable public examples (credits in guide)."""

import uuid
from pathlib import Path

from app.exporter import save_photo
from app.media import frame_image, run, still_image
from app.metadata import entry, extract, join_files
from app.quicktime import add_still_time

root = Path("demo")
root.mkdir(exist_ok=True)
ui = Path("ui/pictures")
ui.mkdir(exist_ok=True)
work = Path("work")


def sample(name, src, day, offset=0, key=None, art=None):
    stem = root / name
    when = f"2026-{day}:00"
    a = {"_file": {"still": False}, "dated": True, "date": when}
    if key is not None:
        cid = str(uuid.uuid5(uuid.NAMESPACE_URL, "luma-demo/" + name)).upper()
        mov = stem.with_suffix(".MOV")
        run(
            [
                "-ss",
                str(offset),
                "-i",
                work / src,
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-t",
                "3.2",
                "-map_metadata",
                "-1",
                "-vf",
                ("crop=1680:944:0:100,scale=1280:720," if "aurora" in src else "") + "fps=30,format=yuv420p",
                "-c:a",
                "aac",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-bf",
                "0",
                "-crf",
                "17",
                "-movflags",
                "use_metadata_tags",
                "-metadata",
                "com.apple.quicktime.content.identifier=" + cid,
                "-metadata",
                "com.apple.quicktime.creationdate=" + when,
                "-movie_timescale",
                "60000",
                mov,
            ]
        )
        add_still_time(mov, key / 30)
        im = frame_image(mov, key)
        save_photo(im, stem.with_suffix(".HEIC"), a, cid)
    else:
        im = still_image(work / src)
        save_photo(im, stem.with_suffix(".JPG"), a)
    if art:
        im.thumbnail((720, 640))
        im.save(ui / (art + ".jpg"), "JPEG", quality=91)


sample("花开", "flower.mp4", "06-12T16:28", 1.03, 56, "flower")
sample("切尔西", "chelsea.png", "06-12T14:35", art="cat")
sample("午后的咖啡", "coffee.png", "06-12T13:46")
sample("南极光", "aurora.webm", "05-09T19:26", 5, 49, "aurora")
sample("发射", "rocket.jpg", "05-09T16:12", art="rocket")
sample("深空", "hubble_deep_field.jpg", "05-09T15:01", art="stars")
sample("宇航员", "astronaut.png", "05-09T12:05")
sample("入夜", "aurora.webm", "05-09T10:20", 38, 59)
print(
    [
        (a["name"], a["status"])
        for a in join_files([entry(f, f.stat(), extract(f, f.stat())) for f in root.iterdir()], root)
    ]
)

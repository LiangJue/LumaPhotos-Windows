"""Public city-centre fixtures. No input from a user's media or location history."""

from datetime import datetime, timedelta

from .place_samples import fixture

# Representative public landmarks and towns, not a track.
LOCATIONS = {
    "base": (31.22, 121.43),
    "coast": (36.07, 120.38),
    "harbour": (36.115, 120.53722),
    "station": (36.35778, 120.14278),
    "rail": (36.81667, 117.81667),
    "north": (28.20, 112.97),
    "south": (18.26, 109.50),
    "island": (18.79931, 110.3841),
    "inland": (22.55432, 114.12018),
    "hk": (22.302, 114.181),
    "mo": (22.193, 113.543),
    "river": (23.13, 113.26),
    "airport": (35.052918, 118.411828),
    "runway": (35.55, 116.83),
    "temple": (35.03194, 135.74805),
    "temple2": (34.686, 135.526),
    "air1": (35.50, 112.83),
    "air2": (33.6775, 109.12333),
    "chongqing": (29.56692, 106.59304),
    "chengdu": (30.66, 104.07),
}


def scenes():
    # The last photo in each group predates the next return home.
    return [
        (
            "southbay",
            [
                ("inland", 0),
                ("inland", 3),
                ("inland", 6),
                ("hk", 9),
                ("hk", 13),
                ("hk", 28),
                ("mo", 32),
                ("mo", 37),
                ("mo", 49),
                ("river", 52),
                ("river", 55),
                ("river", 59),
            ],
        ),
        (
            "separate",
            [
                ("north", 0),
                ("north", 2),
                ("north", 5),
                ("island", 9),
                ("island", 14),
                ("south", 19),
                ("south", 30),
                ("coast", 34),
                ("coast", 40),
                ("coast", 55),
            ],
        ),
        (
            "flight",
            [
                ("air1", 0),
                ("air1", 0.02),
                ("air2", 0.54),
                ("chongqing", 2),
                ("chongqing", 6),
                ("chongqing", 20),
                ("chengdu", 24),
                ("chengdu", 31),
                ("chengdu", 42),
            ],
        ),
        (
            "connection",
            [
                ("runway", 0),
                ("runway", 0.15),
                *[("airport", 2 + i * 0.012) for i in range(12)],
                *[("airport", 9.6 + i * 0.02) for i in range(8)],
                ("temple", 13),
                ("temple", 17),
                ("temple", 26),
                ("temple2", 30),
                ("temple2", 33),
                ("temple2", 37),
            ],
        ),
        (
            "shore",
            [
                ("station", 0),
                ("coast", 1.4),
                ("coast", 5),
                ("harbour", 8),
                ("coast", 26),
                ("coast", 27),
                ("rail", 28.5),
            ],
        ),
    ]


def prepare(folder):
    folder.mkdir()
    start = datetime(2024, 2, 1, 8)
    for day in range(28):
        fixture(
            folder / f"base{day}.jpg",
            (start + timedelta(days=day * 4)).strftime("%Y:%m:%d %H:%M:%S"),
            LOCATIONS["base"],
        )
    covers = ["入夜.HEIC", "午后的咖啡.JPG", "切尔西.JPG", "花开.HEIC", "南极光.HEIC", "发射.JPG", "深空.JPG"]
    for i, (name, sequence) in enumerate(scenes()):
        t = start + timedelta(days=130 + i * 12)
        for j, (place, hour) in enumerate(sequence):
            sample = covers[(j + i * 3) % len(covers)]
            if name == "connection" and place == "airport":
                sample = "发射.JPG"
            fixture(
                folder / f"{name}{j}.jpg",
                (t + timedelta(hours=hour)).strftime("%Y:%m:%d %H:%M:%S"),
                LOCATIONS[place],
                sample,
            )
        fixture(
            folder / f"back{i}.jpg", (t + timedelta(days=4)).strftime("%Y:%m:%d %H:%M:%S"), LOCATIONS["base"]
        )
    return folder

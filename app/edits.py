"""Edits are a portable recipe on the PC. Coordinates refer to the rotated visible frame."""

from PIL import Image, ImageFilter, ImageOps

PARAMS = ("exposure", "brightness", "highlights", "shadows", "contrast", "saturation", "warmth", "tint")
STYLES = ("original", "vivid", "amber", "cool", "cinema", "noir")
DEFAULT = {
    **dict.fromkeys(PARAMS, 0),
    "style": "original",
    "flip": False,
    "turn": 0,
    "crop": [0, 0, 1, 1],
    "start": 0,
    "end": None,
    "key": None,
    "muted": False,
}


def check_recipe(data, frames=0):
    r = DEFAULT.copy()
    if not isinstance(data, dict):
        raise ValueError("编辑数据有误")  # noqa: TRY004 - the API maps invalid recipes to HTTP 400.
    for k in PARAMS:
        v = data.get(k, 0)
        if type(v) not in (int, float) or not -100 <= v <= 100:
            raise ValueError("无效的调整参数")
        r[k] = round(v)
    for k in ["flip", "muted"]:
        if type(data.get(k, False)) is not bool:
            raise ValueError("开关值错误")
        r[k] = data.get(k, False)
    if data.get("style", "original") not in STYLES:
        raise ValueError("风格不可用")
    r["style"] = data.get("style", "original")
    turn = data.get("turn", 0)
    if type(turn) != int or turn not in range(4):
        raise ValueError("旋转角度错误")
    r["turn"] = turn
    crop = data.get("crop", r["crop"])
    if (
        not isinstance(crop, list)
        or len(crop) != 4
        or not all(type(x) in (int, float) and 0 <= x <= 1.000001 for x in crop)
    ):
        raise ValueError("裁剪范围无效")
    x, y, w, h = crop
    if w < 0.04 or h < 0.04 or x + w > 1.00001 or y + h > 1.00001:
        raise ValueError("裁剪范围超出画面")
    r["crop"] = crop
    if frames:
        a = data.get("start", 0)
        b = data.get("end")
        k = data.get("key")
        if b is None:
            b = frames - 1
        if type(a) != int or type(b) != int or not 0 <= a <= b < frames or (frames >= 3 and b - a < 2):
            raise ValueError("请保留至少三帧画面")
        if k is not None and (type(k) != int or k < a or k > b):
            raise ValueError("封面需要在修剪范围内")
        r.update(start=a, end=b if b < frames - 1 else None, key=k)
    return r


def color(r):
    # Match the sRGB curves in ui/model.ts and share a trilinear LUT between still and movie.
    c, e, b, s, h, v, w, t = [
        r[k] / 100
        for k in (
            "contrast",
            "exposure",
            "brightness",
            "shadows",
            "highlights",
            "saturation",
            "warmth",
            "tint",
        )
    ]
    c0, v0, w0, b0 = {
        "original": (0, 0, 0, 0),
        "vivid": (0.22, 0.32, 0.04, 0.02),
        "amber": (0.10, 0.08, 0.46, 0.04),
        "cool": (0.16, 0.04, -0.44, 0.01),
        "cinema": (0.32, -0.28, -0.16, -0.02),
        "noir": (0.37, -2, 0, 0),
    }[r["style"]]
    return (
        1 + (c + c0) * 0.69,
        2 ** (e * 1.65),
        b * 0.32 + b0,
        s * 0.52,
        h * 0.52,
        max(0, 1 + v + v0),
        w + w0,
        t,
    )


def luttables(r):
    c, e, b, s, h, sat, w, t = color(r)
    temps = (0.11 * w + 0.035 * t, -0.08 * t, -0.13 * w + 0.025 * t)
    curves = []
    for temp in temps:
        line = []
        for i in range(33):
            x = i / 32
            curve = ((x * e - 0.5) * c + 0.5) + b + (1 - x) ** 2 * s + x * x * h + temp
            line.append(min(1, max(0, curve)))
        curves.append(line)
    return curves, sat


def needs_color(r):
    return any(r[k] for k in PARAMS) or r["style"] != "original"


def colors(r):
    (rr, gg, bb), sat = luttables(r)
    for b in bb:
        for g in gg:
            for red in rr:
                l = 0.2126 * red + 0.7152 * g + 0.0722 * b
                yield tuple(max(0, min(1, l + (k - l) * sat)) for k in (red, g, b))


def make_lut(r, path):
    with open(path, "w", encoding="ascii") as f:
        f.write("LUT_3D_SIZE 33\n")
        f.writelines("{:.7f} {:.7f} {:.7f}\n".format(*c) for c in colors(r))


def adjust(im, r):
    if r["turn"]:
        im = im.transpose(
            (None, Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_180, Image.Transpose.ROTATE_90)[
                r["turn"]
            ]
        )
    if r["flip"]:
        im = ImageOps.mirror(im)
    x, y, w, h = r["crop"]
    if w < 1 or h < 1:
        left, top = round(x * im.width), round(y * im.height)
        im = im.crop(
            (left, top, max(left + 1, round((x + w) * im.width)), max(top + 1, round((y + h) * im.height)))
        )
    if needs_color(r):
        lut = ImageFilter.Color3DLUT(33, list(colors(r)))
        im = im.filter(lut)
    return im


def video_filters(r, folder):
    out = [[], ["transpose=clock"], ["hflip", "vflip"], ["transpose=cclock"]][r["turn"]]
    if r["flip"]:
        out.append("hflip")
    x, y, w, h = r["crop"]
    if w < 1 or h < 1:
        out.append(f"crop=w='max(2,trunc(iw*{w}/2)*2)':h='max(2,trunc(ih*{h}/2)*2)':x=iw*{x}:y=ih*{y}")
    if needs_color(r):
        make_lut(r, folder / "grade.cube")
        out += ["format=gbrp", "lut3d=file=grade.cube:interp=trilinear"]
    return out + ["scale=trunc(iw/2)*2:trunc(ih/2)*2:out_range=tv", "setsar=1", "format=yuv420p"]

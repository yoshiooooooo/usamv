"""Image preparation with Pillow: EXIF rotation, alpha, HEIC, 1920x1080 framing."""
from PIL import Image, ImageOps, ImageFilter, ImageDraw, ImageFont, ImageEnhance

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover
    pass

Image.MAX_IMAGE_PIXELS = 200_000_000
W, H = 1920, 1080


def open_rgb(path):
    im = Image.open(path)
    im.seek(0)
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (0, 0, 0, 255))
        bg.alpha_composite(im)
        im = bg
    return im.convert("RGB")


def frame_1080(im):
    """Fit inside 1920x1080; fill the rest with a blurred, darkened copy."""
    fg = ImageOps.contain(im, (W, H), Image.LANCZOS)
    if fg.size == (W, H):
        return fg
    bg = ImageOps.fit(im, (W // 8, H // 8), Image.BILINEAR)
    bg = bg.filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BILINEAR)
    bg = ImageEnhance.Brightness(bg).enhance(0.45)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    return bg


def prepare_image(src, norm_png, thumb_jpg, view_jpg):
    im = open_rgb(src)
    w, h = im.size
    framed = frame_1080(im)
    framed.save(norm_png, optimize=False, compress_level=3)
    framed.save(view_jpg, quality=85)
    ImageOps.contain(im, (640, 640), Image.LANCZOS).save(thumb_jpg, quality=82)
    return w, h


def thumb_from_frame(src_jpg, thumb_jpg):
    im = Image.open(src_jpg).convert("RGB")
    ImageOps.contain(im, (640, 640), Image.LANCZOS).save(thumb_jpg, quality=82)
    return im.size


def _font(size, bold=False):
    for p in (f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf",):
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def make_slate(out_png, thumb_jpg, view_jpg, title="Ecrane campus", sub="USAMV"):
    """Default screen: calm dark gradient with the panel's TV mark."""
    im = Image.new("RGB", (W, H))
    px = im.load()
    for y in range(0, H, 4):
        for x in range(0, W, 4):
            dx, dy = (x - W * 0.3) / W, (y - H * 0.2) / H
            g = max(0.0, 1.0 - (dx * dx + dy * dy) ** 0.5 * 1.4)
            c = (int(8 + 18 * g), int(12 + 30 * g), int(22 + 52 * g))
            for yy in range(y, min(y + 4, H)):
                for xx in range(x, min(x + 4, W)):
                    px[xx, yy] = c
    d = ImageDraw.Draw(im)
    cx, cy = W // 2, H // 2 - 60
    # TV mark (same geometry as the panel's brand icon, scaled)
    s = 6
    d.rounded_rectangle([cx - 9.5 * s, cy - 7.5 * s, cx + 9.5 * s, cy + 5.5 * s], radius=3 * s,
                        outline=(235, 240, 250), width=s)
    d.line([cx - 4 * s, cy + 9 * s, cx + 4 * s, cy + 9 * s], fill=(235, 240, 250), width=s)
    d.line([cx, cy + 5.5 * s, cx, cy + 9 * s], fill=(235, 240, 250), width=s)
    f1, f2 = _font(64, True), _font(30)
    d.text((cx, cy + 130), title, font=f1, fill=(240, 244, 250), anchor="mm")
    d.text((cx, cy + 195), sub, font=f2, fill=(150, 165, 185), anchor="mm")
    im.save(out_png, compress_level=3)
    im.save(view_jpg, quality=85)
    ImageOps.contain(im, (640, 640)).save(thumb_jpg, quality=82)


def make_id_image(out_png, thumb_jpg, view_jpg, name, sub=""):
    """Identification screen: white device name, centred, on black (1920x1080)."""
    im = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    size = 300
    while size > 60:
        f = _font(size, True)
        l, t, r, b = d.textbbox((0, 0), name, font=f)
        if r - l <= W - 200 and b - t <= H * 0.45:
            break
        size -= 10
    d.text((W // 2, H // 2 - (40 if sub else 0)), name, font=f, fill=(255, 255, 255), anchor="mm")
    if sub:
        d.text((W // 2, H // 2 + size * 0.55 + 40), sub, font=_font(56), fill=(150, 150, 150), anchor="mm")
    im.save(out_png, compress_level=3)
    im.save(view_jpg, quality=88)
    ImageOps.contain(im, (640, 640)).save(thumb_jpg, quality=85)

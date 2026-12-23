#!/usr/bin/env python3
"""Generate the synthetic test library (no private photos).

    30-testdata.py <target-dir> [--count 240] [--seed 1] [--portraits DIR]

Layout: <target>/YYYY/MM/IMG_nnnn.jpg with EXIF date, camera and (partly) GPS,
a few PNG and MP4 files, a few pre-existing XMP sidecars, and - if --portraits points
to a directory with freely licensed portrait photos - several variants of each portrait
so that face recognition has something to cluster. Deterministic for a given seed.
"""
import argparse, datetime, os, random, subprocess, sys
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

CAMS = [("LabCam", "Model A"), ("LabCam", "Model B"), ("Synthetica", "S-100")]


def exif_bytes(img, when, cam, gps=None):
    ex = img.getexif()
    ex[271], ex[272] = cam
    ex[306] = when.strftime("%Y:%m:%d %H:%M:%S")
    ifd = ex.get_ifd(0x8769)
    ifd[36867] = ifd[36868] = ex[306]
    if gps:
        lat, lon = gps
        g = ex.get_ifd(0x8825)
        def dms(v):
            v = abs(v); d = int(v); m = int((v - d) * 60); s = round(((v - d) * 60 - m) * 60, 2)
            return (d, m, s)
        g[1] = "N" if lat >= 0 else "S"; g[2] = dms(lat)
        g[3] = "E" if lon >= 0 else "W"; g[4] = dms(lon)
    return ex.tobytes()


def picture(rnd, label, size=(1600, 1200)):
    w, h = size
    base = Image.new("RGB", (64, 48))
    base.putdata([(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(64 * 48)])
    img = base.resize(size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(6))
    d = ImageDraw.Draw(img)
    for _ in range(rnd.randrange(3, 9)):
        x, y = rnd.randrange(w), rnd.randrange(h); r = rnd.randrange(40, 300)
        col = tuple(rnd.randrange(256) for _ in range(3))
        (d.ellipse if rnd.random() < .5 else d.rectangle)([x - r, y - r, x + r, y + r], fill=col)
    d.text((40, 40), label, fill=(255, 255, 255), font_size=64, stroke_width=3, stroke_fill=(0, 0, 0))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target"); ap.add_argument("--count", type=int, default=240)
    ap.add_argument("--seed", type=int, default=1); ap.add_argument("--portraits")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    start = datetime.datetime(2022, 1, 5, 9, 0, 0)
    n = 0

    def place(when, name):
        d = os.path.join(a.target, "%04d" % when.year, "%02d" % when.month)
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, name)

    def stamp(path, when):
        t = when.timestamp(); os.utime(path, (t, t))

    for i in range(1, a.count + 1):
        when = start + datetime.timedelta(days=i * 4, minutes=rnd.randrange(600))
        cam = CAMS[i % len(CAMS)]
        gps = (rnd.uniform(47, 54), rnd.uniform(6, 14)) if i % 3 == 0 else None
        img = picture(rnd, "IMG_%04d" % i)
        p = place(when, "IMG_%04d.jpg" % i)
        img.save(p, "JPEG", quality=88, exif=exif_bytes(img, when, cam, gps)); stamp(p, when); n += 1
        if i % 40 == 0:                                   # pre-existing sidecar from the "old" workflow
            with open(p + ".xmp", "w") as f:
                f.write('<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">'
                        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
                        'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:description><rdf:Alt><rdf:li xml:lang="x-default">'
                        'pre-existing sidecar %d</rdf:li></rdf:Alt></dc:description></rdf:Description></rdf:RDF></x:xmpmeta>'
                        '<?xpacket end="w"?>' % i)
            stamp(p + ".xmp", when); n += 1
        if i % 60 == 0:                                   # a PNG screenshot-like file without EXIF
            p = place(when, "SCREEN_%04d.png" % i); picture(rnd, "PNG %d" % i, (1280, 720)).save(p); stamp(p, when); n += 1
        if i % 80 == 0:                                   # a short video
            p = place(when, "VID_%04d.mp4" % i)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25",
                            "-f", "lavfi", "-i", "sine=frequency=%d" % (300 + i), "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-metadata", "creation_time=" + when.strftime("%Y-%m-%dT%H:%M:%SZ"), p], check=True)
            stamp(p, when); n += 1

    if a.portraits and os.path.isdir(a.portraits):
        when = datetime.datetime(2025, 6, 1, 12, 0, 0)
        for pi, name in enumerate(sorted(os.listdir(a.portraits)), 1):
            try:
                src = Image.open(os.path.join(a.portraits, name)).convert("RGB")
            except OSError:
                continue
            src.thumbnail((1600, 1600))
            variants = [src, ImageOps.mirror(src), ImageEnhance.Brightness(src).enhance(1.15),
                        ImageEnhance.Contrast(src).enhance(0.9), src.crop((0, 0, int(src.width * .92), int(src.height * .92))),
                        ImageEnhance.Color(src).enhance(0.6)]
            for vi, v in enumerate(variants, 1):
                when += datetime.timedelta(hours=7)
                p = place(when, "PORTRAIT_%02d_%d.jpg" % (pi, vi))
                v.save(p, "JPEG", quality=90, exif=exif_bytes(v, when, CAMS[0])); stamp(p, when); n += 1
    print("generated %d files below %s" % (n, a.target))


if __name__ == "__main__":
    sys.exit(main())

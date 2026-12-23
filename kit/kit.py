# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["faster-whisper==1.2.1", "imageio-ffmpeg==0.6.0", "pillow>=11,<13", "numpy>=1.26,<3"]
# ///
"""Video kit for the class. Run with:  uv run kit/kit.py <command>
  check                       test that this laptop is ready (downloads the speech model the first time)
  start  "video/x.mov"        listen to the video, write work/x/edit.json + transcript.txt
  storyboard work/x/edit.json still pictures of the edit, with the app-button areas in red
  frame  work/x/edit.json 12.5  one full-size picture at 12.5 s of the finished video
  render work/x/edit.json     make the finished video in siap/
  verify "siap/x v1.mp4"      listen to the finished video again and report length, loudness, last words
"""
import json, logging, math, os, re, subprocess, sys, tempfile, time
from pathlib import Path
import numpy as np
import imageio_ffmpeg
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

for s in (sys.stdout, sys.stderr):
    try: s.reconfigure(encoding="utf-8")          # Windows consoles are not UTF-8 by default
    except Exception: pass
os.environ.setdefault("CT2_VERBOSE", "-1"); os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")   # harmless notes that worry beginners
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "kit" / "fonts"
FF = imageio_ffmpeg.get_ffmpeg_exe()
W, H, FPS, SR = 1080, 1920, 30, 48000
SAFE = (70, 250, 920, 1400)                        # left, top, right, bottom: clear of TikTok / Reels buttons
STYLES = {
    "bold":    dict(font="Poppins-Black.ttf", size=64, box=False, title="Poppins-Black.ttf", tsize=84),
    "clean":   dict(font="Inter.ttf", size=60, box=False, title="Poppins-Black.ttf", tsize=84),
    "elegant": dict(font="InstrumentSerif-Regular.ttf", size=68, box=True, title="InstrumentSerif-Regular.ttf", tsize=112),
    "cute":    dict(font="Baloo2-ExtraBold.ttf", size=68, box=False, title="Baloo2-ExtraBold.ttf", tsize=92),
}


def die(msg): print("PROBLEM: " + msg); sys.exit(1)

def ff(*a, inp=None):
    r = subprocess.run([FF, "-hide_banner", "-nostdin" if inp is None else "-y", "-y", *map(str, a)], input=inp, capture_output=True)
    if r.returncode: die("ffmpeg failed:\n" + r.stderr.decode("utf-8", "replace")[-1500:])
    return r.stdout

def info(path):
    """Length, size and HDR flag, read from ffmpeg's own text (no ffprobe in the bundled copy)."""
    t = subprocess.run([FF, "-hide_banner", "-i", str(path)], capture_output=True).stderr.decode("utf-8", "replace")
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", t)
    v = next((l for l in t.splitlines() if "Video:" in l and "attached pic" not in l), "")
    if not d or not v: die(f"cannot read {path} as a video")
    if "Audio:" not in t: die(f"{path} has no sound")
    return dict(dur=int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]), hdr="arib-std-b67" in v or "smpte2084" in v, line=v.strip())

def load_audio(path, sr=SR):
    raw = ff("-i", path, "-vn", "-ac", 1, "-ar", sr, "-f", "f32le", "-")
    return np.frombuffer(raw, np.float32)

# ---------- listening ----------
def model(name):
    from faster_whisper import WhisperModel
    return WhisperModel(name, device="cpu", compute_type="int8")

def listen(path, name, lang):
    segs, _ = model(name).transcribe(load_audio(path, 16000), language=lang, word_timestamps=True, beam_size=5,
                                     condition_on_previous_text=False, vad_filter=True)
    out = []
    for s in segs:
        for w in s.words or []:
            if not w.word.strip(): continue
            if out and not w.word.startswith(" ") and w.start - out[-1][1] < .3: out[-1][1] = round(w.end, 2); out[-1][2] += w.word.strip()   # "mana" + "-mana"
            else: out.append([round(w.start, 2), round(w.end, 2), w.word.strip()])
    return out

def speech(audio, sr=SR, min_gap=0.18, before=0.07, after=0.10):
    """Parts with sound. The quiet level is set from this recording, so a noisy room still works."""
    n = sr // 100
    a = audio[: len(audio) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt((a ** 2).mean(1)) + 1e-7)
    loud, floor = np.percentile(db, 90), np.percentile(db, 5)
    on = db > min(max(loud - 24, floor + 6), loud - 10)
    runs, i = [], 0
    while i < len(on):
        if on[i]:
            j = i
            while j < len(on) and on[j]: j += 1
            runs.append([i / 100, j / 100]); i = j
        else: i += 1
    out = []
    for s, e in runs:
        if out and s - out[-1][1] < min_gap: out[-1][1] = e
        else: out.append([s, e])
    end = len(audio) / sr
    out = [[max(0, s - before), min(end, e + after)] for s, e in out if e - s >= 0.05]
    res = []
    for s, e in out:
        if res and s <= res[-1][1]: res[-1][1] = e
        else: res.append([s, e])
    return [[round(s, 2), round(e, 2)] for s, e in res]

def chunks(words):
    caps, cur = [], []
    def flush():
        if cur: caps.append(dict(s=cur[0][0], e=cur[-1][1], text=" ".join(w[2] for w in cur).strip(" ,.")))
        cur.clear()
    for w in words:
        if cur and (w[0] - cur[-1][1] > 0.3 or len(cur) >= 4 or len(" ".join(x[2] for x in cur)) + len(w[2]) > 22): flush()
        cur.append(w)
        if w[2][-1] in ".,?!": flush()
    flush()
    out = []
    for c in caps:                                                                            # no lonely last word
        if out and " " not in c["text"] and c["s"] - out[-1]["e"] < .05 and len(out[-1]["text"] + c["text"]) < 30 and out[-1]["text"][-1] not in "?!":
            out[-1]["e"] = c["e"]; out[-1]["text"] += " " + c["text"]
        else: out.append(c)
    return out

def cmd_start(a):
    src = Path(a[0]).resolve()
    if not src.exists(): die(f"no file at {src}")
    name = opt(a, "--model", "large-v3-turbo"); lang = opt(a, "--lang", "ms")
    d = ROOT / "work" / src.stem; d.mkdir(parents=True, exist_ok=True)
    if (d / "edit.json").exists() and "--again" not in a: die(f"{d / 'edit.json'} already exists. Edit that file, or add --again to start over.")
    i = info(src); t0 = time.time()
    print(f"Listening to {src.name} ({i['dur']:.0f} s long)...", flush=True)
    words = listen(src, name, lang)
    if not words: die("no speech found in this video")
    keep = speech(load_audio(src))
    keep = [k for k in keep if any(w[0] < k[1] + .15 and w[1] > k[0] - .15 for w in words)]   # drops knocks and breaths with no words
    edit = dict(source=src.relative_to(ROOT).as_posix() if src.is_relative_to(ROOT) else str(src), flip=False, speed=1.1, light=0.0, style="clean", color="#2F7FD3", caption_y=1190,
                drop=[], titles=[], captions=chunks(words), stickers=[], keep=keep)
    save(d / "edit.json", edit)
    lines, cur = [], []
    for w in words:
        if cur and w[0] - cur[-1][1] > 0.45:
            lines.append(cur); cur = []
        cur.append(w)
    lines.append(cur)
    txt = "\n".join(f"[{l[0][0]:7.2f} - {l[-1][1]:7.2f}]  " + " ".join(w[2] for w in l) for l in lines)
    (d / "transcript.txt").write_text(txt, encoding="utf-8")
    (d / "words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    look = [d / "look.jpg"]
    ff("-i", src, "-vf", base_vf(dict(flip=False, light=0), i) + f",select='isnan(prev_selected_t)+gte(t-prev_selected_t,{max(i['dur'] / 6, .5):.2f})',scale=360:-2,tile=6x1", "-frames:v", 1, "-vsync", 0, look[0])
    print(txt); print(f"\nDone in {time.time() - t0:.0f} s. Pauses removed: {i['dur'] - sum(e - s for s, e in keep):.1f} s of {i['dur']:.1f} s")
    print(f"Edit file: {d / 'edit.json'}\nPicture:   {look[0]}")

# ---------- the edit ----------
def save(p, e):
    """One caption per line, so the file is easy to read and change."""
    out = []
    for k, v in e.items():
        if isinstance(v, list) and v:
            out.append(f'  "{k}": [\n' + ",\n".join("    " + json.dumps(x, ensure_ascii=False) for x in v) + "\n  ]")
        else: out.append(f'  "{k}": ' + json.dumps(v, ensure_ascii=False))
    Path(p).write_text("{\n" + ",\n".join(out) + "\n}\n", encoding="utf-8")

def load(p):
    try: e = json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError: die(f"no file at {p}")
    except json.JSONDecodeError as x: die(f"{p} is not valid JSON, line {x.lineno}: {x.msg}")
    if e["style"] not in STYLES: die(f"style must be one of {', '.join(STYLES)}")
    if not 0.8 <= e["speed"] <= 1.5: die("speed must be between 0.8 and 1.5")
    if not Path(e["source"]).is_absolute(): e["source"] = str(ROOT / e["source"])
    if not Path(e["source"]).exists(): die(f"the raw video moved: {e['source']}")
    return e

def segments(e):
    """Kept parts minus the dropped takes, on whole frames. A drop edge moves to the nearest pause so no word is cut in half."""
    keep = [list(k) for k in e["keep"]]
    edges = [x for k in keep for x in k]
    for d in e["drop"]:
        s, t = (min(edges, key=lambda x: abs(x - v)) if min(abs(x - v) for x in edges) < .3 else v for v in d[:2])
        new = []
        for a, b in keep:
            if t <= a or s >= b: new.append([a, b]); continue
            if s > a: new.append([a, s])
            if t < b: new.append([t, b])
        keep = new
    seg = [(round(a * FPS), round(b * FPS)) for a, b in keep]
    seg = [(a, b) for a, b in seg if b - a >= 3]
    if not seg: die("nothing is left after the cuts")
    return seg

def mapper(seg, speed):
    """Source seconds -> finished-video seconds. None when that moment was cut."""
    def f(t, snap=0):
        n, acc = t * FPS, 0
        for a, b in seg:
            if n < a: return acc / FPS / speed if snap else None
            if n <= b: return (acc + n - a) / FPS / speed
            acc += b - a
        return acc / FPS / speed if snap else None
    return f, sum(b - a for a, b in seg) / FPS / speed

def timeline(e):
    seg = segments(e); f, dur = mapper(seg, e["speed"])
    def place(x):
        s, t = f(x["s"], 1), f(x["e"], 1)
        return None if t - s < 0.12 else {**x, "s": s, "e": t}
    caps = [c for c in map(place, e["captions"]) if c and c["text"].strip()]
    for a, b in zip(caps, caps[1:]): a["e"] = b["s"] if b["s"] - a["e"] < .5 else a["e"] + .15
    if caps: caps[-1]["e"] = dur
    return seg, dur, caps, [t for t in map(place, e["titles"]) if t], [s for s in map(place, e["stickers"]) if s]

# ---------- drawing ----------
_fonts = {}
def font(name, size):
    if (name, size) not in _fonts:
        f = ImageFont.truetype(str(FONTS / name), size)
        if name == "Inter.ttf": f.set_variation_by_axes([min(32, 32), 800] if len(f.get_variation_axes()) == 2 else [800])
        _fonts[name, size] = f
    return _fonts[name, size]

def rgb(h): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
def lum(c): return (.2126 * c[0] + .7152 * c[1] + .0722 * c[2]) / 255

def on_box(c):
    """Text and highlight colours for a box in colour c: dark on a bright colour such as yellow, white on the rest."""
    return ((24, 22, 26), tuple(int(v * .4) for v in c)) if lum(c) > .62 else ((255, 255, 255), pale(c, .78))

def wrap(text, f, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if cur and f.getlength(t) > maxw: lines.append(cur); cur = w
        else: cur = t
    return lines + [cur]

def fit(text, name, size, maxw, maxlines):
    while True:
        f = font(name, size); ls = wrap(text, f, maxw)
        if (len(ls) <= maxlines and max(f.getlength(l) for l in ls) <= maxw) or size < 34:
            while len(ls) > 1:                                                                # even lines, no single word left alone
                maxw -= 12; t = wrap(text, f, maxw)
                if len(t) > len(ls) or max(f.getlength(l) for l in t) > maxw: break
                ls = t
            return f, ls
        size -= 4

_made = {}
def draw_text(key, text, name, size, maxlines, fill, hi=None, hicol=None, box=None, caps=False):
    """One text block as a transparent picture. Words listed in hi get the highlight colour."""
    k = (key, text, name, size, fill, str(hi), hicol, box)
    if k in _made: return _made[k]
    if caps: text = text.upper()
    f, lines = fit(text, name, size, SAFE[2] - SAFE[0] - (70 if box else 10), maxlines)
    asc, desc = f.getmetrics(); lh = int((asc + desc) * (.92 if caps else 1.0)); pad = 44
    w = int(max(f.getlength(l) for l in lines)) + pad * 2; h = lh * len(lines) + pad * 2
    mask, col = Image.new("L", (w, h), 0), Image.new("RGB", (w, h), fill)
    dm, dc = ImageDraw.Draw(mask), ImageDraw.Draw(col)
    hs = {re.sub(r"\W", "", x.lower()) for x in (hi or "").split()}
    for i, l in enumerate(lines):
        x, y = (w - f.getlength(l)) / 2, pad + i * lh
        dm.text((x, y), l, font=f, fill=255)
        for word in l.split():
            ww = f.getlength(word)
            if re.sub(r"\W", "", word.lower()) in hs and hicol: dc.rectangle((x - 2, y - 10, x + ww + 2, y + lh + 10), fill=hicol)
            x += f.getlength(word + " ")
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if box: ImageDraw.Draw(im).rounded_rectangle((pad - 30, pad - 8, w - pad + 30, h - pad + 12), 22, fill=box + (255,))
    else:
        dark = lum(fill) > .45
        sh = mask.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(7)).point(lambda v: min(255, int(v * 1.25)))
        im = Image.merge("RGBA", (*Image.new("RGB", (w, h), (10, 10, 14) if dark else (255, 255, 255)).split(), sh.point(lambda v: int(v * .8))))
    txt = col.convert("RGBA"); txt.putalpha(mask)
    im.alpha_composite(txt)
    _made[k] = im
    return im

def draw_sticker(s):
    k = ("st", s["file"], s.get("w", 320), s.get("tilt", -4))
    if k in _made: return _made[k]
    p = Path(s["file"]); p = p if p.is_absolute() else ROOT / p
    if not p.exists(): die(f"sticker picture not found: {p}")
    im = ImageOps.exif_transpose(Image.open(p)).convert("RGBA")
    box = im.getchannel("A").getbbox()
    if box: im = im.crop(box)
    w = int(s.get("w", 320)); im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    c = Image.new("RGBA", (im.width + 40, im.height + 40), (0, 0, 0, 0)); c.paste(im, (20, 20))
    edge = c.getchannel("A").filter(ImageFilter.MaxFilter(19)).filter(ImageFilter.GaussianBlur(1.2))
    out = Image.new("RGBA", c.size, (255, 255, 255, 0)); out.putalpha(edge); out.alpha_composite(c)
    _made[k] = out.rotate(s.get("tilt", -4), expand=True, resample=Image.BICUBIC)
    return _made[k]

def blit(fr, im, cx, cy, a, scale=1.0):
    if a <= 0: return
    if abs(scale - 1) > .004: im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.BILINEAR)
    if a < 1:
        im = im.copy(); im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
    x, y = round(cx - im.width / 2), round(cy - im.height / 2)
    fr.alpha_composite(im, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))

def ease(t): t = min(1, max(0, t)); return 1 - (1 - t) ** 3

def draw_frame(e, t, caps, titles, stickers):
    st = STYLES[e["style"]]; brand = rgb(e["color"]); fr = Image.new("RGBA", (W, H), (0, 0, 0, 0)); cx = (SAFE[0] + SAFE[2]) // 2
    on = []
    for s in stickers:
        if s["s"] <= t < s["e"]:
            p = ease((t - s["s"]) / .22); q = min(1, (s["e"] - t) / .12)
            blit(fr, draw_sticker(s), s.get("x", 250), s.get("y", 520), min(p * 1.5, q), .8 + .2 * p); on.append(("st", s["file"], round(p, 2), round(q, 2)))
    for x in titles:
        if x["s"] <= t < x["e"]:
            p = 1 if x["s"] < .1 else ease((t - x["s"]) / .3); q = min(1, (x["e"] - t) / .15); y = x.get("y", 260)
            if x.get("small"):
                im = draw_text("ts", x["small"], "Poppins-SemiBold.ttf", 46, 1, on_box(brand)[0], box=brand)
                blit(fr, im, cx, y + im.height // 2 - 40, min(p, q)); y += im.height - 62
            im = draw_text("tb", x["big"], st["title"], x.get("size", st["tsize"]), 3, (255, 255, 255), hi=x.get("hi"), hicol=pale(brand), caps=e["style"] == "bold")
            blit(fr, im, cx, y + im.height // 2 - 40 + (1 - p) * 26, min(p, q)); on.append(("t", x["big"], round(p, 2), round(q, 2)))
    for c in caps:
        if c["s"] <= t < c["e"]:
            p = ease((t - c["s"]) / .12)
            ink, hicol = on_box(brand) if st["box"] else ((255, 255, 255), pale(brand))
            im = draw_text("c", c["text"], st["font"], st["size"], 2, ink, hi=c.get("hi"), hicol=hicol, box=brand if st["box"] else None)
            blit(fr, im, cx, c.get("y", e["caption_y"]) + (1 - p) * 12, p); on.append(("c", c["text"], round(p, 2)))
    return fr, tuple(on)

def pale(c, to=.62):
    """The highlight colour: the brand colour, lightened until it reads on video."""
    while lum(c) < to: c = tuple(min(255, int(v + (255 - v) * .12) + 1) for v in c)
    return c

# ---------- video ----------
def base_vf(e, i):
    v = []
    if i["hdr"]: v.append("zscale=t=linear:npl=160,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv")   # iPhone HDR looks grey without this
    v.append(f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1,format=yuv420p")
    if e.get("flip"): v.append("hflip")
    if e.get("light"): v.append(f"eq=brightness={e['light'] * .5:.3f}:gamma={1 + e['light'] * 1.5:.3f}")
    return ",".join(v)

def still(e, i, seg, t, caps, titles, stickers):
    n = t * e["speed"] * FPS; src = (seg[-1][1] - 1) / FPS
    for x, y in seg:
        if n < y - x: src = (x + n) / FPS; break
        n -= y - x
    raw = ff("-ss", f"{src:.3f}", "-i", e["source"], "-vf", base_vf(e, i), "-frames:v", 1, "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
    im = Image.frombytes("RGB", (W, H), raw[: W * H * 3]).convert("RGBA")
    z = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dz = ImageDraw.Draw(z)
    for r in ((0, 0, W, 140), (930, 760, W, 1500), (0, 1480, W, H)): dz.rectangle(r, fill=(230, 30, 50, 60))
    im.alpha_composite(z); im.alpha_composite(draw_frame(e, t, caps, titles, stickers)[0])
    return im

def cmd_frame(a):
    p = Path(a[0]); e = load(p); seg, dur, caps, titles, stickers = timeline(e)
    out = p.parent / "frame.jpg"; still(e, info(e["source"]), seg, min(float(a[1]), dur - .05), caps, titles, stickers).convert("RGB").save(out, quality=92); print(f"Picture: {out}")

def cmd_storyboard(a):
    p = Path(a[0]); e = load(p); seg, dur, caps, titles, stickers = timeline(e); i = info(e["source"])
    warn = checks(e, dur, caps, titles, stickers)
    pts = sorted({round(min(dur - .05, x["s"] + min(.35, (x["e"] - x["s"]) * .7)), 2) for x in caps + titles + stickers})
    pts = [t for k, t in enumerate(pts) if not k or t - pts[k - 1] > .12]
    cells = []
    for t in pts:
        im = still(e, i, seg, t, caps, titles, stickers)
        im = im.convert("RGB").resize((360, 640), Image.LANCZOS)
        ImageDraw.Draw(im).text((10, 8), f"{t:.1f}s", font=font("Poppins-SemiBold.ttf", 24), fill="white", stroke_width=3, stroke_fill="black")
        cells.append(im)
    for old in p.parent.glob("storyboard*.jpg"): old.unlink()
    out = []
    for m in range(0, len(cells), 15):
        part = cells[m:m + 15]; sheet = Image.new("RGB", (5 * 372 + 12, math.ceil(len(part) / 5) * 652 + 12), "#F4F1EC")
        for k, c in enumerate(part): sheet.paste(c, (12 + k % 5 * 372, 12 + k // 5 * 652))
        out.append(p.parent / f"storyboard{m // 15 + 1}.jpg"); sheet.save(out[-1], quality=90)
    out = ", ".join(map(str, out))
    print(f"Storyboard: {out}\nFinished length: {dur:.1f} s (raw {i['dur']:.1f} s), {len(caps)} captions"); report(warn)

def checks(e, dur, caps, titles, stickers):
    w = []
    if not SAFE[1] + 60 <= e["caption_y"] <= SAFE[3] - 60: w.append("caption_y is outside the safe area (310 to 1340)")
    for c in caps:
        if c["e"] - c["s"] < .25: w.append(f"caption shows for only {c['e'] - c['s']:.2f} s: {c['text']}")
        if len(c["text"]) > 44: w.append(f"caption is long, split it: {c['text']}")
        if not SAFE[1] + 60 <= c.get("y", e["caption_y"]) <= SAFE[3] - 60: w.append(f"caption outside the safe area: {c['text']}")
    for s in stickers:
        im = draw_sticker(s); x, y = s.get("x", 250), s.get("y", 520)
        if x - im.width / 2 < 30 or x + im.width / 2 > SAFE[2] + 20 or y - im.height / 2 < 180 or y + im.height / 2 > SAFE[3] + 40: w.append(f"sticker is under the app buttons or off the screen: {s['file']}")
    st = STYLES[e["style"]]
    for x in titles:
        top, bot = title_box(e, x)
        if bot > SAFE[3] or top < 200: w.append(f"title is outside the safe area: {x['big']}")
        for c in caps:
            if min(c["e"], x["e"]) - max(c["s"], x["s"]) > .05:
                im = draw_text("c", c["text"], st["font"], st["size"], 2, (255, 255, 255), hi=c.get("hi"), hicol=pale(rgb(e["color"]), .78 if st["box"] else .62), box=rgb(e["color"]) if st["box"] else None)
                y = c.get("y", e["caption_y"]); h = im.height / 2 - 40
                if y - h < bot + 10 and y + h > top - 10: w.append(f"title '{x['big']}' is on top of the caption '{c['text']}'. The title covers {top:.0f} to {bot:.0f}. End the title earlier, delete that caption, or move one of them")
    if dur > 90: w.append(f"the video is {dur:.0f} s long")
    return w

def title_box(e, x):
    st = STYLES[e["style"]]; y = x.get("y", 260); top = y
    if x.get("small"): y += draw_text("ts", x["small"], "Poppins-SemiBold.ttf", 46, 1, (255, 255, 255), box=rgb(e["color"])).height - 62
    im = draw_text("tb", x["big"], st["title"], x.get("size", st["tsize"]), 3, (255, 255, 255), hi=x.get("hi"), hicol=pale(rgb(e["color"])), caps=e["style"] == "bold")
    return top, y + im.height - 80

def report(w): print("Checks: all good" if not w else "Checks:\n" + "\n".join("  - " + x for x in w))

def cmd_render(a):
    p = Path(a[0]); e = load(p); seg, dur, caps, titles, stickers = timeline(e); i = info(e["source"]); t0 = time.time()
    frames = round(dur * FPS); name = p.parent.name; v = 1
    while (ROOT / "siap" / f"{name} v{v}.mp4").exists(): v += 1
    out = ROOT / "siap" / f"{name} v{v}.mp4"; out.parent.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp()); au = load_audio(e["source"]); parts = []; nf = SR // FPS
    fade = np.linspace(0, 1, SR // 125, dtype=np.float32)                                    # 8 ms, no click at the joins
    for x, y in seg:
        c = au[x * nf: y * nf].copy(); c = np.pad(c, (0, (y - x) * nf - len(c)))
        c[:len(fade)] *= fade; c[-len(fade):] *= fade[::-1]; parts.append(c)
    (tmp / "a.raw").write_bytes(np.concatenate(parts).astype("<f4").tobytes())
    sel = "+".join(f"between(n,{x},{y - 1})" for x, y in seg)
    (tmp / "g.txt").write_text(
        f"[0:v]{base_vf(e, i)},select='{sel}',setpts=N/{FPS}/TB/{e['speed']},fps={FPS}[v];"
        f"[1:v]format=rgba[o];[v][o]overlay=0:0:format=auto:eof_action=repeat,trim=end_frame={frames},format=yuv420p[vo];"
        f"[2:a]highpass=f=80,atempo={e['speed']},loudnorm=I=-15:TP=-2:LRA=8,aresample={SR}[ao]", encoding="utf-8")
    cmd = [FF, "-hide_banner", "-v", "error", "-y", "-i", e["source"], "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", str(tmp / "a.raw"), "-filter_complex_script", str(tmp / "g.txt"), "-map", "[vo]", "-map", "[ao]",
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "12M", "-bufsize", "24M", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(out)]
    err = open(tmp / "err.txt", "wb"); pr = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err); last, buf, shown = None, b"", -1
    try:
        for n in range(frames):
            fr, key = draw_frame(e, n / FPS, caps, titles, stickers)
            if key != last or not buf: buf, last = fr.tobytes(), key
            pr.stdin.write(buf)
            q = n * 100 // frames // 20
            if q != shown: print(f"  {q * 20}%", flush=True); shown = q
        pr.stdin.close()
    except (BrokenPipeError, OSError): pass
    if pr.wait(): err.close(); die("render failed:\n" + (tmp / "err.txt").read_text("utf-8", "replace")[-1500:])
    err.close()
    print(f"Finished: {out}\n{dur:.1f} s long, {out.stat().st_size / 1e6:.0f} MB, made in {time.time() - t0:.0f} s"); report(checks(e, dur, caps, titles, stickers))

def cmd_verify(a):
    p = Path(a[0]); i = info(p)
    t = subprocess.run([FF, "-hide_banner", "-i", str(p), "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"], capture_output=True).stderr.decode("utf-8", "replace")
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", t)[-1]; pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", t)[-1]
    w = listen(p, opt(a, "--model", "large-v3-turbo"), opt(a, "--lang", "ms"))
    print(f"Length {i['dur']:.1f} s, loudness {I} LUFS (target about -15), peak {pk} dB\nWhat is heard: " + " ".join(x[2] for x in w))
    if w:
        gap = i["dur"] - w[-1][1]
        print(f"Loudness: {'PASS' if -17 <= float(I) <= -13 else 'FAIL'}   Ending: {'PASS' if gap >= .08 else 'FAIL, the last word may be cut'}")
        print(f"Last word '{w[-1][2]}' ends {i['dur'] - w[-1][1]:.2f} s before the end of the video")

def cmd_check(a):
    print("ffmpeg:", subprocess.run([FF, "-version"], capture_output=True).stdout.decode()[:40])
    f = subprocess.run([FF, "-hide_banner", "-filters"], capture_output=True).stdout.decode()
    for n in ("zscale", "tonemap", "loudnorm", "ebur128"): print(f"  {n}:", "ok" if f" {n} " in f else "MISSING")
    name = opt(a, "--model", "large-v3-turbo"); print(f"Speech model {name} (the first time is a big download)...", flush=True)
    t = time.time(); model(name); print(f"  ok, {time.time() - t:.0f} s")
    for s in STYLES.values(): font(s["font"], 40)
    print("Fonts: ok\nREADY")

def opt(a, k, d): return a[a.index(k) + 1] if k in a else d

if __name__ == "__main__":
    c = {k[4:]: v for k, v in globals().items() if k.startswith("cmd_")}
    if len(sys.argv) < 2 or sys.argv[1] not in c or len(sys.argv) < {"check": 2, "frame": 4}.get(sys.argv[1], 3): print(__doc__); sys.exit(1)
    c[sys.argv[1]](sys.argv[2:])

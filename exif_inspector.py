#!/usr/bin/env python3
"""
Grumpy Vet EXIF Inspector
A Tkinter EXIF viewer that mimics the original window layout.

The viewer needs only Pillow. Grading and bird ID also need numpy,
opencv-python, torch, torchvision, ultralytics, pyiqa and pybioclip
(install_grader.sh sets these up).
Run it with:  ~/venvs/exif-grader/bin/python exif_inspector.py
"""

import datetime
import math
import re
import shutil
import subprocess
import os
import sys
import queue
import threading
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

# Windows starts the app with pythonw.exe (no console window), which leaves
# stdout/stderr as None; any print, warning or progress bar would then crash
# it. Send that output to a log file beside the app instead.
if sys.stdout is None or sys.stderr is None:
    _log = open(Path(__file__).with_name("last-run.log"), "a",
                buffering=1, encoding="utf-8", errors="replace")
    if sys.stdout is None:
        sys.stdout = _log
    if sys.stderr is None:
        sys.stderr = _log

import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageTk, ImageDraw, ImageOps, ExifTags

try:                                   # use the computer's trusted certificates
    import truststore                  # for model downloads (fixes SSL errors)
    truststore.inject_into_ssl()
except ImportError:
    pass

try:                                   # lets Pillow open iPhone HEIC photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

# ---------- Look and feel ----------
BG = "#ffffff"
BORDER = "#d9d9d9"
TEXT = "#1f1f1f"
MUTED = "#888888"
CHECK_ON = "#1f1f1f"
BTN_HOVER = "#f3f3f3"
FONT = ("Helvetica", 11)
FONT_BOLD = ("Helvetica", 11, "bold")

IMG_W, IMG_H = 380, 285
IMG_RADIUS = 18
CHECK_PANEL_W = 290      # width of the scrolling checkbox panel
MAX_VALUE_LEN = 300      # trim very long tag values in the output

# EXIF tag IDs
TAG_MAKE = 0x010F
TAG_MODEL = 0x0110
TAG_EXIF_IFD = 0x8769
TAG_GPS_IFD = 0x8825
TAG_INTEROP_IFD = 0xA005
TAG_EXPOSURE = 0x829A
TAG_FNUMBER = 0x829D
TAG_ISO = 0x8827
TAG_DATETIME_ORIG = 0x9003
TAG_DATETIME = 0x0132
TAG_FOCAL = 0x920A
TAG_LENS_MODEL = 0xA434
IFD_POINTERS = {TAG_EXIF_IFD, TAG_GPS_IFD, TAG_INTEROP_IFD}

# TIFF keeps its file-layout tags in the same place as the camera tags. They
# describe how the pixels are stored, not the photo, so they're hidden.
FILE_STRUCTURE_TAGS = {
    254, 255,                  # NewSubfileType, SubfileType
    256, 257, 258, 259,        # ImageWidth, ImageLength, BitsPerSample, Compression
    262, 266,                  # PhotometricInterpretation, FillOrder
    273, 277, 278, 279,        # StripOffsets, SamplesPerPixel, RowsPerStrip, StripByteCounts
    284, 317, 320,             # PlanarConfiguration, Predictor, ColorMap
    322, 323, 324, 325,        # TileWidth, TileLength, TileOffsets, TileByteCounts
    338, 339,                  # ExtraSamples, SampleFormat
    513, 514,                  # embedded JPEG thumbnail pointers
    700, 34377, 34675,         # XMP packet, Photoshop resources, ICC color profile
}

# File-dialog filter. Linux matches these case-sensitively, so list both
# cases or camera files like _Z090001.JPG won't show up.
_EXTS = ("jpg", "jpeg", "tif", "tiff", "png", "heic", "heif", "hif", "webp")
IMAGE_PATTERNS = " ".join(f"*.{e} *.{e.upper()}" for e in _EXTS)


# Shown in the title bar and at the top of the log, so you always know
# which code is running, whatever the file happens to be called.
VERSION = "23.2"


# ---------- Custom widgets ----------

def rounded_rect(canvas, x1, y1, x2, y2, r, **kw):
    """Draw a rounded rectangle on a canvas using a smoothed polygon."""
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class RoundButton(tk.Canvas):
    """Pill-shaped button with a thin gray outline."""

    def __init__(self, parent, text, command=None, height=40, **kw):
        super().__init__(parent, height=height, bg=BG, highlightthickness=0, **kw)
        self.text = text
        self.command = command
        self.fill = BG
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_fill(BTN_HOVER))
        self.bind("<Leave>", lambda e: self._set_fill(BG))
        self.bind("<ButtonRelease-1>", self._click)
        self.configure(cursor="hand2")

    def _set_fill(self, color):
        self.fill = color
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            return
        rounded_rect(self, 1, 1, w - 2, h - 2, h // 2,
                     fill=self.fill, outline=BORDER, width=1)
        self.create_text(w // 2, h // 2, text=self.text, fill=TEXT, font=FONT)

    def _click(self, _event):
        if self.command:
            self.command()


class CircleCheck(tk.Frame):
    """Round checkbox: filled black circle with white check when on."""

    SIZE = 22

    def __init__(self, parent, text, checked=True, command=None, font=FONT):
        super().__init__(parent, bg=BG)
        self.var = tk.BooleanVar(value=checked)
        self.command = command
        self.canvas = tk.Canvas(self, width=self.SIZE + 2, height=self.SIZE + 2,
                                bg=BG, highlightthickness=0, cursor="hand2")
        self.canvas.pack(side="left")
        self.label = tk.Label(self, text=text, bg=BG, fg=TEXT, font=font,
                              cursor="hand2", anchor="w", justify="left")
        self.label.pack(side="left", padx=(10, 0))
        for w in (self, self.canvas, self.label):
            w.bind("<Button-1>", self.toggle)
        self._draw()

    def toggle(self, _event=None):
        self.set(not self.var.get())
        if self.command:
            self.command(self.var.get())

    def set(self, value):
        self.var.set(bool(value))
        self._draw()

    def get(self):
        return self.var.get()

    def _draw(self):
        c, s = self.canvas, self.SIZE
        c.delete("all")
        if self.var.get():
            c.create_oval(1, 1, s, s, fill=CHECK_ON, outline=CHECK_ON)
            c.create_line(s * 0.28, s * 0.52, s * 0.44, s * 0.68, s * 0.74, s * 0.34,
                          fill="white", width=2.2, capstyle="round", joinstyle="round")
        else:
            c.create_oval(1, 1, s, s, fill=BG, outline="#9a9a9a", width=1)


class ScrollFrame(tk.Frame):
    """A frame with a vertical scrollbar. Put widgets in self.inner."""

    def __init__(self, parent, width, **kw):
        super().__init__(parent, bg=BG, **kw)
        self.canvas = tk.Canvas(self, width=width, bg=BG, highlightthickness=0)
        self.vbar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.inner = tk.Frame(self.canvas, bg=BG)
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._update_region)
        self.canvas.bind("<Configure>", self._fit_width)

        # Mouse wheel / touchpad: Linux & Chromebook use Button-4/5,
        # Windows & Mac use <MouseWheel>. Only scroll when the pointer is over us.
        self.bind_all("<MouseWheel>", self._on_wheel, add="+")
        self.bind_all("<Button-4>", self._on_wheel, add="+")
        self.bind_all("<Button-5>", self._on_wheel, add="+")

    def _update_region(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _fit_width(self, event):
        self.canvas.itemconfigure(self._win, width=event.width)

    def _pointer_inside(self, event):
        w = self.winfo_containing(event.x_root, event.y_root)
        return w is not None and str(w).startswith(str(self))

    def _on_wheel(self, event):
        if not self._pointer_inside(event):
            return
        if self.canvas.yview() == (0.0, 1.0):   # everything already fits
            return
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            step = -1
        else:
            step = 1
        self.canvas.yview_scroll(step, "units")

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)


# ---------- EXIF helpers ----------
def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return None if x != x else x   # drop NaN (0/0 rationals)


def format_shutter(v):
    x = _num(v)
    if not x:
        return None
    if x >= 1:
        return f"{x:g} sec"
    return f"1/{round(1 / x)} sec"


def format_value(v):
    """Turn any raw EXIF value into readable text."""
    if isinstance(v, bytes):
        # UserComment-style fields start with an 8-byte charset code
        if v[:8] in (b"ASCII\x00\x00\x00", b"UNICODE\x00", b"\x00" * 8):
            enc = "utf-16" if v.startswith(b"UNICODE") else "ascii"
            try:
                s = v[8:].decode(enc).strip("\x00 ").strip()
                return s if s.isprintable() else f"<{len(v)} bytes of binary data>"
            except UnicodeDecodeError:
                pass
        try:
            s = v.decode("ascii").strip("\x00 ").strip()
            if s and s.isprintable():
                return s
        except UnicodeDecodeError:
            pass
        return f"<{len(v)} bytes of binary data>"
    if isinstance(v, str):
        return v.strip("\x00 ").strip()
    if isinstance(v, (tuple, list)):
        parts = [format_value(x) for x in v]
        if v and all(isinstance(x, (str, bytes)) for x in v):
            # Text fields padded with zero bytes (Lightroom does this in TIFFs)
            # come back as ("PHILIP CZAJKOWSKI", "", "", ...): drop the blanks.
            parts = [p for p in parts if p]
        return ", ".join(parts)
    if isinstance(v, (int, float)) and not hasattr(v, "denominator"):
        return f"{v:g}" if isinstance(v, float) else str(v)
    if hasattr(v, "denominator"):        # IFDRational
        x = _num(v)
        return f"{x:g}" if x is not None else str(v)
    return str(v)


def _ifd(exif, tag):
    """One EXIF group, or {} if the photo doesn't have it.
    (Older Pillow, like the 10.2 that Ubuntu 24.04 / Zorin 18 ships,
    raises KeyError instead of returning an empty group.)"""
    try:
        return exif.get_ifd(tag)
    except (KeyError, TypeError, ValueError):
        return {}


def _hlg_to_srgb(path):
    """Nikon Z8/Z9 .HIF (10-bit HLG, BT.2020) -> 8-bit sRGB PIL image.

    Read straight, HLG looks dark, flat and purple-tinted, which also drags
    the grade down. This follows the standard HLG display chain (ITU-R
    BT.2100 at 1000 nits, HDR reference white at SDR white per BT.2408),
    converts BT.2020 color to sRGB, and rolls off the brightest highlights
    gently instead of clipping them. Done in strips so a 45 MP file stays
    quick and light on memory."""
    import numpy as np
    import pillow_heif
    heif = pillow_heif.open_heif(path, convert_hdr_to_8bit=False)
    src = np.asarray(heif)                    # RGB;16, 10-bit values scaled up
    # HLG signal -> scene light, as a lookup on the 16-bit code values
    v = np.arange(65536, dtype=np.float64) / 65535.0
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    eotf = np.where(v <= 0.5, v * v / 3.0,
                    (np.exp((v - c) / a) + b) / 12.0).astype(np.float32)
    # linear light -> sRGB 8-bit, as a lookup on 16-bit linear
    lin = np.arange(65536, dtype=np.float64) / 65535.0
    srgb = np.where(lin <= 0.0031308, 12.92 * lin,
                    1.055 * np.power(lin, 1 / 2.4) - 0.055)
    to8 = np.clip(srgb * 255 + 0.5, 0, 255).astype(np.uint8)
    m = np.array([[1.6605, -0.5876, -0.0728],          # BT.2020 -> BT.709
                  [-0.1246, 1.1329, -0.0083],
                  [-0.0182, -0.1006, 1.1187]], np.float32).T
    k = 4.0                                              # highlight roll-off
    out = np.empty(src.shape, np.uint8)
    for y in range(0, src.shape[0], 512):
        e = eotf[src[y:y + 512]]
        lum = e[..., 0] * 0.2627 + e[..., 1] * 0.6780 + e[..., 2] * 0.0593
        d = e * (np.power(np.maximum(lum, 1e-6), 0.2) * (1000 / 203.0))[..., None]
        d = np.maximum(d @ m, 0)
        d = d / (1 + d / k) * (1 + 1 / k)
        out[y:y + 512] = to8[(np.minimum(d, 1.0) * 65535).astype(np.uint16)]
    return Image.fromarray(out, "RGB")


def _is_hlg(im):
    nclx = im.info.get("nclx_profile") or {}
    return getattr(im, "format", "") in ("HEIF", "AVIF") and \
        nclx.get("transfer_characteristics") == 18


def load_rgb(im):
    """Upright, 8-bit sRGB copy of an opened image.

    Lightroom often exports in Adobe RGB or ProPhoto RGB. Shown as if it were
    sRGB, that looks flat and washed out, and it skews the exposure and look
    scores. So if the file carries a color profile, convert to sRGB first.
    Nikon .HIF files are HDR (HLG) and get tone-mapped to sRGB instead.
    """
    if _is_hlg(im) and getattr(im, "filename", None):
        try:
            return _hlg_to_srgb(im.filename)
        except Exception:
            pass                       # fall back to the plain 8-bit read
    icc = im.info.get("icc_profile")
    img = ImageOps.exif_transpose(im)
    if icc:
        try:
            import io
            from PIL import ImageCms
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            dst = ImageCms.createProfile("sRGB")
            if img.mode not in ("RGB", "RGBA", "CMYK", "L"):
                img = img.convert("RGB")
            return ImageCms.profileToProfile(img, src, dst,
                                             renderingIntent=ImageCms.Intent.PERCEPTUAL,
                                             outputMode="RGB")
        except Exception:
            pass                       # bad or unusual profile: fall back below
    return img.convert("RGB")


TAG_USER_COMMENT = 0x9286


def decode_user_comment(raw):
    """EXIF UserComment starts with an 8-byte character-set name; drop it."""
    if isinstance(raw, str):
        return raw.strip("\x00 ")
    if not isinstance(raw, (bytes, bytearray)):
        return format_value(raw)
    head, body = bytes(raw[:8]), bytes(raw[8:])
    if head.startswith(b"UNICODE"):
        for enc in ("utf-16-be", "utf-16-le"):
            try:
                text = body.decode(enc)
                if text.isprintable():
                    return text.strip("\x00 ")
            except UnicodeDecodeError:
                pass
    return body.decode("utf-8", errors="replace").strip("\x00 ")


TAG_LENS_MAKE = 0xA433
OUTING_SUBFOLDERS = {"post process", "jpeg", "jpg", "nef", "raw", "export", "exports"}
_DATE_IN_NAME = re.compile(r"\b\d{1,2}[-_.]\d{1,2}[-_.]\d{2,4}\b|\b\d{4}[-_.]\d{1,2}[-_.]\d{1,2}\b")


def _clean_text(value):
    """EXIF text as plain words. In-camera JPEGs pad empty fields with NUL
    characters, and a NUL cuts the text off in Tk and the Windows clipboard."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("latin-1", "replace")
    return str(value).replace("\x00", "").strip()


def _tidy_brand(text):
    """'NIKON CORPORATION' -> 'Nikon'; 'SIGMA' -> 'Sigma'; leaves mixed case alone."""
    text = _clean_text(text)
    first = text.split()[0] if text else ""
    if first.isupper() and len(first) > 2:
        return first.capitalize()
    return first


def _camera_and_lens(exif, sub):
    make = _clean_text(exif.get(TAG_MAKE))
    model = _clean_text(exif.get(TAG_MODEL))
    brand = _tidy_brand(make)
    if brand and model.upper().startswith(brand.upper()):
        model = model[len(brand):].strip()             # "NIKON Z 9" -> "Z 9"
    camera = f"{brand} {model}".strip()

    lens = sub.get(TAG_LENS_MODEL) or ""
    lens = _clean_text(lens if isinstance(lens, str) else format_value(lens))
    lbrand = _tidy_brand(sub.get(TAG_LENS_MAKE))
    if lens and lbrand and not lens.upper().startswith(lbrand.upper()):
        lens = f"{lbrand} {lens}"
    return camera, lens


def place_from_path(path):
    """'.../Ft Pickens 12-08-2026/POST PROCESS/x.jpg' -> 'Ft Pickens'.

    Uses the outing folder (skipping NEF / JPEG / POST PROCESS), or failing
    that the file name, but only when it carries a date the way Phil names
    outings, so a plain 'Pictures' folder isn't mistaken for a place."""
    folder = outing_folder(path)
    candidates = [os.path.basename(folder),
                  re.sub(r"\s+-\s+\d+(-\d+)?$", "", os.path.splitext(os.path.basename(path))[0])]
    for name in candidates:
        if _DATE_IN_NAME.search(name):
            place = _DATE_IN_NAME.sub("", name)
            place = re.sub(r"[\s_\-–,]+$", "", re.sub(r"^[\s_\-–,]+", "", place))
            place = re.sub(r"\s{2,}", " ", place)
            if place:
                return place
    return ""


def outing_folder(path):
    """The outing folder for a photo: one level up from NEF / JPEG / POST PROCESS."""
    folder = os.path.dirname(os.path.abspath(path))
    if os.path.basename(folder).lower() in OUTING_SUBFOLDERS:
        folder = os.path.dirname(folder)
    return folder


def default_notes_name(path):
    """'Ft Pickens 04-14-2027.txt' from the outing folder (or a dated file name)."""
    if path:
        stem = os.path.splitext(os.path.basename(path))[0]
        for name in (os.path.basename(outing_folder(path)),
                     re.sub(r"\s+-\s+\d+(-\d+)?$", "", stem)):
            if _DATE_IN_NAME.search(name):
                return f"{name}.txt"
    return "Bird notes.txt"


RAW_EXTS = {".nef", ".nrw", ".cr2", ".cr3", ".arw", ".raf", ".orf", ".rw2", ".dng", ".pef"}


def find_raw_for(path):
    """Suggest the raw file that goes with a JPEG, from the outing's NEF folder.

    Matches the same file name first ('NF00144.JPG' -> 'NF00144.NEF'), then the
    index number Phil adds to processed JPEGs ('Pelican - 144.jpg' or
    'Pelican - 144-1.jpg' -> the one raw file whose name ends in 144).
    Returns the raw file's name, or "" when there's no single clear match."""
    outing = outing_folder(path)
    here = os.path.dirname(os.path.abspath(path))
    try:
        raw_dirs = [os.path.join(outing, d) for d in os.listdir(outing)
                    if d.lower() in ("nef", "raw") and os.path.isdir(os.path.join(outing, d))]
    except OSError:
        return ""
    raws = []
    for d in raw_dirs + [here]:
        try:
            raws += [f for f in os.listdir(d)
                     if os.path.splitext(f)[1].lower() in RAW_EXTS]
        except OSError:
            pass
    stem = os.path.splitext(os.path.basename(path))[0]
    same = [f for f in raws if os.path.splitext(f)[0].lower() == stem.lower()]
    if same:
        return same[0]
    m = re.search(r"\s-\s*(\d+)(?:-\d+)?$", stem)
    if not m:
        return ""
    want = int(m.group(1))
    hits = sorted({f for f in raws
                   if (n := re.findall(r"\d+", os.path.splitext(f)[0])) and int(n[-1]) == want})
    return hits[0] if len(hits) == 1 else ""


def photo_log_facts(path):
    """Time taken, shutter and aperture, for a line in the outing notes."""
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            sub = _ifd(exif, TAG_EXIF_IFD)
    except Exception:
        return "", "", ""
    when = ""
    stamp = _clean_text(sub.get(TAG_DATETIME_ORIG) or exif.get(TAG_DATETIME))
    if len(stamp) >= 16:
        when = stamp[11:16]                               # "2025:01:17 10:04:35" -> "10:04"
    shutter = (format_shutter(sub.get(TAG_EXPOSURE)) or "").replace(" sec", " s")
    fnum = _num(sub.get(TAG_FNUMBER))
    return when, shutter, (f"f/{fnum:g}" if fnum else "")


def build_caption(path, birds):
    """The caption bird groups ask for: names, place and date, then the gear."""
    with Image.open(path) as img:
        exif = img.getexif()
        sub = _ifd(exif, TAG_EXIF_IFD)
    lines = []
    commons = list(dict.fromkeys(c for c, _l in birds if c))
    latins = list(dict.fromkeys(l for _c, l in birds if l))
    if commons and latins and len(commons) == len(latins):
        lines.append(", ".join(f"{c} ({l})" for c, l in zip(commons, latins)))
    elif commons or latins:
        lines.append(", ".join(commons or latins))

    when = ""
    stamp = sub.get(TAG_DATETIME_ORIG) or exif.get(TAG_DATETIME)
    if stamp:
        try:
            d = datetime.datetime.strptime(str(stamp)[:10], "%Y:%m:%d")
            when = f"{d:%B} {d.day}, {d.year}"
        except ValueError:
            pass
    place = place_from_path(path)
    where_when = " — ".join(x for x in (place, when) if x)
    if where_when:
        lines.append(where_when)

    camera, lens = _camera_and_lens(exif, sub)
    gear = [camera, lens]
    focal = _num(sub.get(TAG_FOCAL))
    if focal:
        gear.append(f"{focal:g}mm")
    fnum = _num(sub.get(TAG_FNUMBER))
    if fnum:
        gear.append(f"f/{fnum:g}")
    shutter = format_shutter(sub.get(TAG_EXPOSURE))
    if shutter:
        gear.append(shutter.replace(" sec", " s"))
    iso = sub.get(TAG_ISO)
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None
    if iso:
        gear.append(f"ISO {iso}")
    gear = [g for g in gear if g]
    if gear:
        lines.append(" · ".join(gear))
    return "\n".join(lines).replace("\x00", "")   # belt and braces: no NULs reach Tk or the clipboard


def format_saved_line(text):
    """Lay out what Save to Photo wrote, one item per line, for reading:
         Grade: 9.2
         Bird: Ruby-throated Hummingbird
           Latin: Archilochus colubris
         Raw: PDC_0003.NEF
    Returns None when the comment isn't one of ours (shown as-is then)."""
    fields = {}
    for part in (text or "").split(";"):
        key, sep, value = part.partition(":")
        if sep and key.strip() in ("Grade", "Bird", "Latin", "Raw"):
            fields[key.strip()] = value.strip()
    if "Grade" not in fields and "Bird" not in fields:
        return None
    lines = []
    if "Grade" in fields:
        lines.append(f"Grade: {fields['Grade']}")
    commons = [c.strip() for c in fields.get("Bird", "").split(",") if c.strip()]
    latins = [l.strip() for l in fields.get("Latin", "").split(",") if l.strip()]
    for i in range(max(len(commons), len(latins))):
        if i < len(commons):
            lines.append(f"Bird: {commons[i]}")
        if i < len(latins):
            lines.append(f"  Latin: {latins[i]}")
    if fields.get("Raw"):
        lines.append(f"Raw: {fields['Raw']}")
    return lines


# Save to Photo writes four fields of its own, in a small XMP section, so
# ExifTool and other tools list them separately: Grade, Bird, Latin, Raw.
SAVED_FIELDS = ("Grade", "Bird", "Latin", "Raw")
EXIFTOOL_CONFIG = r"""# Grumpy Vet EXIF Inspector: teaches ExifTool to WRITE our four fields.
# (Reading needs nothing: plain exiftool lists Grade, Bird, Latin and Raw.)
%Image::ExifTool::UserDefined = (
    'Image::ExifTool::XMP::Main' => {
        GrumpyVet => {
            SubDirectory => { TagTable => 'Image::ExifTool::UserDefined::GrumpyVet' },
        },
    },
);
%Image::ExifTool::UserDefined::GrumpyVet = (
    GROUPS => { 0 => 'XMP', 1 => 'XMP-GrumpyVet', 2 => 'Image' },
    NAMESPACE => { 'GrumpyVet' => 'https://github.com/Grumpy-Army-Vet/grumpy-vet-exif-inspector/ns/1.0/' },
    WRITABLE => 'string',
    Grade => { Writable => 'real' },
    Bird  => { },
    Latin => { },
    Raw   => { },
);
1;
"""


def exiftool_config_path():
    """Write the ExifTool config beside the app's models (once) and return its path."""
    path = MODEL_DIR / "grumpyvet.ExifTool_config"
    try:
        if not path.exists() or path.read_text() != EXIFTOOL_CONFIG:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(EXIFTOOL_CONFIG)
    except OSError:
        pass
    return str(path)


_XMP_FIELD = re.compile(
    rb'<GrumpyVet:(Grade|Bird|Latin|Raw)>(.*?)</GrumpyVet:\1>'
    rb'|GrumpyVet:(Grade|Bird|Latin|Raw)="(.*?)"', re.S)


def read_saved_fields(path):
    """Grade / Bird / Latin / Raw from the photo's XMP, as a dict (empty if none)."""
    import html
    try:
        with open(path, "rb") as f:
            data = f.read(4 * 1024 * 1024)            # XMP sits near the start
    except OSError:
        return {}
    fields = {}
    for m in _XMP_FIELD.finditer(data):
        key = (m.group(1) or m.group(3)).decode()
        value = (m.group(2) if m.group(1) else m.group(4)) or b""
        fields[key] = html.unescape(value.decode("utf-8", "replace")).strip()
    return {k: v for k, v in fields.items() if v}


def read_old_comment(path):
    """The UserComment, as older versions of Save to Photo wrote it (one line)."""
    try:
        with Image.open(path) as img:
            raw = _ifd(img.getexif(), TAG_EXIF_IFD).get(TAG_USER_COMMENT)
        return decode_user_comment(raw) if raw else ""
    except Exception:
        return ""


def saved_fields(path):
    """Grade / Bird / Latin / Raw as a dict, from the separate fields or, for
    photos saved by older versions, from the one-line UserComment."""
    fields = read_saved_fields(path)
    if fields:
        return fields
    out = {}
    for part in read_old_comment(path).split(";"):
        key, sep, value = part.partition(":")
        if sep and key.strip() in SAVED_FIELDS and value.strip():
            out[key.strip()] = value.strip()
    return out if ("Grade" in out or "Bird" in out) else {}


def read_saved_line(path):
    """What Save to Photo recorded, as 'Grade: ...; Bird: ...; Latin: ...; Raw: ...',
    from the separate fields, or from the one-line comment older versions wrote."""
    fields = read_saved_fields(path)
    if fields:
        return "; ".join(f"{k}: {fields[k]}" for k in SAVED_FIELDS if k in fields)
    return read_old_comment(path)


def read_all_tags(path):
    """Every EXIF tag in the file, as a list of (key, name, value_text)."""
    with Image.open(path) as img:
        exif = img.getexif()
        groups = [
            ("main", exif, ExifTags.TAGS),
            ("exif", _ifd(exif, TAG_EXIF_IFD), ExifTags.TAGS),
            ("gps", _ifd(exif, TAG_GPS_IFD), ExifTags.GPSTAGS),
            ("interop", _ifd(exif, TAG_INTEROP_IFD), ExifTags.TAGS),
        ]
        tags, seen = [], set()
        for group, ifd, names in groups:
            items = sorted(ifd.items(),
                           key=lambda kv: names.get(kv[0], f"~{kv[0]:05d}").lower())
            for tid, raw in items:
                if group == "main" and tid in IFD_POINTERS:
                    continue           # just pointers to the groups above
                if group == "main" and tid in FILE_STRUCTURE_TAGS:
                    continue           # TIFF storage details, not photo info
                name = names.get(tid, f"Tag 0x{tid:04X}")
                if group == "interop" and tid in (1, 2):
                    name = "Interop" + ("Index" if tid == 1 else "Version")
                if name in seen:
                    name = f"{name} ({group})"
                seen.add(name)
                if group == "exif" and tid == TAG_USER_COMMENT:
                    text = decode_user_comment(raw)
                    if format_saved_line(text):
                        continue       # an old Save to Photo line: listed as fields below
                elif group == "exif" and tid == TAG_EXPOSURE:
                    text = format_shutter(raw) or format_value(raw)
                elif group == "exif" and tid == TAG_FNUMBER and _num(raw):
                    text = f"f/{_num(raw):g}"
                elif group == "exif" and tid == TAG_FOCAL and _num(raw):
                    text = f"{_num(raw):g}mm"
                else:
                    text = format_value(raw)
                if len(text) > MAX_VALUE_LEN:
                    text = text[:MAX_VALUE_LEN] + "…"
                tags.append((f"{group}:{tid}", name, text or "(empty)"))
    for key, value in saved_fields(path).items():   # what Save to Photo recorded
        tags.append((f"saved:{key}", key, value))
    tags.sort(key=lambda t: t[1].lower())      # one A-Z list across all groups
    return tags


# ---------- Photo grading ----------
# Everything you might want to tune is in this block.

# How much each category counts. Must add up to 1.0.
GRADE_WEIGHTS = {
    "sharpness":   0.30,
    "exposure":    0.20,
    "noise":       0.15,
    "composition": 0.20,
    "look":        0.15,
}

# Calibration: raw measurement that earns a 1 and a 10.
SHARP_RANGE = (15.0, 600.0)     # focus measure on the bird (log scale)
NOISE_RANGE = (8.0, 1.0)        # noise level (lower is better)
SEPARATION_RANGE = (1.0, 30.0)  # bird sharpness / background sharpness (log scale)
AESTHETIC_RANGE = (3.5, 6.5)    # LAION aesthetic model (it rarely leaves 3-7)
TOPIQ_RANGE = (0.30, 0.75)      # TOPIQ technical-quality model (0-1)

# A soft bird is a soft photo: the grade can't exceed sharpness + this much.
# Set to None to turn the cap off.
SHARPNESS_CAP = 3.0

# Verdict printed beside the grade: (lowest grade for this label, label)
GRADE_LABELS = [
    (9.0, "Expert: frame it"),
    (8.0, "Advanced: a keeper"),
    (6.5, "Good enough for Facebook"),
    (5.0, "Meh: delete with mild regret"),
    (3.5, "Amateur: the bird deserved better"),
    (0.0, "Put the camera down: doing more harm than good"),
]

# Bird size as a fraction of the frame -> score
SIZE_POINTS = [(0.002, 1), (0.01, 3), (0.03, 6), (0.08, 9),
               (0.40, 10), (0.70, 8), (1.00, 6)]

WORK_SIZE = 2000                # long side, in pixels, used for measurements
IQA_SIZE = 1024                 # long side fed to the AI scoring models
BIRD_CLASS = 14                 # "bird" in the detection model's list
BIRD_CONF = 0.25                # minimum detection confidence
YOLO_WEIGHTS = "yolo11l-seg.pt" # bird finder/outliner (downloads on first use)
MODEL_DIR = Path.home() / ".exif-grader"

_models = {}                    # loaded once, reused for every photo


def _clamp(x, lo=1.0, hi=10.0):
    return max(lo, min(hi, x))


def _scale(value, worst, best, log=False):
    """Map a measurement onto 1-10, where `worst` -> 1 and `best` -> 10."""
    if log:
        value, worst, best = (math.log10(max(v, 1e-6)) for v in (value, worst, best))
    return _clamp(1 + 9 * (value - worst) / (best - worst))


def _device():
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def _yolo():
    if "yolo" not in _models:
        from ultralytics import YOLO
        MODEL_DIR.mkdir(exist_ok=True)
        _models["yolo"] = YOLO(str(MODEL_DIR / YOLO_WEIGHTS))
    return _models["yolo"]


def _iqa_score(name, tensor):
    """Score with a pyiqa model; fall back to the CPU if the GPU can't run it."""
    import pyiqa
    import torch
    for dev in ([_device(), "cpu"] if _device() != "cpu" else ["cpu"]):
        key = (name, dev)
        try:
            if key not in _models:
                _models[key] = pyiqa.create_metric(name, device=dev)
            with torch.no_grad():
                return float(_models[key](tensor).item())
        except Exception:
            if dev == "cpu":
                raise


def _detect_birds(arr):
    """Run the bird finder on an image array; returns the ultralytics result."""
    model = _yolo()
    kw = dict(classes=[BIRD_CLASS], conf=BIRD_CONF, retina_masks=True, verbose=False)
    try:
        return model.predict(arr, device=_device(), **kw)[0]
    except Exception:                      # some GPU ops are unsupported; use CPU
        return model.predict(arr, device="cpu", **kw)[0]


def find_bird(arr):
    """Return (mask, confidence, bird_count) for the largest bird, or (None, 0, 0)."""
    res = _detect_birds(arr)
    if res.masks is None or len(res.masks) == 0:
        return None, 0.0, 0
    masks = res.masks.data.cpu().numpy() > 0.5
    areas = masks.reshape(len(masks), -1).sum(axis=1)
    i = int(areas.argmax())
    mask = masks[i]
    if mask.shape != arr.shape[:2]:        # safety: resize mask to the photo
        import cv2
        mask = cv2.resize(mask.astype("uint8"), (arr.shape[1], arr.shape[0]),
                          interpolation=cv2.INTER_NEAREST) > 0
    return mask, float(res.boxes.conf[i]), len(masks)


def _exif_numbers(path):
    with Image.open(path) as img:
        sub = _ifd(img.getexif(), TAG_EXIF_IFD)
    iso = sub.get(TAG_ISO)
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None
    return {
        "exposure": _num(sub.get(TAG_EXPOSURE)),
        "focal": _num(sub.get(TAG_FOCAL)),
        "focal35": _num(sub.get(0xA405)),       # FocalLengthIn35mmFilm
        "iso": _num(iso),
    }


def grade_photo(path):
    """Grade a photo 1-10. Returns {"grade", "parts", "notes"}."""
    _free_models("grade")
    import numpy as np
    import cv2

    notes = []
    with Image.open(path) as im:
        img = load_rgb(im)
    img.thumbnail((WORK_SIZE, WORK_SIZE), Image.LANCZOS)
    arr = np.asarray(img)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape

    # --- find the bird ---
    mask, conf, count = find_bird(arr)
    have_bird = mask is not None and mask.sum() > 200
    if have_bird:
        if count > 1:
            notes.append(f"{count} birds found; graded the largest.")
    else:
        notes.append("No bird detected; judged the whole frame, "
                     "and size/placement was left out of the grade.")
        mask = np.ones_like(gray, dtype=bool)

    # --- sharpness: best-focused part of the bird (eye/head usually) ---
    lap = cv2.Laplacian(cv2.GaussianBlur(gray, (3, 3), 0), cv2.CV_64F)
    mean = cv2.blur(lap, (32, 32))
    local_var = np.maximum(cv2.blur(lap * lap, (32, 32)) - mean * mean, 0)
    inner = cv2.erode(mask.astype(np.uint8), np.ones((7, 7), np.uint8), iterations=2) > 0
    if inner.sum() < 500:
        inner = mask
    focus = float(np.percentile(local_var[inner], 90))
    sharp_score = _scale(focus, *SHARP_RANGE, log=True)
    sharp_detail = f"focus measure {focus:.0f}"
    if have_bird:
        sharp_detail = f"bird found ({conf:.0%} sure), " + sharp_detail

    # --- exposure: clipping and brightness on the bird ---
    brightest = arr.max(axis=2)[mask]
    bird_gray = gray[mask]
    hl = float((brightest >= 250).mean())
    sh = float((bird_gray <= 5).mean())
    level = float(bird_gray.mean()) / 255
    frame_hl = float((arr.max(axis=2) >= 250).mean())
    exp_score = 10.0
    exp_score -= min(6, hl * 100 * 1.5)
    exp_score -= min(4, sh * 100 * 0.75)
    if level < 0.30:
        exp_score -= min(4, (0.30 - level) * 15)
    elif level > 0.70:
        exp_score -= min(4, (level - 0.70) * 15)
    if frame_hl > 0.05:
        exp_score -= 1
    exp_score = _clamp(exp_score)
    who = "bird" if have_bird else "frame"
    exp_detail = f"{hl:.1%} of {who} blown out, {sh:.1%} blocked shadows"
    if hl >= 0.01:
        notes.append(f"Highlights clipped on {hl:.1%} of the {who}.")
    if level < 0.30:
        notes.append(f"The {who} is dark.")
    elif level > 0.70:
        notes.append(f"The {who} is bright.")

    # --- noise: estimated in the smooth areas of the frame ---
    g = gray.astype(np.float64)
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float64)
    resp = np.abs(cv2.filter2D(g, -1, k))
    grad = cv2.magnitude(cv2.Sobel(g, cv2.CV_64F, 1, 0), cv2.Sobel(g, cv2.CV_64F, 0, 1))
    flat = grad < np.percentile(grad, 40)
    sigma = float(resp[flat].mean() * math.sqrt(math.pi / 2) / 6)
    noise_score = _scale(sigma, *NOISE_RANGE)
    noise_detail = f"noise level {sigma:.1f}"

    # --- composition: bird size, cut-off edges, placement ---
    comp_score = comp_detail = None
    if have_bird:
        area = float(mask.mean())
        xs, ys = zip(*SIZE_POINTS)
        size_score = float(np.interp(math.log10(max(area, 1e-4)),
                                     [math.log10(x) for x in xs], ys))
        rows, cols = np.where(mask)
        edges = sum([rows.min() <= 2, rows.max() >= h - 3,
                     cols.min() <= 2, cols.max() >= w - 3])
        cx, cy = cols.mean() / w, rows.mean() / h
        spots = [(0.5, 0.5)] + [(x, y) for x in (1 / 3, 2 / 3) for y in (1 / 3, 2 / 3)]
        d = min(math.hypot(cx - x, cy - y) for x, y in spots)
        comp_score = _clamp(size_score - min(4, edges * 1.5) - min(3, max(0, d - 0.2) * 10))
        comp_detail = f"bird fills {area:.1%} of frame"
        if edges:
            comp_detail += f", touches {edges} edge{'s' if edges > 1 else ''}"
            notes.append("The bird touches the frame edge; check for a cut-off tail, wing or feet.")
        if area < 0.01:
            notes.append("The bird is very small in the frame.")

    # --- overall look: background separation + two scoring models ---
    look_parts, look_bits = [], []
    if have_bird:
        bg = ~(cv2.dilate(mask.astype(np.uint8), np.ones((15, 15), np.uint8)) > 0)
        if bg.sum() > 1000:
            bg_sharp = float(np.percentile(local_var[bg], 50))
            ratio = focus / (bg_sharp + 1)
            look_parts.append(_scale(ratio, *SEPARATION_RANGE, log=True))
            look_bits.append(f"separation {ratio:.0f}x")
    try:
        import torchvision.transforms.functional as TF
        # The scoring models get a 1024-px copy. TOPIQ works on the image at
        # whatever size it's given, and at 2000 px it needs ~1.7 GB more memory
        # (measured) -- enough to get killed on a 7-8 GB machine. 1024 px also
        # matches the size of the photos TOPIQ was trained on (KonIQ, 1024x768).
        score_img = img.copy()
        score_img.thumbnail((IQA_SIZE, IQA_SIZE), Image.LANCZOS)
        tensor = TF.to_tensor(score_img).unsqueeze(0)
        del score_img
        aes = _iqa_score("laion_aes", tensor)
        tq = _iqa_score("topiq_nr", tensor)
        look_parts += [_scale(aes, *AESTHETIC_RANGE), _scale(tq, *TOPIQ_RANGE)]
        look_bits += [f"aesthetic {aes:.2f}", f"TOPIQ {tq:.2f}"]
    except Exception as e:
        notes.append(f"Scoring models unavailable ({type(e).__name__}: {str(e)[:200]}).")
    look_score = sum(look_parts) / len(look_parts) if look_parts else None

    # --- EXIF warnings (notes only; they don't change the number) ---
    try:
        ex = _exif_numbers(path)
        fl = ex["focal35"] or ex["focal"]
        if ex["exposure"] and fl and ex["exposure"] > 1 / fl:
            notes.append(f"Shutter {format_shutter(ex['exposure'])} at {fl:g}mm is slower "
                         "than 1/focal length; if it's soft, suspect motion or shake.")
        if ex["iso"] and ex["iso"] >= 6400:
            notes.append(f"ISO {ex['iso']:g} is high; some noise is expected.")
    except Exception:
        pass

    # --- combine ---
    parts = [
        ("sharpness", "Subject sharpness", sharp_score, sharp_detail),
        ("exposure", "Exposure", exp_score, exp_detail),
        ("noise", "Noise", noise_score, noise_detail),
        ("composition", "Size & placement", comp_score, comp_detail),
        ("look", "Overall look", look_score, ", ".join(look_bits)),
    ]
    used = [(GRADE_WEIGHTS[k], s) for k, _l, s, _d in parts if s is not None]
    total_w = sum(wt for wt, _s in used)
    grade = _clamp(sum(wt * s for wt, s in used) / total_w)
    if SHARPNESS_CAP is not None and grade > sharp_score + SHARPNESS_CAP:
        grade = sharp_score + SHARPNESS_CAP
        notes.insert(0, "Grade capped because the subject isn't sharp.")
    return {"grade": grade,
            "parts": [(label, s, d) for _k, label, s, d in parts],
            "notes": notes}


# ---------- Bird identification (BioCLIP 2) ----------
# Optional list of the birds in your area, one name per line, common or
# scientific (e.g. "White Ibis" or "Eudocimus albus"). Lines starting with #
# are ignored. Without it, every bird species in the world is considered.
REGION_LIST = MODEL_DIR / "region_birds.txt"
ID_UNSURE_BELOW = 0.50          # below this, the answer is flagged "uncertain"
ID_MAX_BIRDS = 6                # most birds to identify in one photo
ID_PADDING = 0.15               # extra margin around each bird when cropping
ID_MIN_SIZE = 40                # pixels; smaller birds are skipped


BIRD_CACHE = MODEL_DIR / "bioclip_birds.pt"   # birds-only species list, built once

# Below this much RAM, unload the grading models before bird ID (and vice versa)
# so both sets never sit in memory at once. Costs a few seconds per switch.
LOW_MEMORY_GB = 12


def find_exiftool():
    """Locate ExifTool. Apps started from the Dock, a desktop icon or a
    Start-menu shortcut may not see the full PATH, so also look where
    Homebrew and the installers put it."""
    found = shutil.which("exiftool")
    if found:
        return found
    if os.name == "nt":
        places = [os.path.join(b, sub, "exiftool.exe")
                  for b in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", "")) if b
                  for sub in (r"Programs\ExifTool", "ExifTool")]
    else:
        places = ["/opt/homebrew/bin/exiftool", "/usr/local/bin/exiftool",
                  "/opt/local/bin/exiftool", "/usr/bin/exiftool"]
    for exe in places:
        if os.path.isfile(exe) and os.access(exe, os.X_OK):
            return exe
    return None
    return None


def _ram_gb():
    """Installed memory in GB (Linux, Mac and Windows)."""
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (ValueError, OSError, AttributeError):
        pass                            # Windows has no sysconf
    try:
        import ctypes

        class MemStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        m = MemStatus()
        m.dwLength = ctypes.sizeof(MemStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.ullTotalPhys / 2**30
    except Exception:
        pass
    return 64.0                         # unknown: assume plenty


def _free_models(job):
    """On low-memory machines, drop the other job's models before loading ours."""
    if _ram_gb() >= LOW_MEMORY_GB:
        return
    if job == "id":       # drop the pyiqa scoring models (keys like ("topiq_nr", "cpu"))
        drop = [k for k in _models if isinstance(k, tuple) and k[0] != "bioclip"]
    else:                 # grading: drop BioCLIP
        drop = [k for k in _models if isinstance(k, tuple) and k[0] == "bioclip"]
    for k in drop:
        del _models[k]
    if drop:
        import gc
        gc.collect()


def _bird_classifier(device):
    """BioCLIP 2, narrowed to birds (and to your regional list, if present).

    BioCLIP's full species list is 2.66 GB and covers ~all life; loading it
    whole needs more memory than a 7-8 GB machine can spare. So the first run
    reads it memory-mapped, keeps only the birds, and saves that small subset
    to BIRD_CACHE. Every run after that loads just the birds.
    """
    key = ("bioclip", device)
    if key not in _models:
        import numpy as np
        import torch
        from bioclip import TreeOfLifeClassifier

        class BirdOnlyClassifier(TreeOfLifeClassifier):
            def _birds(self):
                if getattr(self, "_bird_data", None) is None:
                    cached = None
                    if BIRD_CACHE.exists():
                        try:
                            cached = torch.load(BIRD_CACHE, weights_only=False)
                            if cached.get("model") != self.model_str:
                                cached = None
                        except Exception:
                            cached = None
                    if cached is None:
                        import json
                        names_path = self.get_cached_datafile("embeddings/txt_emb_species.json")
                        with open(names_path, encoding="utf-8") as fd:
                            all_names = json.load(fd)
                        idx = [i for i, n in enumerate(all_names)
                               if len(n[0]) > 2 and n[0][2] == "Aves"]
                        names = [all_names[i] for i in idx]
                        del all_names
                        emb_path = self.get_cached_datafile("embeddings/txt_emb_species.npy")
                        full = np.load(emb_path, mmap_mode="r")      # stays on disk
                        emb = torch.from_numpy(np.ascontiguousarray(full[:, idx]))
                        del full
                        cached = {"model": self.model_str, "emb": emb, "names": names}
                        MODEL_DIR.mkdir(exist_ok=True)
                        torch.save(cached, BIRD_CACHE)
                    self._bird_data = cached
                return self._bird_data

            def get_txt_emb(self):
                return self._birds()["emb"]

            def get_txt_names(self):
                return self._birds()["names"]

        clf = BirdOnlyClassifier(device=device)
        note = "Considering every bird species worldwide."
        if REGION_LIST.exists():
            data = clf.get_label_data()
            names = {ln.strip().lower() for ln in REGION_LIST.read_text().splitlines()
                     if ln.strip() and not ln.lstrip().startswith("#")}
            regional = (data["species"].str.lower().isin(names)
                        | data["common_name"].str.lower().isin(names))
            if regional.sum() >= 5:
                clf.apply_filter(regional.tolist())
                note = f"Limited to your regional list ({int(regional.sum())} species)."
            else:
                note = ("Regional list matched fewer than 5 species, "
                        "so every bird species worldwide was considered.")
        _models[key] = (clf, note)
    return _models[key]


def _classify(crops, k=3):
    from bioclip import Rank
    devices = [_device(), "cpu"] if _device() != "cpu" else ["cpu"]
    for dev in devices:
        try:
            clf, note = _bird_classifier(dev)
            return clf.predict(crops, Rank.SPECIES, k=k), note
        except Exception:
            if dev == "cpu":
                raise


def _nice(name):
    """Bird-name capitals: 'west indian woodpecker' -> 'West Indian Woodpecker'.
    Only the first letter of each word, so 'Red-bellied' keeps its lowercase b."""
    name = (name or "").strip()
    if not name:
        return "(no common name)"
    return " ".join(w[:1].upper() + w[1:] for w in name.split())


def identify_birds(path):
    """Identify each bird in the photo. Returns {"birds": [...], "notes": [...]}."""
    _free_models("id")
    import numpy as np

    with Image.open(path) as im:
        full = load_rgb(im)
    small = full.copy()
    small.thumbnail((WORK_SIZE, WORK_SIZE), Image.LANCZOS)
    scale = full.width / small.width
    W, H = full.size

    notes = []
    res = _detect_birds(np.asarray(small))
    boxes = []
    masks = None
    if res.boxes is not None and len(res.boxes):
        xyxy = res.boxes.xyxy.cpu().numpy() * scale
        if res.masks is not None:
            masks = res.masks.data.cpu().numpy() > 0.5
        order = sorted(range(len(xyxy)),
                       key=lambda i: -(xyxy[i][2] - xyxy[i][0]) * (xyxy[i][3] - xyxy[i][1]))
        for i in order:
            x1, y1, x2, y2 = xyxy[i]
            if min(x2 - x1, y2 - y1) < ID_MIN_SIZE:
                continue
            boxes.append(((x1, y1, x2, y2), int(i)))
        if len(boxes) > ID_MAX_BIRDS:
            notes.append(f"{len(boxes)} birds found; identified the {ID_MAX_BIRDS} largest.")
            boxes = boxes[:ID_MAX_BIRDS]

    crops, where = [], []
    if boxes:
        blurred = None
        if masks is not None and len(masks) > 1:
            from PIL import ImageFilter
            blurred = full.filter(ImageFilter.GaussianBlur(30))
        across, down = [], []
        for (x1, y1, x2, y2), idx in boxes:
            src = full
            if blurred is not None:
                # Blur out any *other* bird inside this crop so only one is judged
                others = np.zeros(masks.shape[1:], dtype=bool)
                for j in range(len(masks)):
                    if j != idx:
                        others |= masks[j]
                others &= ~masks[idx]
                if others.any():
                    m = Image.fromarray(others.astype(np.uint8) * 255).resize(full.size)
                    src = Image.composite(blurred, full, m)
            pw, ph = (x2 - x1) * ID_PADDING, (y2 - y1) * ID_PADDING
            crops.append(src.crop((max(0, int(x1 - pw)), max(0, int(y1 - ph)),
                                   min(W, int(x2 + pw)), min(H, int(y2 + ph)))))
            cx, cy = (x1 + x2) / 2 / W, (y1 + y2) / 2 / H
            across.append("left" if cx < 0.4 else "right" if cx > 0.6 else "center")
            down.append("upper" if cy < 0.4 else "lower" if cy > 0.6 else "middle")
        if len(boxes) == 1:
            where = [""]
        elif len(set(across)) == len(across):
            where = across
        else:
            where = [("center" if (d, a) == ("middle", "center") else f"{d} {a}")
                     for d, a in zip(down, across)]
            if len(set(where)) < len(where):   # still ambiguous: just number them
                where = [f"#{i + 1}" for i in range(len(where))]
    else:
        notes.append("No bird detected; identified the whole frame instead.")
        crops, where = [full], [""]

    preds, region_note = _classify(crops, k=3)
    notes.append(region_note)

    by_image = {}
    for p in preds:
        by_image.setdefault(str(p["file_name"]), []).append(p)
    birds = []
    for i, spot in enumerate(where):
        guesses = sorted(by_image.get(str(i), []), key=lambda p: -p["score"])
        birds.append({
            "where": spot,
            "guesses": [(_nice(p.get("common_name")), p.get("species", ""), float(p["score"]))
                        for p in guesses],
        })
    return {"birds": birds, "notes": notes}


def format_id_report(result):
    lines = ["Bird ID (BioCLIP 2)", ""]
    for n, bird in enumerate(result["birds"], 1):
        label = f"Bird {n}" + (f" ({bird['where']})" if bird["where"] else "")
        if len(result["birds"]) == 1:
            label = "Bird" + (f" ({bird['where']})" if bird["where"] else "")
        if not bird["guesses"]:
            lines.append(f"  {label}: no answer")
            continue
        name, sci, score = bird["guesses"][0]
        name = sci if name == "(no common name)" else name
        flag = "   (uncertain)" if score < ID_UNSURE_BELOW else ""
        lines.append(f"  {label}: {name}  {score:.0%}{flag}")
        lines.append(f"      {sci}")
        others = ", ".join(f"{sci2 if nm == '(no common name)' else nm} {sc:.0%}"
                           for nm, sci2, sc in bird["guesses"][1:])
        if others:
            lines.append(f"      also possible: {others}")
        lines.append("")
    lines.extend(f"• {n}" for n in result["notes"])
    return "\n".join(lines).rstrip()


def format_grade_report(result):
    grade = round(result["grade"], 1)          # label matches the number shown
    label = next(text for low, text in GRADE_LABELS if grade >= low)
    lines = [f"Grade: {grade:.1f} / 10   {label}", ""]
    for label, score, detail in result["parts"]:
        if score is None:
            lines.append(f"  {label:<18} —    (not graded)")
        else:
            lines.append(f"  {label:<18} {score:4.1f}  ({detail})")
    if result["notes"]:
        lines.append("")
        lines.extend(f"• {n}" for n in result["notes"])
    return "\n".join(lines)


# ---------- Background worker processes ----------
# Grading and bird ID each run in their own process. On a low-memory machine
# the app ends the other job's process before starting one, and Linux gets
# every byte back when a process exits -- no relying on garbage collection.
def _run_grade(path):
    result = grade_photo(path)
    return {"report": format_grade_report(result), "grade": round(result["grade"], 1)}


def _run_id(path):
    result = identify_birds(path)
    birds = []
    for bird in result["birds"]:
        if bird["guesses"]:
            name, sci, _score = bird["guesses"][0]
            birds.append((None if name == "(no common name)" else name, sci))
    return {"report": format_id_report(result), "birds": birds}


_JOB_FUNCS = {"grade": _run_grade, "id": _run_id}


# ---------- The Grumpy menu (label, window title, message) ----------
GRUMPY_MENU = [
    ("Get Me a Coffee", "Coffee",
     "Brewing…\n\nEstimated time: longer than a Windows update."),
    ("Really Bad Day", "Really Bad Day",
     "Go look at a bird.\n\nDoctor's orders."),
    ("I Need Jim Beam", "Jim Beam",
     "Not until the photos are graded, soldier."),
]


# ---------- Outing notes ----------
class NotesWindow(tk.Toplevel):
    """A plain-text notebook for an outing, kept beside the main window.

    Lives in a .txt file (normally in the outing folder), saves itself a moment
    after each change once it has a name, and can be reopened and added to later."""

    AUTOSAVE_MS = 1500

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.path = None
        self._autosave_job = None
        self.configure(bg=BG)
        self.minsize(420, 320)
        # Where the user last put it this session; otherwise the upper-right
        # corner inside the main window, so it opens on the same monitor even
        # with two screens. The user can drag it anywhere from there.
        app.update_idletasks()
        if app.notes_geometry:
            self.geometry(app.notes_geometry)
        else:
            ax, ay = app.winfo_rootx(), app.winfo_rooty()
            aw, ah = app.winfo_width(), app.winfo_height()
            w = max(420, min(560, aw - 40))
            h = max(320, min(640, ah - 80))
            x = max(ax, ax + aw - w - 20)
            y = ay + 40
            self.geometry(f"{w}x{h}+{x}+{y}")
        self.protocol("WM_DELETE_WINDOW", self.close)

        bar = tk.Frame(self, bg=BG)
        bar.pack(side="top", fill="x", padx=12, pady=(12, 8))
        RoundButton(bar, "Add This Photo", self.add_photo_line, width=150).pack(side="left")
        RoundButton(bar, "Save", self.save, width=90).pack(side="left", padx=(8, 0))
        self.status = tk.Label(bar, text="", bg=BG, fg=MUTED, font=FONT)
        self.status.pack(side="right")

        box = tk.Frame(self, bg=BG, highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        sb = tk.Scrollbar(box, orient="vertical")
        sb.pack(side="right", fill="y")
        self.text = tk.Text(box, font=FONT, fg=TEXT, bg=BG, wrap="word", undo=True,
                            relief="flat", padx=12, pady=10, spacing1=2, spacing3=2,
                            highlightthickness=0, yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.configure(command=self.text.yview)
        app._add_text_menu(self.text, copy_all=self._copy_all)
        self.text.bind("<<Modified>>", self._on_modified)
        mod = "Command" if app.tk.call("tk", "windowingsystem") == "aqua" else "Control"
        for k in ("s", "S"):
            self.bind(f"<{mod}-{k}>", lambda e: (self.save(), "break")[1])
        self._set_title()

    # --- helpers ---
    def _set_title(self):
        name = os.path.basename(self.path) if self.path else "Untitled notes"
        self.title(f"Notes  ·  {name}")

    def _has_text(self):
        return bool(self.text.get("1.0", "end-1c").strip())

    def _copy_all(self):
        content = self.text.get("1.0", "end-1c")
        if content.strip():
            self.clipboard_clear()
            self.clipboard_append(content)
            self.update()

    def _start_dir(self):
        if self.path:
            return os.path.dirname(self.path)
        if self.app.image_path:
            return outing_folder(self.app.image_path)
        return os.path.expanduser("~")

    def _load(self, content, path):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self.path = path
        self._set_title()

    def _on_modified(self, _event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self.path:
            if self._autosave_job:
                self.after_cancel(self._autosave_job)
            self.status.config(text="Editing…")
            self._autosave_job = self.after(self.AUTOSAVE_MS, self._write)
        elif self._has_text():
            self.status.config(text="Not saved yet")

    def _write(self):
        """Write the notes to self.path. Returns True when they're safely on disk."""
        self._autosave_job = None
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(self.text.get("1.0", "end-1c").rstrip("\n") + "\n")
        except OSError as e:
            self.status.config(text="Not saved!")
            messagebox.showerror("Notes", f"Couldn't save the notes:\n{e}", parent=self)
            return False
        self.status.config(text=f"Saved ✓ {datetime.datetime.now():%H:%M}")
        return True

    def _settle_unsaved(self, doing):
        """Before replacing or closing unnamed notes, offer to save them.
        Returns False if the person cancels."""
        if self.path:
            if self._autosave_job:
                self.after_cancel(self._autosave_job)
                return self._write()
            return True
        if not self._has_text():
            return True
        answer = messagebox.askyesnocancel(
            "Notes", f"These notes haven't been saved. Save them before {doing}?", parent=self)
        if answer is None:
            return False
        return self.save_as() if answer else True

    # --- File menu actions ---
    def new_notes(self):
        if self._settle_unsaved("starting new notes"):
            self._load("", None)
            self.status.config(text="")
            self.text.focus_set()

    def open_notes(self):
        if not self._settle_unsaved("opening other notes"):
            return
        path = filedialog.askopenfilename(
            parent=self, title="Open Notes", initialdir=self._start_dir(),
            filetypes=[("Text files", "*.txt *.TXT"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                content = f.read()
        except OSError as e:
            messagebox.showerror("Open Notes", f"Couldn't open the notes:\n{e}", parent=self)
            return
        self._load(content, path)
        self.status.config(text="Opened")
        self.text.see("end")
        self.text.mark_set("insert", "end-1c")
        self.text.focus_set()

    def save(self):
        if not self.path:
            return self.save_as()
        if self._autosave_job:
            self.after_cancel(self._autosave_job)
        return self._write()

    def save_as(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="Save Notes As", initialdir=self._start_dir(),
            initialfile=(os.path.basename(self.path) if self.path
                         else default_notes_name(self.app.image_path)),
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path:
            return False
        self.path = path
        self._set_title()
        return self._write()

    def close(self):
        if self._settle_unsaved("closing"):
            self.app.notes_geometry = self.geometry()   # reopen where it was left
            self.app.notes = None
            self.destroy()
            return True
        return False

    # --- one line per photo ---
    def add_photo_line(self):
        app = self.app
        if not app.image_path:
            messagebox.showinfo("Add This Photo", "Open a photograph first.", parent=self)
            return
        when, shutter, fnum = photo_log_facts(app.image_path)
        commons = [c or l for c, l in app.known_birds()]
        grade = app.known_grade()
        raw = app.raw_var.get().strip()
        parts = [os.path.basename(app.image_path)]
        if raw:
            parts.append(raw)
        if commons:
            parts.append(", ".join(dict.fromkeys(commons)))
        if grade is not None:
            parts.append(f"{grade:.1f}")
        gear = " ".join(x for x in (shutter, fnum) if x)
        if gear:
            parts.append(gear)
        line = (f"{when}  " if when else "") + " · ".join(parts)
        before = self.text.get("1.0", "end-1c")
        lead = "" if not before or before.endswith("\n") else "\n"
        self.text.insert("end", f"{lead}{line}\n")
        self.text.see("end")
        self.text.mark_set("insert", "end-1c")
        self.text.focus_set()


# ---------- Main app ----------
class ExifInspector(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Grumpy Vet EXIF Inspector  v{VERSION}")
        self.configure(bg=BG)

        # Open large: about 85% of the screen, centered
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1400, int(sw * 0.85)), min(1050, int(sh * 0.88))
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 3)}")
        self.minsize(820, 680)

        self.image_path = None
        self.src_img = None      # full photo (downsized copy) for redraws
        self.photo = None
        self.tag_checks = []     # (CircleCheck, name, value) for every tag in the photo
        self._redraw_job = None
        self._busy = set()              # jobs running: "grade", "id"
        self._job_q = queue.Queue()     # results come back from background jobs
        self._pools = {}                # one worker process per job type
        self._pool_lock = threading.Lock()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._sections = {}             # grade / ID reports shown under the EXIF lines
        self._results = {}              # grade number and bird names, for Save to Photo
        self.notes = None               # the outing notes window, when open
        self.notes_geometry = None      # where the notes window was last left

        # Bottom first so it always keeps its space; top gets the rest
        self._build_menus()
        self._build_bottom()
        tk.Frame(self, bg=BORDER, height=1).pack(side="bottom", fill="x")
        self._build_top()

    # --- menus ---
    def _build_menus(self):
        mac = self.tk.call("tk", "windowingsystem") == "aqua"
        mod, key = ("Command", "Cmd") if mac else ("Control", "Ctrl")
        bar = tk.Menu(self)

        file_m = tk.Menu(bar, tearoff=0)
        file_m.add_command(label="Open Photograph…", accelerator=f"{key}+O",
                           command=self.open_photo)
        file_m.add_separator()
        file_m.add_command(label="New Notes", command=lambda: self._notes_do("new_notes"))
        file_m.add_command(label="Open Notes…", command=lambda: self._notes_do("open_notes"))
        file_m.add_command(label="Save Notes", accelerator=f"{key}+S (in Notes)",
                           command=lambda: self._notes_do("save"))
        file_m.add_command(label="Save Notes As…", command=lambda: self._notes_do("save_as"))
        file_m.add_command(label="Show Notes", command=lambda: self._notes_do(None))
        if not mac:                                 # the Mac has Quit in its app menu
            file_m.add_separator()
            file_m.add_command(label="Quit", command=self._on_close)
        bar.add_cascade(label="File", menu=file_m)

        grumpy = tk.Menu(bar, tearoff=0)
        for label, title, msg in GRUMPY_MENU:
            grumpy.add_command(label=label,
                               command=lambda t=title, m=msg: messagebox.showinfo(t, m))
        bar.add_cascade(label="Grumpy", menu=grumpy)

        help_m = tk.Menu(bar, name="help", tearoff=0)
        help_m.add_command(label="About Grumpy Vet EXIF Inspector", command=self.show_about)
        bar.add_cascade(label="Help", menu=help_m)

        self.config(menu=bar)
        for k in ("o", "O"):
            self.bind(f"<{mod}-{k}>", lambda e: (self.open_photo(), "break")[1])

    def _notes_do(self, action):
        """Open the notes window if needed, bring it forward, then do the action."""
        if self.notes is None or not self.notes.winfo_exists():
            self.notes = NotesWindow(self)
        self.notes.deiconify()
        self.notes.lift()
        self.notes.focus_set()
        if action:
            getattr(self.notes, action)()

    def show_about(self):
        messagebox.showinfo(
            "About",
            f"Grumpy Vet EXIF Inspector  v{VERSION}\n\n"
            "Reads a bird photo's EXIF, grades it 1 to 10, names the bird, "
            "saves the results into the photo, and keeps notes for the outing.\n\n"
            "Made by a Grumpy Army Vet, with Claude as the second pair of hands.\n\n"
            "Standing on the shoulders of: BioCLIP 2 (Imageomics), YOLO11 "
            "(Ultralytics), pyiqa (LAION aesthetics, TOPIQ), ExifTool (Phil "
            "Harvey), Pillow and Python.\n\n"
            "MIT License\n"
            "github.com/Grumpy-Army-Vet/grumpy-vet-exif-inspector")

    # --- layout ---
    def _build_top(self):
        top = tk.Frame(self, bg=BG)
        top.pack(side="top", fill="both", expand=True, padx=10, pady=(18, 18))

        # Checkboxes on the right, fixed width, scrolls vertically
        right = tk.Frame(top, bg=BG)
        right.pack(side="right", fill="y", padx=(32, 10))
        tk.Label(right, text="Select EXIF Data", bg=BG, fg=TEXT,
                 font=FONT_BOLD).pack(anchor="w", pady=(0, 6))
        self.check_scroll = ScrollFrame(right, width=CHECK_PANEL_W)
        self.check_scroll.pack(fill="both", expand=True)
        panel = self.check_scroll.inner

        self.select_all = CircleCheck(panel, "Select all tags", False,
                                      command=self._toggle_all_tags)
        self.select_all.pack(anchor="w", pady=(0, 5))
        tk.Frame(panel, bg=BORDER, height=1).pack(fill="x", pady=(6, 6), padx=(0, 8))
        self.tag_panel = tk.Frame(panel, bg=BG)
        self.tag_panel.pack(fill="x", anchor="w")
        self._show_tag_placeholder("Open a photograph to list its tags.")

        # Photo viewer on the left, takes all remaining space
        left = tk.Frame(top, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        RoundButton(left, "Open Photograph", self.open_photo,
                    width=200).pack(side="bottom", fill="x", pady=(8, 0))
        self.img_canvas = tk.Canvas(left, width=IMG_W, height=IMG_H, bg=BG,
                                    highlightthickness=0)
        self.img_canvas.pack(fill="both", expand=True)
        self.img_canvas.bind("<Configure>", self._schedule_redraw)

    def _build_bottom(self):
        bottom = tk.Frame(self, bg=BG)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(18, 10))

        tk.Label(bottom, text="Metadata Output", bg=BG, fg=TEXT,
                 font=FONT_BOLD).pack(anchor="w", pady=(0, 10))

        btns = tk.Frame(bottom, bg=BG)
        btns.pack(side="bottom", fill="x", pady=(10, 0))  # reserve space first

        save_row = tk.Frame(bottom, bg=BG)
        save_row.pack(side="bottom", fill="x", pady=(10, 0))
        tk.Label(save_row, text="Raw file:", bg=BG, fg=TEXT, font=FONT).pack(side="left")
        self.raw_var = tk.StringVar()
        raw_entry = tk.Entry(save_row, textvariable=self.raw_var, font=FONT, fg=TEXT,
                             bg=BG, relief="flat", highlightthickness=1,
                             highlightbackground=BORDER, highlightcolor=BORDER)
        raw_entry.pack(side="left", fill="x", expand=True, padx=(10, 10), ipady=6)
        self._add_entry_menu(raw_entry)
        self.save_status = tk.Label(save_row, text="", bg=BG, fg=TEXT, font=FONT)
        RoundButton(save_row, "Save to Photo", self.save_to_photo,
                    width=170).pack(side="right")
        RoundButton(save_row, "Copy Caption", self.copy_caption,
                    width=170).pack(side="right", padx=(0, 8))
        self.save_status.pack(side="right", padx=(0, 10))

        # Output box with its own vertical scrollbar
        box = tk.Frame(bottom, bg=BG, highlightthickness=1,
                       highlightbackground=BORDER)
        box.pack(fill="both", expand=True)
        out_bar = tk.Scrollbar(box, orient="vertical")
        out_bar.pack(side="right", fill="y")
        self.output = tk.Text(
            box, height=8, font=FONT, fg=TEXT, bg=BG, wrap="word",
            relief="flat", padx=14, pady=10, spacing1=2, spacing3=2,
            highlightthickness=0, yscrollcommand=out_bar.set,
        )
        self.output.pack(side="left", fill="both", expand=True)
        out_bar.configure(command=self.output.yview)
        for tag in ("grade", "id", "caption"):                   # lines up the columns
            self.output.tag_configure(tag, font="TkFixedFont")
        self._add_text_menu(self.output)

        buttons = [("Generate Output", self.generate), ("Grade Photo", self.grade),
                   ("Identify Bird", self.identify), ("Copy All", self.copy_all),
                   ("Clear All", self.clear_all)]
        for i, (label, cmd) in enumerate(buttons):
            btns.columnconfigure(i, weight=1, uniform="b")
            pad = (0, 4) if i == 0 else (4, 0) if i == len(buttons) - 1 else 4
            RoundButton(btns, label, cmd).grid(row=0, column=i, sticky="ew", padx=pad)

    # --- right-click menu and shortcuts for a text box ---
    def _add_text_menu(self, text, copy_all=None):
        mac = self.tk.call("tk", "windowingsystem") == "aqua"
        mod = "Command" if mac else "Control"
        key = "Cmd" if mac else "Ctrl"

        menu = tk.Menu(text, tearoff=0)
        menu.add_command(label="Cut", accelerator=f"{key}+X",
                         command=lambda: text.event_generate("<<Cut>>"))
        menu.add_command(label="Copy", accelerator=f"{key}+C",
                         command=lambda: text.event_generate("<<Copy>>"))
        menu.add_command(label="Paste", accelerator=f"{key}+V",
                         command=lambda: text.event_generate("<<Paste>>"))
        menu.add_separator()
        menu.add_command(label="Select All", accelerator=f"{key}+A",
                         command=lambda: self._select_all(text))
        menu.add_command(label="Copy All", command=copy_all or self.copy_all)
        menu.add_separator()
        menu.add_command(label="Clear Text",
                         command=lambda: text.delete("1.0", "end"))

        def popup(event):
            text.focus_set()
            has_sel = bool(text.tag_ranges("sel"))
            try:
                has_clip = bool(self.clipboard_get())
            except tk.TclError:
                has_clip = False
            has_text = bool(text.get("1.0", "end").strip())
            menu.entryconfigure("Cut", state="normal" if has_sel else "disabled")
            menu.entryconfigure("Copy", state="normal" if has_sel else "disabled")
            menu.entryconfigure("Paste", state="normal" if has_clip else "disabled")
            for item in ("Select All", "Copy All", "Clear Text"):
                menu.entryconfigure(item, state="normal" if has_text else "disabled")
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"

        # Right-click is button 2 or 3 on a Mac (depends on the Tk version), plus
        # Control-click; on Linux it's button 3 (button 2 is the middle button).
        buttons = ["<Button-2>", "<Button-3>", "<Control-Button-1>"] if mac else ["<Button-3>"]
        for b in buttons:
            text.bind(b, popup)

        # Select All: Tk's default on Linux is Ctrl+/, and Ctrl+A jumps to line start
        for k in ("a", "A"):
            text.bind(f"<{mod}-{k}>", lambda e: self._select_all(text))

    def _add_entry_menu(self, entry):
        """Right-click Cut / Copy / Paste / Select All / Clear for a one-line box."""
        mac = self.tk.call("tk", "windowingsystem") == "aqua"
        key = "Cmd" if mac else "Ctrl"
        menu = tk.Menu(entry, tearoff=0)
        menu.add_command(label="Cut", accelerator=f"{key}+X",
                         command=lambda: entry.event_generate("<<Cut>>"))
        menu.add_command(label="Copy", accelerator=f"{key}+C",
                         command=lambda: entry.event_generate("<<Copy>>"))
        menu.add_command(label="Paste", accelerator=f"{key}+V",
                         command=lambda: entry.event_generate("<<Paste>>"))
        menu.add_separator()
        menu.add_command(label="Select All",
                         command=lambda: (entry.select_range(0, "end"), entry.icursor("end")))
        menu.add_command(label="Clear", command=lambda: entry.delete(0, "end"))

        def popup(event):
            entry.focus_set()
            has_sel = entry.selection_present()
            try:
                has_clip = bool(self.clipboard_get())
            except tk.TclError:
                has_clip = False
            has_text = bool(entry.get())
            menu.entryconfigure("Cut", state="normal" if has_sel else "disabled")
            menu.entryconfigure("Copy", state="normal" if has_sel else "disabled")
            menu.entryconfigure("Paste", state="normal" if has_clip else "disabled")
            for item in ("Select All", "Clear"):
                menu.entryconfigure(item, state="normal" if has_text else "disabled")
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"

        buttons = ["<Button-2>", "<Button-3>", "<Control-Button-1>"] if mac else ["<Button-3>"]
        for b in buttons:
            entry.bind(b, popup)

    @staticmethod
    def _select_all(text):
        text.tag_add("sel", "1.0", "end-1c")
        text.mark_set("insert", "end-1c")
        text.see("insert")
        return "break"

    # --- tag checkbox list ---
    def _show_tag_placeholder(self, msg):
        for child in self.tag_panel.winfo_children():
            child.destroy()
        self.tag_checks = []
        tk.Label(self.tag_panel, text=msg, bg=BG, fg=MUTED, font=FONT,
                 wraplength=CHECK_PANEL_W - 20, justify="left").pack(anchor="w", pady=5)

    def _load_tag_checks(self, tags):
        for child in self.tag_panel.winfo_children():
            child.destroy()
        self.tag_checks = []
        self.select_all.set(False)
        if not tags:
            self._show_tag_placeholder("This photo has no EXIF tags.")
            return
        for _key, name, value in tags:
            cb = CircleCheck(self.tag_panel, name, False)
            cb.pack(anchor="w", pady=3)
            self.tag_checks.append((cb, name, value))
        self.check_scroll.scroll_to_top()

    def _reload_tags_keep_checks(self):
        ticked = {name for cb, name, _v in self.tag_checks if cb.get()}
        self._load_tag_checks(read_all_tags(self.image_path))
        for cb, name, _v in self.tag_checks:
            if name in ticked or name in SAVED_FIELDS:
                cb.set(True)

    def _toggle_all_tags(self, state):
        for cb, _n, _v in self.tag_checks:
            cb.set(state)

    # --- image display ---
    def _round_corners(self, img):
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, img.width - 1, img.height - 1), IMG_RADIUS, fill=255)
        out = Image.new("RGB", img.size, BG)
        out.paste(img, (0, 0), mask)
        return out

    def _schedule_redraw(self, _event=None):
        # Debounce so dragging the window edge stays smooth
        if self._redraw_job:
            self.after_cancel(self._redraw_job)
        self._redraw_job = self.after(60, self._redraw)

    def _redraw(self):
        self._redraw_job = None
        c = self.img_canvas
        w, h = c.winfo_width(), c.winfo_height()
        if w < 20 or h < 20:
            return
        c.delete("all")
        if self.src_img is None:
            img = self._round_corners(Image.new("RGB", (w, h), "#eeeeee"))
            self.photo = ImageTk.PhotoImage(img)
            c.create_image(0, 0, image=self.photo, anchor="nw")
            c.create_text(w // 2, h // 2, text="No photograph loaded",
                          fill=MUTED, font=FONT)
            return
        # Show the whole photo (no cropping), centered in the viewer
        img = self._round_corners(ImageOps.contain(self.src_img, (w, h), Image.LANCZOS))
        self.photo = ImageTk.PhotoImage(img)
        c.create_image(w // 2, h // 2, image=self.photo, anchor="center")

    # --- actions ---
    def open_photo(self):
        path = filedialog.askopenfilename(
            title="Open Photograph",
            filetypes=[("Images", IMAGE_PATTERNS),
                       ("All files", "*.*")])
        if not path:
            return
        try:
            with Image.open(path) as img:
                img = load_rgb(img)
                img.thumbnail((2400, 2400), Image.LANCZOS)  # keeps resizing quick
        except Exception as e:
            messagebox.showerror("Open Photograph", f"Could not open image:\n{e}")
            return
        self.image_path = path
        self.src_img = img
        self._results = {}
        saved = read_saved_line(path)
        m = re.search(r"Raw:\s*([^;]+)", saved)
        self.raw_var.set(m.group(1).strip() if m else "")
        self.save_status.config(text="Saved earlier" if saved.startswith("Grade:")
                                or "Bird:" in saved else "")
        if not m:                             # suggest the matching NEF, if there's one
            raw = find_raw_for(path)
            if raw:
                self.raw_var.set(raw)
                if not self.save_status.cget("text"):
                    self.save_status.config(text="Raw file found in NEF folder")
        # Say which photo this is: in the title bar, and atop the output
        self.title(f"Grumpy Vet EXIF Inspector  v{VERSION}  ·  {os.path.basename(path)}")
        self._redraw()
        try:
            self._load_tag_checks(read_all_tags(path))
        except Exception as e:
            self._show_tag_placeholder(f"Could not read tags: {e}")
        self.generate()

    def generate(self):
        if not self.image_path:
            messagebox.showinfo("Generate Output", "Open a photograph first.")
            return
        lines = [f"File: {os.path.basename(self.image_path)}",
                 f"Folder: {os.path.dirname(self.image_path)}", ""]
        lines += [f"{name}: {value}" for cb, name, value in self.tag_checks if cb.get()]
        self._sections = {}
        self.output.delete("1.0", "end")
        self.output.insert("1.0", "\n".join(lines))

    # --- grading and identification (run in the background) ---
    def grade(self):
        self._start_job("grade", "Grade Photo",
                        "Grading…  (the first time, the AI models download "
                        "and this can take a few minutes)")

    def identify(self):
        self._start_job("id", "Identify Bird",
                        "Identifying…  (the first time, the BioCLIP 2 model downloads "
                        "and this can take a few minutes)")

    def _start_job(self, kind, title, waiting_text):
        if not self.image_path:
            messagebox.showinfo(title, "Open a photograph first.")
            return
        if kind in self._busy:
            return
        if self._busy and _ram_gb() < LOW_MEMORY_GB:
            # Grading and bird ID together need more memory than this machine has
            messagebox.showinfo(title, "Please wait for the current job to finish first.")
            return
        self._busy.add(kind)
        self._set_section(kind, waiting_text)
        threading.Thread(target=self._job_worker, args=(kind, self.image_path),
                         daemon=True).start()
        self.after(200, self._check_jobs)

    def _pool(self, kind):
        """The worker process for this job type, ending the other one if RAM is tight."""
        with self._pool_lock:
            if _ram_gb() < LOW_MEMORY_GB:
                for other in [k for k in self._pools if k != kind]:
                    self._end_pool(other)
            if kind not in self._pools:
                self._pools[kind] = ProcessPoolExecutor(
                    max_workers=1, mp_context=mp.get_context("spawn"))
            return self._pools[kind]

    def _end_pool(self, kind, wait=True):
        pool = self._pools.pop(kind, None)
        if pool is None:
            return
        procs = list(getattr(pool, "_processes", {}).values())
        pool.shutdown(wait=False, cancel_futures=True)
        for proc in procs:                 # make sure the memory really goes back
            if proc.is_alive():
                proc.terminate()
            if wait:
                proc.join(timeout=10)

    def _job_worker(self, kind, path):
        # Runs in a background thread; the heavy work happens in a worker process.
        try:
            report = self._pool(kind).submit(_JOB_FUNCS[kind], path).result()
        except BrokenProcessPool:
            with self._pool_lock:
                self._end_pool(kind, wait=False)
            report = (f"{'Grading' if kind == 'grade' else 'Identification'} stopped: "
                      "the worker process was killed, most likely because the computer "
                      "ran out of memory. Close other programs or add swap, then try again.")
        except ImportError as e:
            report = (f"Needed package not found ({e.name}).\n"
                      "Run the inspector with ~/venvs/exif-grader/bin/python")
        except Exception as e:
            report = f"{'Grading' if kind == 'grade' else 'Identification'} failed: " \
                     f"{type(e).__name__}: {e}"
        self._job_q.put((kind, path, report))

    def _check_jobs(self):
        try:
            while True:
                kind, path, report = self._job_q.get_nowait()
                self._busy.discard(kind)
                if path == self.image_path:      # ignore if a new photo was opened
                    if isinstance(report, dict):
                        self._results[kind] = report
                        report = report["report"]
                    self._set_section(kind, report)
        except queue.Empty:
            pass
        if self._busy:
            self.after(200, self._check_jobs)

    def _set_section(self, kind, text):
        """Show the grade and ID below the EXIF lines, each replacing its old copy."""
        out = self.output
        self._sections[kind] = text
        for tag in ("grade", "id", "caption"):   # remove the old sections
            ranges = out.tag_ranges(tag)
            for i in range(len(ranges) - 2, -1, -2):
                out.delete(ranges[i], ranges[i + 1])
        body = out.get("1.0", "end").rstrip()
        out.delete("1.0", "end")
        out.insert("1.0", body)
        for tag in ("grade", "id", "caption"):   # grade, then ID, then caption
            if tag in self._sections:
                gap = "\n\n" if out.get("1.0", "end").strip() else ""
                out.insert("end", gap + self._sections[tag], tag)
        out.see("end")

    def _on_close(self):
        if self.notes is not None and self.notes.winfo_exists():
            if not self.notes.close():          # they cancelled to keep their notes
                return
        with self._pool_lock:
            for kind in list(self._pools):
                self._end_pool(kind, wait=False)
        self.destroy()

    def save_to_photo(self):
        """Write grade, bird and raw file name into the photo, losslessly."""
        if not self.image_path:
            messagebox.showinfo("Save to Photo", "Open a photograph first.")
            return
        exiftool = find_exiftool()
        if not exiftool:
            messagebox.showerror("Save to Photo",
                                 "ExifTool isn't installed, and it does the writing.\n"
                                 "Linux: sudo apt install libimage-exiftool-perl\n"
                                 "Mac: brew install exiftool\n"
                                 "Windows: winget install -e --id OliverBetz.ExifTool")
            return
        grade = self._results.get("grade", {}).get("grade")
        birds = self._results.get("id", {}).get("birds", [])
        raw = self.raw_var.get().strip().replace(";", ",")
        if grade is None and not birds and not raw:
            messagebox.showinfo("Save to Photo",
                                "Nothing to save yet. Click Grade Photo and Identify Bird "
                                "first, and paste the raw file name if you like.")
            return
        if grade is None or not birds:
            missing = " and ".join(x for x, gone in (("the grade", grade is None),
                                                     ("the bird", not birds)) if gone)
            if not messagebox.askyesno("Save to Photo",
                                       f"There's no {missing} yet. Save without it?"):
                return

        commons = list(dict.fromkeys(c for c, _l in birds if c))
        latins = list(dict.fromkeys(l for _c, l in birds if l))
        parts = []
        if grade is not None:
            parts.append(f"Grade: {grade:.1f}")
        if commons:
            parts.append("Bird: " + ", ".join(commons))
        if latins:
            parts.append("Latin: " + ", ".join(latins))
        if raw:
            parts.append(f"Raw: {raw}")
        line = "; ".join(parts)

        cmd = [exiftool, "-config", exiftool_config_path(),   # -config must come first
               "-overwrite_original", "-P", "-m"]
        if grade is not None:
            cmd.append(f"-XMP-GrumpyVet:Grade={grade:.1f}")
        if commons:
            cmd.append("-XMP-GrumpyVet:Bird=" + ", ".join(commons))
        if latins:
            cmd.append("-XMP-GrumpyVet:Latin=" + ", ".join(latins))
        if raw:
            cmd.append(f"-XMP-GrumpyVet:Raw={raw}")
        if format_saved_line(read_old_comment(self.image_path)):
            cmd.append("-EXIF:UserComment=")    # our old one-line version; now replaced
        for word in commons + latins:            # searchable keywords, no duplicates
            cmd += [f"-XMP-dc:Subject-={word}", f"-XMP-dc:Subject+={word}"]
        cmd.append(self.image_path)
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            messagebox.showerror("Save to Photo", f"ExifTool didn't run: {e}")
            return
        if done.returncode != 0 or "1 image files updated" not in done.stdout:
            messagebox.showerror("Save to Photo",
                                 "ExifTool couldn't update the photo:\n"
                                 + (done.stderr or done.stdout).strip()[:500])
            return
        self.save_status.config(text="Saved ✓")
        self._reload_tags_keep_checks()       # the new Grade / Bird / Latin / Raw show up
        print(f"Saved to {os.path.basename(self.image_path)}: {line}", flush=True)

    def known_birds(self):
        """Birds from Identify this session, else from what Save to Photo stored."""
        birds = self._results.get("id", {}).get("birds", [])
        if birds or not self.image_path:
            return birds
        saved = read_saved_line(self.image_path)
        c = re.search(r"Bird:\s*([^;]+)", saved)
        l = re.search(r"Latin:\s*([^;]+)", saved)
        cs = [x.strip() for x in c.group(1).split(",")] if c else []
        ls = [x.strip() for x in l.group(1).split(",")] if l else []
        n = max(len(cs), len(ls))
        return [((cs + [None] * n)[i], (ls + [None] * n)[i]) for i in range(n)]

    def known_grade(self):
        """The grade from this session, else the one Save to Photo stored."""
        grade = self._results.get("grade", {}).get("grade")
        if grade is None and self.image_path:
            m = re.search(r"Grade:\s*([\d.]+)", read_saved_line(self.image_path))
            grade = float(m.group(1)) if m else None
        return grade

    def copy_caption(self):
        """Names, place and date, and gear, ready to paste into a bird group."""
        if not self.image_path:
            messagebox.showinfo("Copy Caption", "Open a photograph first.")
            return
        birds = self.known_birds()
        try:
            caption = build_caption(self.image_path, birds)
        except Exception as e:
            messagebox.showerror("Copy Caption", f"Couldn't build the caption: {e}")
            return
        self.clipboard_clear()
        self.clipboard_append(caption)
        self.update()
        self._set_section("caption", "Caption (copied):\n" + caption)
        self.save_status.config(text="Caption copied" if birds else
                                "Copied (no bird yet: Identify first)")

    def copy_all(self):
        text = self.output.get("1.0", "end").strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()  # keep clipboard after window loses focus

    def clear_all(self):
        for cb, _n, _v in self.tag_checks:
            cb.set(False)
        self.select_all.set(False)
        self._sections = {}
        self.output.delete("1.0", "end")


if __name__ == "__main__":
    mp.freeze_support()
    if getattr(sys.stdout, "name", "").endswith("last-run.log"):
        sys.stdout.truncate(0)          # pythonw: start each run with a fresh log
    print(f"Grumpy Vet EXIF Inspector v{VERSION} ({os.path.abspath(__file__)})", flush=True)
    ExifInspector().mainloop()

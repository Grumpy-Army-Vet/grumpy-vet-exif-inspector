#!/usr/bin/env python3
"""
Grumpy Vet EXIF Inspector
A Tkinter EXIF viewer that mimics the original window layout.

Requires Pillow:
    pip install pillow
    (Chromebook/Debian: sudo apt install python3-tk python3-pil python3-pil.imagetk)
"""

import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageTk, ImageDraw, ImageOps, ExifTags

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
        return ", ".join(format_value(x) for x in v)
    if isinstance(v, (int, float)) and not hasattr(v, "denominator"):
        return f"{v:g}" if isinstance(v, float) else str(v)
    if hasattr(v, "denominator"):        # IFDRational
        x = _num(v)
        return f"{x:g}" if x is not None else str(v)
    return str(v)


def read_exif(path):
    with Image.open(path) as img:
        exif = img.getexif()
        sub = exif.get_ifd(TAG_EXIF_IFD)

    make = (exif.get(TAG_MAKE) or "").strip()
    model = (exif.get(TAG_MODEL) or "").strip()
    # Avoid "NIKON CORPORATION NIKON Z 9" style duplication
    if make and model and make.split()[0].lower() in model.lower():
        camera = model
    else:
        camera = f"{make} {model}".strip()

    iso = sub.get(TAG_ISO)
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if iso else None

    fnum = _num(sub.get(TAG_FNUMBER))
    focal = _num(sub.get(TAG_FOCAL))

    return {
        "camera": camera or None,
        "lens": (sub.get(TAG_LENS_MODEL) or "").strip() or None,
        "iso": str(iso) if iso else None,
        "shutter": format_shutter(sub.get(TAG_EXPOSURE)),
        "aperture": f"f/{fnum:g}" if fnum else None,
        "focal": f"{focal:g}mm" if focal else None,
        "datetime": sub.get(TAG_DATETIME_ORIG) or exif.get(TAG_DATETIME),
    }


def read_all_tags(path):
    """Every EXIF tag in the file, as a list of (key, name, value_text)."""
    with Image.open(path) as img:
        exif = img.getexif()
        groups = [
            ("main", exif, ExifTags.TAGS),
            ("exif", exif.get_ifd(TAG_EXIF_IFD), ExifTags.TAGS),
            ("gps", exif.get_ifd(TAG_GPS_IFD), ExifTags.GPSTAGS),
            ("interop", exif.get_ifd(TAG_INTEROP_IFD), ExifTags.TAGS),
        ]
        tags, seen = [], set()
        for group, ifd, names in groups:
            # alphabetical within each group so tags are easy to find
            items = sorted(ifd.items(),
                           key=lambda kv: names.get(kv[0], f"~{kv[0]:05d}").lower())
            for tid, raw in items:
                if group == "main" and tid in IFD_POINTERS:
                    continue           # just pointers to the groups above
                name = names.get(tid, f"Tag 0x{tid:04X}")
                if group == "interop" and tid in (1, 2):
                    name = "Interop" + ("Index" if tid == 1 else "Version")
                if name in seen:
                    name = f"{name} ({group})"
                seen.add(name)
                text = format_value(raw)
                if len(text) > MAX_VALUE_LEN:
                    text = text[:MAX_VALUE_LEN] + "…"
                tags.append((f"{group}:{tid}", name, text or "(empty)"))
    return tags


# ---------- Main app ----------
class ExifInspector(tk.Tk):
    FIELDS = [
        # key, checkbox label, output label, default
        ("camera", "Camera model", "Camera", True),
        ("lens", "Lens model", "Lens", True),
        ("iso", "ISO", "ISO", True),
        ("shutter", "Shutter speed", "Shutter Speed", True),
        ("aperture", "Aperture", "Aperture", True),
        ("focal", "Focal length", "Focal Length", True),
        ("datetime", "Date and time", "Date/Time", False),
    ]

    def __init__(self):
        super().__init__()
        self.title("Grumpy Vet EXIF Inspector")
        self.configure(bg=BG)

        # Open large: about 85% of the screen, centered
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1400, int(sw * 0.85)), min(1050, int(sh * 0.88))
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 3)}")
        self.minsize(820, 680)

        self.image_path = None
        self.src_img = None      # full photo (downsized copy) for redraws
        self.photo = None
        self.checks = {}         # the seven summary fields
        self.tag_checks = []     # (CircleCheck, name, value) for every tag in the photo
        self._redraw_job = None

        # Bottom first so it always keeps its space; top gets the rest
        self._build_bottom()
        tk.Frame(self, bg=BORDER, height=1).pack(side="bottom", fill="x")
        self._build_top()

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

        for key, label, _out, default in self.FIELDS:
            cb = CircleCheck(panel, label, default)
            cb.pack(anchor="w", pady=5)
            self.checks[key] = cb

        # Every tag found in the photo goes below this divider
        tk.Frame(panel, bg=BORDER, height=1).pack(fill="x", pady=(14, 10), padx=(0, 8))
        tk.Label(panel, text="All Tags in This Photo", bg=BG, fg=TEXT,
                 font=FONT_BOLD).pack(anchor="w", pady=(0, 6))
        self.select_all = CircleCheck(panel, "Select all tags", False,
                                      command=self._toggle_all_tags)
        self.select_all.pack(anchor="w", pady=5)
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

        for i in range(3):
            btns.columnconfigure(i, weight=1, uniform="b")
        RoundButton(btns, "Generate Output", self.generate).grid(
            row=0, column=0, sticky="ew", padx=(0, 4))
        RoundButton(btns, "Copy All", self.copy_all).grid(
            row=0, column=1, sticky="ew", padx=4)
        RoundButton(btns, "Clear All", self.clear_all).grid(
            row=0, column=2, sticky="ew", padx=(4, 0))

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
            filetypes=[("Images", "*.jpg *.jpeg *.tif *.tiff *.png *.heic *.webp"),
                       ("All files", "*.*")])
        if not path:
            return
        try:
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img).convert("RGB")
                img.thumbnail((2400, 2400), Image.LANCZOS)  # keeps resizing quick
        except Exception as e:
            messagebox.showerror("Open Photograph", f"Could not open image:\n{e}")
            return
        self.image_path = path
        self.src_img = img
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
        try:
            data = read_exif(self.image_path)
        except Exception as e:
            messagebox.showerror("Generate Output", f"Could not read EXIF:\n{e}")
            return
        lines = [f"{out}: {data.get(key) or 'Not available'}"
                 for key, _lbl, out, _d in self.FIELDS if self.checks[key].get()]
        extra = [f"{name}: {value}" for cb, name, value in self.tag_checks if cb.get()]
        if lines and extra:
            lines.append("")            # blank line between summary and full tags
        lines.extend(extra)
        self.output.delete("1.0", "end")
        self.output.insert("1.0", "\n".join(lines))

    def copy_all(self):
        text = self.output.get("1.0", "end").strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()  # keep clipboard after window loses focus

    def clear_all(self):
        for cb in self.checks.values():
            cb.set(False)
        for cb, _n, _v in self.tag_checks:
            cb.set(False)
        self.select_all.set(False)
        self.output.delete("1.0", "end")


if __name__ == "__main__":
    ExifInspector().mainloop()

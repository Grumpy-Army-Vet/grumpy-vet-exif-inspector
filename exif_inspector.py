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
from PIL import Image, ImageTk, ImageDraw, ImageOps

# ---------- Look and feel ----------
BG = "#ffffff"
BORDER = "#d9d9d9"
TEXT = "#1f1f1f"
CHECK_ON = "#1f1f1f"
BTN_HOVER = "#f3f3f3"
FONT = ("Helvetica", 11)
FONT_BOLD = ("Helvetica", 11, "bold")

IMG_W, IMG_H = 380, 285
IMG_RADIUS = 18

# EXIF tag IDs
TAG_MAKE = 0x010F
TAG_MODEL = 0x0110
TAG_EXIF_IFD = 0x8769
TAG_EXPOSURE = 0x829A
TAG_FNUMBER = 0x829D
TAG_ISO = 0x8827
TAG_DATETIME_ORIG = 0x9003
TAG_DATETIME = 0x0132
TAG_FOCAL = 0x920A
TAG_LENS_MODEL = 0xA434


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

    def __init__(self, parent, text, checked=True):
        super().__init__(parent, bg=BG)
        self.var = tk.BooleanVar(value=checked)
        self.canvas = tk.Canvas(self, width=self.SIZE + 2, height=self.SIZE + 2,
                                bg=BG, highlightthickness=0, cursor="hand2")
        self.canvas.pack(side="left")
        self.label = tk.Label(self, text=text, bg=BG, fg=TEXT, font=FONT,
                              cursor="hand2")
        self.label.pack(side="left", padx=(10, 0))
        for w in (self, self.canvas, self.label):
            w.bind("<Button-1>", self.toggle)
        self._draw()

    def toggle(self, _event=None):
        self.var.set(not self.var.get())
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


# ---------- EXIF helpers ----------
def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def format_shutter(v):
    x = _num(v)
    if not x:
        return None
    if x >= 1:
        return f"{x:g} sec"
    return f"1/{round(1 / x)} sec"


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
        self.checks = {}
        self._redraw_job = None

        # Bottom first so it always keeps its space; top gets the rest
        self._build_bottom()
        tk.Frame(self, bg=BORDER, height=1).pack(side="bottom", fill="x")
        self._build_top()

    # --- layout ---
    def _build_top(self):
        top = tk.Frame(self, bg=BG)
        top.pack(side="top", fill="both", expand=True, padx=10, pady=(18, 18))

        # Checkboxes on the right, fixed width
        right = tk.Frame(top, bg=BG)
        right.pack(side="right", anchor="n", padx=(32, 20))

        # Photo viewer on the left, takes all remaining space
        left = tk.Frame(top, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        RoundButton(left, "Open Photograph", self.open_photo,
                    width=200).pack(side="bottom", fill="x", pady=(8, 0))
        self.img_canvas = tk.Canvas(left, width=IMG_W, height=IMG_H, bg=BG,
                                    highlightthickness=0)
        self.img_canvas.pack(fill="both", expand=True)
        self.img_canvas.bind("<Configure>", self._schedule_redraw)
        tk.Label(right, text="Select EXIF Data", bg=BG, fg=TEXT,
                 font=FONT_BOLD).pack(anchor="w", pady=(0, 6))
        for key, label, _out, default in self.FIELDS:
            cb = CircleCheck(right, label, default)
            cb.pack(anchor="w", pady=5)
            self.checks[key] = cb

    def _build_bottom(self):
        bottom = tk.Frame(self, bg=BG)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(18, 10))

        tk.Label(bottom, text="Metadata Output", bg=BG, fg=TEXT,
                 font=FONT_BOLD).pack(anchor="w", pady=(0, 10))

        self.output = tk.Text(
            bottom, height=8, font=FONT, fg=TEXT, bg=BG, wrap="word",
            relief="flat", padx=14, pady=10, spacing1=2, spacing3=2,
            highlightthickness=1, highlightbackground=BORDER,
            highlightcolor="#9a9a9a",
        )
        btns = tk.Frame(bottom, bg=BG)
        btns.pack(side="bottom", fill="x", pady=(10, 0))  # reserve space first
        self.output.pack(fill="both", expand=True)
        for i in range(3):
            btns.columnconfigure(i, weight=1, uniform="b")
        RoundButton(btns, "Generate Output", self.generate).grid(
            row=0, column=0, sticky="ew", padx=(0, 4))
        RoundButton(btns, "Copy All", self.copy_all).grid(
            row=0, column=1, sticky="ew", padx=4)
        RoundButton(btns, "Clear All", self.clear_all).grid(
            row=0, column=2, sticky="ew", padx=(4, 0))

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
                          fill="#888888", font=FONT)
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
        self.output.delete("1.0", "end")
        self.output.insert("1.0", "\n".join(lines))

    def copy_all(self):
        text = self.output.get("1.0", "end").strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()  # keep clipboard after window loses focus

    def clear_all(self):
        self.output.delete("1.0", "end")


if __name__ == "__main__":
    ExifInspector().mainloop()

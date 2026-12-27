"""Light and see-through cards for themes with glass=True (Studio). Tk has no transparency, so a Scene paints the whole
window as one picture (glowing page, cards, button halos) and every widget shows its own piece of it."""
import tkinter as tk
from functools import lru_cache

import customtkinter as ctk
import cv2
import numpy as np
from PIL import Image, ImageColor, ImageTk

# light on the page: center x, y and radius x, y (parts of the window), color, strength
LIGHTS = ((0.62, 1.02, 0.60, 0.62, "#8E96A8", 0.36), (0.66, -0.05, 0.42, 0.34, "#5F86B8", 0.26),
          (0.13, 1.00, 0.30, 0.40, "#FFD21A", 0.17), (0.02, 0.05, 0.26, 0.34, "#C98A4B", 0.20))
EDGE_TOP, EDGE_BOTTOM = 0.26, 0.07      # how white the edge of a card is


def rgb(color):
    return np.array(ImageColor.getrgb(color), np.float32)


@lru_cache(maxsize=2)
def small_page(color):
    sw, sh = 200, 125
    y, x = np.mgrid[0:sh, 0:sw].astype(np.float32)
    x, y = x / sw, y / sh
    out = np.ones((sh, sw, 3), np.float32) * rgb(color)
    for cx, cy, rx, ry, light, strength in LIGHTS:
        a = np.exp(-2.2 * (((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))[..., None] * strength
        out += (rgb(light) - out) * a
    return out


@lru_cache(maxsize=2)
def page(w, h, color):
    big = cv2.resize(small_page(color), (w, h), interpolation=cv2.INTER_LINEAR)
    noise = np.random.default_rng(0).uniform(-0.6, 0.6, (256, 256, 1)).astype(np.float32)      # no visible steps
    return big + np.tile(noise, (h // 256 + 1, w // 256 + 1, 1))[:h, :w]


def rounded(w, h, x0, y0, x1, y1, r):
    """A soft-edged rounded box on a w x h mask, 0..1. Only its corners are worked out, the rest is repeated."""
    r = max(0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    n = int(max(x0, y0, w - x1, h - y1) + r) + 3
    x, y = np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)
    x, x_at = _ends(x, n)
    y, y_at = _ends(y, n)
    x = np.abs(x + 0.5 - (x0 + x1) / 2) - (x1 - x0) / 2 + r
    y = np.abs(y + 0.5 - (y0 + y1) / 2) - (y1 - y0) / 2 + r
    x, y = x[None, :], y[:, None]
    away = np.hypot(np.maximum(x, 0), np.maximum(y, 0)) + np.minimum(np.maximum(x, y), 0) - r
    return np.clip(0.5 - away, 0, 1).astype(np.float32)[y_at][:, x_at]


def _ends(v, n):
    """The first and last n of v with one from the middle, and where each value of v is found in that."""
    if len(v) <= 2 * n + 1:
        return v, np.arange(len(v))
    at = np.full(len(v), n)
    at[:n], at[-n:] = np.arange(n), np.arange(n + 1, 2 * n + 1)
    return np.concatenate([v[:n], v[n:n + 1], v[-n:]]), at


def glow_inside(shape):
    """Where a lit button is brighter: near its edge."""
    pad = max(2, round(shape.shape[0] * 0.16))
    return np.minimum(1, (1 - cv2.GaussianBlur(shape, (0, 0), pad * 0.7, borderType=cv2.BORDER_CONSTANT)) * shape * 1.5)


@lru_cache(maxsize=60)
def halo_mask(w, h, radius, blur):
    pad = blur * 3
    w, h = w + 2 * pad, h + 2 * pad
    return cv2.GaussianBlur(rounded(w, h, pad, pad, w - pad, h - pad, radius), (0, 0), blur)[..., None]


@lru_cache(maxsize=200)
def layer(w, h, radius, line, fill, alpha, edge):
    """A card or button as (keep, add): picture = what is behind * keep + add."""
    shape = rounded(w, h, 0, 0, w, h, radius)
    color = rgb(fill)
    if alpha is None:                   # a lit button: solid, brighter towards its edge
        shine, shape = glow_inside(shape)[..., None], shape[..., None]
        return 1 - shape, (color + (np.minimum(255, color + (255 - color) * 0.62) - color) * shine) * shape
    rim = np.clip(shape - rounded(w, h, line, line, w - line, h - line, radius - line), 0, 1)[..., None]
    shape = shape[..., None]
    down = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    a = shape * (1 if alpha == 1 else alpha * (1.25 - 0.5 * down))
    b = rim * (EDGE_TOP + (EDGE_BOTTOM - EDGE_TOP) * down) * (1.8 if edge else 1)
    return (1 - a) * (1 - b), a * color * (1 - b) + rgb(edge or "#FFFFFF") * b


def paint_glass(under, look, k):
    """The card or button on top of what is behind it (float array). Between its ends every column is the same."""
    h, w = under.shape[:2]
    r = round(look["radius"] * k)
    n = int(max(min(r, h / 2), 0.4 * h if look["alpha"] is None else 0)) + 4
    small = min(w, 2 * n + 1)
    keep, add = layer(small, h, r, max(1.0, k), look["fill"], look["alpha"], look["edge"])
    if small == w:
        return under * keep + add
    out = np.empty_like(under)
    for to, at in ((slice(0, n), slice(0, n)), (slice(n, w - n), slice(n, n + 1)), (slice(w - n, w), slice(n + 1, small))):
        np.multiply(under[:, to], keep[:, at], out=out[:, to])
        out[:, to] += add[:, at]
    return out


def to_image(a):
    return Image.fromarray(cv2.convertScaleAbs(a))


class Scene:
    """The painted window. Widgets call schedule() when something moved."""

    def __init__(self, window, theme):
        self.window, self.theme, self.pixels, self.job = window, theme, None, None

    def schedule(self):
        """Paints soon. With a Curtain at work that one does it, together with everything else."""
        if self.job is None and not getattr(self.window, "curtain_down", False):
            self.job = self.window.after(12, self.paint)

    def close(self):
        if self.job is not None:
            self.window.after_cancel(self.job)
        self.window.scene = None

    def rect(self, widget):
        x, y = widget.winfo_rootx() - self.window.winfo_rootx(), widget.winfo_rooty() - self.window.winfo_rooty()
        return x, y, x + widget.winfo_width(), y + widget.winfo_height()

    def crop(self, widget):
        """The piece behind a widget, or None while it is not (fully) in the picture."""
        if self.pixels is None or not widget.winfo_exists():
            return None
        x0, y0, x1, y1 = self.rect(widget)
        h, w = self.pixels.shape[:2]
        if x0 < 0 or y0 < 0 or x1 - x0 < 4 or y1 - y0 < 4 or x0 >= w or y0 >= h:
            return None
        piece = self.pixels[y0:y1, x0:x1]
        if piece.shape[:2] != (y1 - y0, x1 - x0):       # it hangs over the edge of the window
            piece = np.pad(piece, ((0, y1 - y0 - piece.shape[0]), (0, x1 - x0 - piece.shape[1]), (0, 0)), mode="edge")
        return piece

    def paint(self):
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        w, h = self.window.winfo_width(), self.window.winfo_height()
        if w < 50 or h < 50:
            return
        self.pixels = page(w, h, self.theme.page).copy()
        seen = []
        self._collect(self.window, seen)
        for widget in seen:
            look = getattr(widget, "look", None)
            if not look:
                continue
            if look.get("halo"):
                self._halo(widget, look)
            piece = self.crop(widget)
            if piece is not None:
                widget.under = piece.copy()
                x0, y0, x1, y1 = self.rect(widget)
                done = paint_glass(widget.under, look, widget._get_widget_scaling())
                self.pixels[y0:y1, x0:x1] = done[:max(0, h - y0), :max(0, w - x0)]
        for widget in seen:
            piece = self.crop(widget)
            if piece is None:
                continue
            piece = cv2.convertScaleAbs(piece)
            if getattr(widget, "shown", None) is None or not np.array_equal(widget.shown, piece):
                widget.shown = piece
                widget.show_glass()

    def _collect(self, parent, seen):
        for child in parent.winfo_children():
            if isinstance(child, tk.Toplevel) or not child.winfo_ismapped():
                continue
            if hasattr(child, "show_glass"):
                seen.append(child)
            self._collect(child, seen)

    def _halo(self, widget, look):
        k = widget._get_widget_scaling()
        x0, y0, x1, y1 = self.rect(widget)
        blur = max(3, round((y1 - y0) * 0.26))
        mask = halo_mask(x1 - x0, y1 - y0, round(look["radius"] * k), blur) * look["halo_strength"]
        x0, y0 = x0 - 3 * blur, y0 - 3 * blur
        cut_x, cut_y = max(0, -x0), max(0, -y0)
        area = self.pixels[y0 + cut_y:y0 + mask.shape[0], x0 + cut_x:x0 + mask.shape[1]]
        mask = mask[cut_y:cut_y + area.shape[0], cut_x:cut_x + area.shape[1]]
        area += (rgb(look["halo"]) - area) * mask


class Pane(ctk.CTkFrame):
    """A see-through frame to lay out other widgets in."""
    look = None

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=master.winfo_toplevel().scene.theme.page, corner_radius=0, **kwargs)
        self.scene = master.winfo_toplevel().scene
        self.art = tk.Canvas(self, highlightthickness=0, bd=0, bg=self.scene.theme.page)
        self.art.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.bind(self, "<Configure>", self._moved, add="+")

    def winfo_children(self):
        return [c for c in super().winfo_children() if c is not self.art]      # callers clear a frame with this

    def _moved(self, _):
        self.scene.schedule()

    def show_glass(self):
        piece = self.scene.crop(self)
        if piece is None:
            return
        self._back = ImageTk.PhotoImage(to_image(piece))
        self.art.delete("bg")
        self.art.create_image(0, 0, anchor="nw", image=self._back, tags="bg")
        self.art.tag_lower("bg")


class Text(Pane):
    """A label without a background. Takes the options of CTkLabel that the panel uses; image is an RGBA picture."""

    def __init__(self, master, text="", font=None, color="#FFFFFF", wraplength=0, width=0, height=0, anchor="w",
                 image=None, **_):
        super().__init__(master, width=1, height=1)
        self.text, self.color, self.wrap = text, color, wraplength
        self.font = self._apply_font_scaling(font) if font else None
        self.least, self.anchor = (width, height), anchor
        self.photo = ImageTk.PhotoImage(image) if image else None
        self._fit()

    def _moved(self, _):
        self.show_glass()

    def _fit(self):
        """Draws the text and takes the room it needs."""
        k, art = self._get_widget_scaling(), self.art
        art.delete("ink")
        if self.photo:
            art.create_image(0, 0, image=self.photo, anchor="nw", tags="ink")
        else:
            art.create_text(0, 0, text=self.text, font=self.font, fill=self.color, anchor="nw", tags="ink",
                            width=round(self.wrap * k))
        x0, y0, x1, y1 = art.bbox("ink") or (0, 0, 1, 1)
        w, h = max(self.least[0], (x1 - x0) / k), max(self.least[1], (y1 - y0) / k)
        x = round(w * k) - x1 if self.anchor == "e" else 0
        art.move("ink", x, round((h * k - (y1 - y0)) / 2))
        super().configure(width=w, height=h)

    def configure(self, **kwargs):
        if "text" in kwargs and kwargs["text"] != self.text:
            self.text = kwargs.pop("text")
            self._fit()
        kwargs.pop("text", None)
        if "text_color" in kwargs:
            self.color = kwargs.pop("text_color")
            self.art.itemconfigure("ink", fill=self.color)
        if kwargs:
            super().configure(**kwargs)

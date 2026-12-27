"""Themed cards, buttons and drop-downs for the control panel. CustomTkinter only draws plain rounded corners, so the
shapes here (cut corners, hand-drawn lines, gradients, shadows) are painted with Pillow."""
import math
import os
import random
import tempfile
import time
import tkinter as tk
import tkinter.font as tkfont
from functools import lru_cache

import customtkinter as ctk
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageTk

import glass


def mix(a, b, t):
    """Color between a (t=0) and b (t=1)."""
    a, b = ImageColor.getrgb(a), ImageColor.getrgb(b)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


# ── shapes ────────────────────────────────────────────────────────────────────
def outline(shape, box, r, scale=1.0, seed=0):
    """Corner points of a card or button edge."""
    x0, y0, x1, y1 = box
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    if shape == "chamfer":
        return [(x0 + r, y0), (x1 - r, y0), (x1, y0 + r), (x1, y1 - r), (x1 - r, y1), (x0 + r, y1), (x0, y1 - r),
                (x0, y0 + r)]
    pts = []
    for cx, cy, start in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(17):
            a = math.radians(start + 90 * k / 16)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    if shape != "sketch":
        return pts
    # hand-drawn: walk along the edge and let the pen drift a little
    rnd = random.Random(seed)
    waves = [(rnd.uniform(0.5, 1.0) * scale, rnd.randint(2, 5) + 4 * i, rnd.uniform(0, 6.28)) for i in range(3)]
    step, walked, total = 6 * scale, [], 0.0
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        d = math.hypot(bx - ax, by - ay)
        n = max(1, int(d / step))
        walked += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n, total + d * k / n) for k in range(n)]
        total += d
    out = []
    for x, y, s in walked:
        turn = 2 * math.pi * s / total
        out.append((x + sum(a * math.sin(f * turn + p) for a, f, p in waves) * 0.55,
                    y + sum(a * math.cos(f * turn + p * 1.7) for a, f, p in waves) * 0.55))
    return out


@lru_cache(maxsize=300)
def paint(w, h, outer, fill, fill2, line, line_width, radius, shape, shadow, inset, scale):
    """A w x h picture of a card or button on an `outer` colored page. Sizes in real pixels."""
    ss = 3 if w * h < 250_000 else 2            # drawn larger, then shrunk: smooth edges
    size = (w * ss, h * ss)
    img = Image.new("RGB", size, outer)
    edge = inset * ss + max(line_width, 1) * ss / 2 + (1.5 * scale * ss if shape == "sketch" else 0)
    box = (edge, edge, size[0] - edge - 1, size[1] - edge - 1)
    seed = w * 31 + h
    pts = outline(shape, box, radius * ss, scale * ss, seed)
    if shadow == "soft":
        small = Image.new("L", (max(1, w), max(1, h)), 0)
        ImageDraw.Draw(small).polygon([(x / ss, y / ss + 2 * scale) for x, y in pts], fill=46)
        small = small.filter(ImageFilter.GaussianBlur(3.2 * scale)).resize(size)
        img.paste(Image.new("RGB", size, "#24364f"), mask=small)
    elif shadow == "offset":
        d = inset * ss * 0.9
        ImageDraw.Draw(img).polygon([(x + d, y + d) for x, y in pts], fill=mix(outer, line or "#000000", 0.22))
    if fill2 and fill2 != fill:
        mask = Image.new("L", size, 0)
        ImageDraw.Draw(mask).polygon(pts, fill=255)
        ramp = Image.linear_gradient("L").rotate(90).resize(size)
        img.paste(Image.composite(Image.new("RGB", size, fill2), Image.new("RGB", size, fill), ramp), mask=mask)
    else:
        ImageDraw.Draw(img).polygon(pts, fill=fill)
    if line and line_width:
        draw = ImageDraw.Draw(img)
        draw.line(pts + pts[:2], fill=line, width=max(1, round(line_width * ss)), joint="curve")
        if shape == "sketch":                   # the pen goes round twice
            again = outline(shape, box, radius * ss * 0.9, scale * ss, seed + 7)
            draw.line(again + again[:2], fill=mix(line, fill, 0.35), width=max(1, round(line_width * ss * 0.6)),
                      joint="curve")
        elif shape == "chamfer" and h > 60 * scale:         # double line on cards, too busy on small ones
            gap = 4 * scale * ss
            inner = outline(shape, (box[0] + gap, box[1] + gap, box[2] - gap, box[3] - gap), radius * ss * 0.8)
            draw.line(inner + inner[:2], fill=mix(line, fill, 0.6), width=max(1, round(line_width * ss * 0.7)))
    return img.resize((w, h), Image.LANCZOS)


@lru_cache(maxsize=60)
def paint_mark(kind, size, color, back):
    """A small smooth check, cross, dot or arrow (tkinter's own lines have rough edges). back=None: see-through."""
    n = size * 6
    img = Image.new("RGB", (n, n), back) if back else Image.new("RGBA", (n, n), (*ImageColor.getrgb(color), 0))
    draw = ImageDraw.Draw(img)
    if kind == "dot":
        draw.ellipse((n * .36, n * .36, n * .64, n * .64), fill=color)
    else:
        for pts in {"check": [[(.18, .54), (.41, .76), (.82, .27)]], "arrow": [[(.24, .39), (.50, .64), (.76, .39)]],
                    "cross": [[(.25, .25), (.75, .75)], [(.75, .25), (.25, .75)]]}[kind]:
            pts = [(x * n, y * n) for x, y in pts]
            r = n * .065
            draw.line(pts, fill=color, width=round(2 * r), joint="curve")
            for x, y in (pts[0], pts[-1]):
                draw.ellipse((x - r, y - r, x + r, y + r), fill=color)
    return img.resize((size, size), Image.LANCZOS)


def paint_logo(size, theme, outer):
    """A crown on a badge in the theme's button shape. outer=None: see-through around it."""
    if outer is None:
        img = paint_logo(size, theme, theme.go[0])
        img.putalpha(paint(size, size, "#000000", "#ffffff", None, None, 0, size * 0.26, theme.shape, "", 0, 1).convert("L"))
        return img
    ss = 4
    line = theme.line if theme.shape == "sketch" else None
    img = paint(size * ss, size * ss, outer, theme.go[0], theme.go[1], line, 1.6 * ss, size * ss * 0.26, theme.shape,
                "", 0, ss)
    s = size * ss
    crown = [(.22, .36), (.37, .50), (.50, .25), (.63, .50), (.78, .36), (.72, .66), (.28, .66)]
    draw = ImageDraw.Draw(img)
    draw.polygon([(x * s, y * s) for x, y in crown], fill=theme.on_go)
    draw.rectangle((.28 * s, .70 * s, .72 * s, .76 * s), fill=theme.on_go)
    for x, y in ((.22, .34), (.50, .23), (.78, .34)):
        draw.ellipse(((x - .035) * s, (y - .035) * s, (x + .035) * s, (y + .035) * s), fill=theme.on_go)
    return img.resize((size, size), Image.LANCZOS)


# ── widgets ───────────────────────────────────────────────────────────────────
class Curtain:
    """Keeps the old picture of the window on screen until the new one is complete. Tk draws every widget for itself, so
    opening, a theme change and resizing used to be seen piece by piece."""

    EVENTS = 2 | 4 | 32         # Tcl: do not wait, window events, idle work
    WM_SETREDRAW, REDRAW_ALL = 0x000B, 0x0001 | 0x0004 | 0x0080 | 0x0100     # invalidate, erase, all children, now

    def __init__(self, window):
        self.window, self.size, self.job, self.took = window, None, None, 0.0
        window.curtain_down = False
        tk.Misc.bind(window, "<Configure>", self._resized, add="+")

    def _user32(self):
        import ctypes
        return ctypes.windll.user32

    def down(self):
        if not self.window.curtain_down:
            self.window.curtain_down = True
            self._user32().SendMessageW(self.window.winfo_id(), self.WM_SETREDRAW, 0, 0)

    def _resized(self, event):
        if event.widget is not self.window or (event.width, event.height) == self.size:
            return
        self.size = event.width, event.height
        self.down()
        if self.job is None:            # while the edge is being dragged: as often as the PC manages
            self.job = self.window.after(max(5, round(self.took * 100)), self.up)

    def up(self):
        """Lays everything out, paints it and shows it at once."""
        if self.job is not None:
            self.window.after_cancel(self.job)
            self.job = None
        self.down()
        start = time.perf_counter()
        try:
            self._settle()
            scene = getattr(self.window, "scene", None)
            if scene:
                scene.paint()
            else:
                self._paint(self.window)
            self._settle()
        finally:
            user32 = self._user32()
            self.window.curtain_down = False
            user32.SendMessageW(self.window.winfo_id(), self.WM_SETREDRAW, 1, 0)
            user32.RedrawWindow(self.window.winfo_id(), None, None, self.REDRAW_ALL)
            self._settle()
            self.took = time.perf_counter() - start

    def _settle(self):
        """Sizes are handed down from frame to frame by events: works them off, but no timers."""
        end = time.perf_counter() + 0.5
        while self.window.tk.dooneevent(self.EVENTS) and time.perf_counter() < end:
            pass

    def _paint(self, parent):
        for child in parent.winfo_children():
            if isinstance(child, tk.Toplevel):
                continue
            if isinstance(child, Surface) and child.winfo_ismapped():
                child.repaint_if_changed()
            self._paint(child)


class Surface(ctk.CTkFrame):
    """A frame with a painted background. Children go inside it as in any frame."""

    def __init__(self, master, theme, fill, outer, line=None, radius=None, shadow="", fill2=None, **kwargs):
        super().__init__(master, fg_color=fill, corner_radius=0, **kwargs)
        self.theme = theme
        self.look = dict(fill=fill, fill2=fill2, outer=outer, line=line, shadow=shadow,
                         radius=theme.card_radius if radius is None else radius)
        self.scene = getattr(self.winfo_toplevel(), "scene", None)      # a Scene in glass themes
        if self.scene:
            self.under = None
            white = {theme.card: 0.055, theme.tiles[0]: 0.085, theme.field: 0.10}.get(fill)
            self.look.update(fill="#FFFFFF" if white else fill, alpha=white or 1, edge=None, halo=None,
                             halo_strength=0)
            tk.Misc.bind(self, "<Configure>", lambda *_: self.scene.schedule(), add="+")
        self.art = tk.Canvas(self, highlightthickness=0, bd=0, bg=fill)
        self.art.place(x=0, y=0, relwidth=1, relheight=1)
        self._job, self._painted = None, None
        self.art.bind("<Configure>", self._resized)

    def px(self, n):
        return round(n * self._get_widget_scaling())

    def font(self, size, weight="normal"):
        return tkfont.Font(family=family(self, self.theme), size=-self.px(size + self.theme.size), weight=weight)

    def _resized(self, event):
        if self.scene:
            self.scene.schedule()
            return
        if (event.width, event.height) == self._painted:
            return
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(15, self.repaint)

    def repaint_if_changed(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        if (self.winfo_width(), self.winfo_height()) != self._painted:
            self.repaint()

    def repaint(self):
        self._job = None
        w, h = self.winfo_width(), self.winfo_height()      # the canvas follows a moment later
        self._painted = w, h
        if w < 4 or h < 4:
            return
        if self.scene:
            if self.under is not None and self.under.shape[:2] == (h, w) and self.scene.crop(self) is not None:
                x0, y0, x1, y1 = self.scene.rect(self)
                self.scene.pixels[y0:y1, x0:x1] = glass.paint_glass(self.under, self.look, self._get_widget_scaling())
                self.show_glass()
            return
        k, t, c = self._get_widget_scaling(), self.theme, self.look
        self._img = ImageTk.PhotoImage(paint(
            w, h, c["outer"], c["fill"], c["fill2"], c["line"], t.line_width * k, c["radius"] * k, t.shape,
            c["shadow"], (t.inset if c["shadow"] else 0) * k, k))
        self.art.delete("bg")
        self.art.create_image(0, 0, anchor="nw", image=self._img, tags="bg")
        self.art.tag_lower("bg")
        self.draw(w, h)

    def show_glass(self):
        """Shows this widget's piece of the scene."""
        piece = self.scene.crop(self)
        if piece is None:
            return
        self._img = ImageTk.PhotoImage(glass.to_image(piece))
        self.art.delete("bg")
        self.art.create_image(0, 0, anchor="nw", image=self._img, tags="bg")
        self.art.tag_lower("bg")
        self.draw(piece.shape[1], piece.shape[0])

    def draw(self, w, h):
        """What goes on top of the background."""

    def destroy(self):
        if self._job:
            self.after_cancel(self._job)
        super().destroy()


class Button(Surface):
    """kind: go, stop, on (chosen), off (not chosen), plain."""

    def __init__(self, master, theme, text, command=None, kind="off", outer=None, height=40, width=100, size=14,
                 weight="bold"):
        self.outer = outer or theme.card
        super().__init__(master, theme, theme.field, self.outer, radius=theme.button_radius, height=height, width=width)
        self.text, self.command, self.kind = text, command, kind
        self.enabled, self.hover, self.pressed = True, False, False
        self.text_font = self.font(size, weight)
        self.art.configure(cursor="hand2", takefocus=1)
        if self.scene:
            self._glass()
        for event, handler in (("<Enter>", lambda *_: self._set(hover=True)),
                               ("<Leave>", lambda *_: self._set(hover=False, pressed=False)),
                               ("<ButtonPress-1>", self._press), ("<ButtonRelease-1>", self._release),
                               ("<space>", self._key), ("<Return>", self._key),
                               ("<FocusIn>", lambda *_: self.repaint()), ("<FocusOut>", lambda *_: self.repaint())):
            self.art.bind(event, handler)

    def _set(self, **state):
        self.__dict__.update(state)
        self.repaint()

    def _press(self, _):
        if self.enabled:
            self._set(pressed=True)

    def _release(self, _):
        clicked = self.pressed and self.hover
        self._set(pressed=False)
        if clicked:
            self._run()

    def _key(self, _):
        if self.enabled:
            self._run()

    def _run(self):
        if self.command:
            self.command()

    def configure(self, **kwargs):
        mine = {k: kwargs.pop(k) for k in ("text", "kind", "command") if k in kwargs}
        if "state" in kwargs:
            mine["enabled"] = kwargs.pop("state") == "normal"
            self.art.configure(cursor="hand2" if mine["enabled"] else "arrow")
        if kwargs:
            super().configure(**kwargs)
        if mine:
            self._set(**mine)

    def _glass(self):
        """The look of the button in a glass theme."""
        t, lit = self.theme, self.kind in ("go", "stop", "on")
        color = {"go": t.go[0], "stop": t.stop[0], "on": t.accent}.get(self.kind, "#FFFFFF")
        focus = self.enabled and self.focus_get_safe() is self.art
        shine, edge = {"go": 0.42, "stop": 0.34, "on": 0.24}.get(self.kind, 0), None
        if lit and self.enabled:
            alpha, self.ink = None, {"go": t.on_go, "stop": t.on_stop, "on": t.on_accent}[self.kind]
            shine += 0.14 if self.hover or focus else 0
            color = mix(color, "#000000", 0.12) if self.pressed else color
        elif lit:                                   # chosen, but locked while the bot runs
            alpha, self.ink, edge, shine = 0.15, color, color, shine / 2
        else:
            alpha = 0.05 if not self.enabled else 0.08 if self.pressed else 0.18 if self.hover else 0.10
            self.ink = mix(t.muted, t.page, 0.4) if not self.enabled else t.text if self.hover or self.kind == "plain" else t.muted
            edge = t.accent if focus else None
        halo = (color if shine else None, shine)
        moved = halo != (self.look["halo"], self.look["halo_strength"])
        self.look.update(fill=color, alpha=alpha, edge=edge, halo=halo[0], halo_strength=shine)
        if moved:
            self.scene.schedule()       # the light falls on what is around the button too

    def repaint(self):
        if self.scene:
            self._glass()
            super().repaint()
            return
        t = self.theme
        fill, fill2, self.ink, line = {
            "go": (*t.go, t.on_go, t.line if t.shape == "sketch" else None),
            "stop": (*t.stop, t.on_stop, t.line if t.shape == "sketch" else None),
            "on": (t.accent, None, t.on_accent, t.line if t.shape == "sketch" else None),
            "off": (t.field, None, t.muted, t.line),
            "plain": (t.field, None, t.text, t.line),
        }[self.kind]
        if self.pressed or (self.hover and self.enabled):
            toward, amount = ("#000000", 0.14) if self.pressed else (t.text if self.kind in ("off", "plain") else "#ffffff", 0.1)
            fill, fill2 = mix(fill, toward, amount), fill2 and mix(fill2, toward, amount)
        if not self.enabled:
            fill, fill2 = mix(fill, self.outer, 0.45), fill2 and mix(fill2, self.outer, 0.45)
            self.ink = mix(self.ink, fill, 0.35)
        if self.focus_get_safe() is self.art and self.enabled and self.kind != "go":
            line = t.accent if self.kind in ("off", "plain") and t.shape != "sketch" else t.text
        self.look.update(fill=fill, fill2=fill2, line=line)
        super().repaint()

    def focus_get_safe(self):
        try:
            return self.focus_get()
        except KeyError:            # focus is in a native dialog
            return None

    def draw(self, w, h):
        self.art.delete("ink")
        self.art.create_text(w // 2, h // 2 + (self.px(1) if self.pressed else 0), text=self.text, fill=self.ink,
                             font=self.text_font, tags="ink")


class Chip(Surface):
    """A small status label with a colored dot."""

    def __init__(self, master, theme, outer, width=124, height=34):
        super().__init__(master, theme, theme.card, outer, line=theme.line, radius=999 if theme.shape == "round" else 9,
                         width=width, height=height)
        self.text, self.color = "", theme.muted
        self.text_font = self.font(13, "bold")

    def show(self, text, color):
        self.text, self.color = text, color
        self.repaint()

    def draw(self, w, h):
        self.art.delete("ink")
        r, gap = self.px(4), self.px(8)
        x = (w - self.text_font.measure(self.text) - 2 * r - gap) // 2
        self.art.create_oval(x, h // 2 - r, x + 2 * r, h // 2 + r, fill=self.color, outline="", tags="ink")
        self.art.create_text(x + 2 * r + gap, h // 2, text=self.text, anchor="w", fill=self.theme.text,
                             font=self.text_font, tags="ink")


class Select(Surface):
    """A drop-down; with editable=True the amount can also be typed."""

    def __init__(self, master, theme, values=(), command=None, editable=False, height=40, width=100):
        super().__init__(master, theme, theme.field, theme.card, line=theme.line, radius=theme.button_radius,
                         height=height, width=width)
        self.values, self.command, self.enabled = list(values), command, True
        self.text, self.popup, self.closed_at = "", None, 0.0
        self.text_font = self.font(14)
        self.entry = None
        if editable:
            self.entry = tk.Entry(self, bd=0, highlightthickness=0, bg=theme.field, fg=theme.text, font=self.text_font,
                                  insertbackground=theme.text, disabledbackground=theme.field, width=1,
                                  disabledforeground=mix(theme.muted, theme.field, 0.3),
                                  selectbackground=theme.accent, selectforeground=theme.on_accent)
            self.entry.place(x=self.px(14), rely=0.5, anchor="w", relwidth=1, width=-self.px(46))
        else:
            self.art.configure(takefocus=1)
            for key in ("<space>", "<Return>", "<Down>"):
                self.art.bind(key, lambda _: self._toggle())
        self.art.configure(cursor="hand2")
        self.art.bind("<Button-1>", lambda _: self._toggle())

    def get(self):
        return self.entry.get() if self.entry else self.text

    def set(self, text):
        self.text = text
        if self.entry:
            state = self.entry.cget("state")
            self.entry.configure(state="normal")
            self.entry.delete(0, "end")
            self.entry.insert(0, text)
            self.entry.configure(state=state)
        else:
            self.repaint()

    def on_key(self, sequence, handler):
        self.entry.bind(sequence, handler)

    def configure(self, **kwargs):
        if "values" in kwargs:
            self.values = list(kwargs.pop("values"))
        if "state" in kwargs:
            state = kwargs.pop("state")
            self.enabled = state == "normal"
            self.art.configure(cursor="hand2" if self.enabled else "arrow")
            if self.entry:
                self.entry.configure(state=state)
            self.repaint()
        if kwargs:
            super().configure(**kwargs)

    def draw(self, w, h):
        t = self.theme
        ink = t.text if self.enabled else mix(t.muted, t.field, 0.3)
        self.art.delete("ink")
        if not self.entry:
            self.art.create_text(self.px(14), h // 2, text=self.text, anchor="w", fill=ink, font=self.text_font, tags="ink")
        if self.scene and self.entry:       # a text field cannot be see-through: it takes the color behind it
            back = "#%02x%02x%02x" % self._img_color(w // 2, h // 2)
            self.entry.configure(bg=back, disabledbackground=back)
        self._arrow = ImageTk.PhotoImage(paint_mark("arrow", self.px(16), t.muted if self.enabled else ink,
                                                    None if self.scene else t.field))
        self.art.create_image(w - self.px(22), h // 2, image=self._arrow, tags="ink")

    def _img_color(self, x, y):
        x0, y0, *_ = self.scene.rect(self)
        return tuple(int(min(255, max(0, v))) for v in self.scene.pixels[y0 + y - 2:y0 + y + 3, x0 + x - 9:x0 + x + 9].mean((0, 1)))

    def _toggle(self):
        # a click on the open field first takes the focus from the list, which closes it
        if self.popup or not self.enabled or time.time() - self.closed_at < 0.2:
            return
        t = self.theme
        self.popup = top = tk.Toplevel(self, bg=t.line if t.line != t.card else mix(t.card, t.text, 0.2))
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        rows = min(len(self.values), 10)
        box = tk.Listbox(top, bd=0, highlightthickness=0, activestyle="none", bg=t.field, fg=t.text, height=rows,
                         font=self.text_font, selectbackground=t.accent, selectforeground=t.on_accent,
                         exportselection=False, cursor="hand2")
        for v in self.values:
            box.insert("end", f"  {v}")
        if len(self.values) > rows:
            bar = ctk.CTkScrollbar(top, command=box.yview, width=12, corner_radius=6, fg_color=t.field, bg_color=t.field,
                                   button_color=mix(t.field, t.text, 0.25), button_hover_color=mix(t.field, t.text, 0.45))
            bar.pack(side="right", fill="y", padx=(0, 1), pady=1)
            box.configure(yscrollcommand=bar.set)
        box.pack(side="left", fill="both", expand=True, padx=(1, 0 if len(self.values) > rows else 1), pady=1)
        if self.get() in self.values:
            i = self.values.index(self.get())
            box.selection_set(i)
            box.activate(i)
            box.yview(max(0, i - rows // 2))
        top.update_idletasks()
        x, y, h = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + self.px(3), top.winfo_reqheight()
        if y + h > self.winfo_screenheight() - self.px(48):
            y = self.winfo_rooty() - h - self.px(3)
        top.geometry(f"{self.winfo_width()}x{h}+{x}+{y}")

        def hover(event):
            box.selection_clear(0, "end")
            box.selection_set(box.nearest(event.y))

        def pick(_):
            chosen = box.curselection()
            self._close()
            if chosen:
                self.set(self.values[chosen[0]])
                if self.command:
                    self.command(self.values[chosen[0]])

        box.bind("<Motion>", hover)
        box.bind("<ButtonRelease-1>", pick)
        box.bind("<Return>", pick)
        box.bind("<Escape>", lambda _: self._close())
        box.bind("<FocusOut>", lambda _: self._close())
        box.focus_force()

    def _close(self):
        if self.popup:
            popup, self.popup, self.closed_at = self.popup, None, time.time()
            popup.destroy()


class ThemePicker(ctk.CTkFrame):
    """One round swatch per theme; the name of the one under the mouse (or in use) stands beside them."""

    def __init__(self, master, theme, themes, command):
        super().__init__(master, fg_color="transparent")
        see_through = getattr(self.winfo_toplevel(), "scene", None) is not None
        font, name = ctk.CTkFont(family(self, theme), 13 + theme.size), f"Theme: {theme.name}"
        inside = self
        if see_through:
            inside = glass.Pane(self)
            inside.pack()
            self.label = glass.Text(inside, name, font, theme.muted, width=140, anchor="e")
        else:
            self.label = ctk.CTkLabel(self, text=name, text_color=theme.muted, width=140, anchor="e", font=font)
        self.label.pack(side="left", padx=(0, 8))
        d = round(24 * self._get_widget_scaling())
        self.pictures = []
        for name, t in themes.items():
            swatch = self._swatch(d, t, theme, name == theme.name, see_through)
            if see_through:
                box = glass.Text(inside, image=swatch)
                box.pack(side="left", padx=2)
                c = box.art
                c.configure(cursor="hand2", takefocus=1)
            else:
                c = tk.Canvas(self, width=d, height=d, highlightthickness=0, bd=0, bg=theme.page, cursor="hand2", takefocus=1)
                pic = ImageTk.PhotoImage(swatch)
                self.pictures.append(pic)
                c.create_image(0, 0, anchor="nw", image=pic)
                c.pack(side="left", padx=2)
            for event in ("<Enter>", "<FocusIn>"):
                c.bind(event, lambda *_, n=name: self.label.configure(text=f"Theme: {n}"))
            for event in ("<Leave>", "<FocusOut>"):
                c.bind(event, lambda *_: self.label.configure(text=f"Theme: {theme.name}"))
            for event in ("<ButtonRelease-1>", "<space>", "<Return>"):
                c.bind(event, lambda *_, n=name: command(n))

    @staticmethod
    def _swatch(d, t, current, chosen, see_through=False):
        n = d * 4
        back = (*ImageColor.getrgb(current.page), 0 if see_through else 255)
        img = Image.new("RGBA", (n, n), back)
        draw = ImageDraw.Draw(img)
        if chosen:
            draw.ellipse((0, 0, n - 1, n - 1), fill=current.text)
            draw.ellipse((n * .08, n * .08, n * .92, n * .92), fill=back)
        box = (n * .16, n * .16, n * .84, n * .84)
        draw.ellipse(box, fill=t.page)
        draw.pieslice(box, -45, 135, fill=t.accent)
        draw.ellipse(box, outline=mix(current.page, current.text, 0.35), width=n // 32)
        return img.resize((d, d), Image.LANCZOS)


@lru_cache(maxsize=None)
def _installed():
    return frozenset(tkfont.families())


def family(_widget, theme):
    return next((f for f in theme.fonts if f in _installed()), "Segoe UI")


def set_icon(window, theme):
    """The crown in the theme's colors, for the title bar and the taskbar."""
    path = os.path.join(tempfile.gettempdir(), f"rr2bot_{theme.name}.ico")
    try:
        if not os.path.exists(path):
            paint_logo(256, theme, theme.page).save(path, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 256)])
        window.iconbitmap(path)
    except (OSError, tk.TclError):
        pass


def tint_title_bar(window, theme):
    """Windows 11 paints the title bar in the page color; older versions ignore it."""
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        for attribute, color in ((35, theme.page), (36, theme.text)):
            r, g, b = ImageColor.getrgb(color)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(ctypes.c_int(r | g << 8 | b << 16)), 4)
    except (AttributeError, OSError):
        pass

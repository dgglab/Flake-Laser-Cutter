"""Small reusable tkinter widgets for the main app."""

from typing import Callable, Optional

import tkinter as tk
from tkinter import ttk


class ScrollPanel:
    """A panel whose scrollbar only appears when the contents do not fit.

    Put widgets in `.inner`. Nothing inside may wrap to the panel width, or
    showing the bar would change the height that decided to show it.

    `stretch` makes the contents fill the panel height when they fit, so a child
    packed with expand=True grows with the window. That also pins the contents'
    height, which stops Tk reporting later growth, so a stretched panel needs a
    refresh() call whenever its contents change.
    """

    def __init__(self, parent, width: Optional[int] = None, padding=None,
                 stretch: bool = False, background="white"):
        self.stretch = stretch
        self.frame = ttk.Frame(parent)
        self.canvas = tk.Canvas(self.frame, highlightthickness=0, background=background,
                                **({"width": width} if width else {}))
        self.scroll = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)

        self.inner = ttk.Frame(self.canvas, **({"padding": padding} if padding else {}))
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)

    def _on_inner(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.refresh()

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)
        self.refresh()

    def refresh(self):
        view, need = self.canvas.winfo_height(), self.inner.winfo_reqheight()
        # Height 0 means "as tall as the contents ask for", which is what lets Tk
        # tell us when they grow.
        self.canvas.itemconfigure(self._window,
                                  height=view if (self.stretch and need <= view) else 0)
        if need > view and not self.scroll.winfo_ismapped():
            # before= the canvas, or the canvas keeps the whole width it expanded
            # into and the bar gets packed into nothing.
            self.scroll.pack(side="right", fill="y", before=self.canvas)
        elif need <= view and self.scroll.winfo_ismapped():
            self.scroll.pack_forget()
            self.canvas.yview_moveto(0.0)

    def holds(self, widget) -> bool:
        """Whether `widget` is this panel or sits inside it."""
        path, mine = str(widget), str(self.frame)
        return path == mine or path.startswith(mine + ".")

    def wheel(self, delta: int):
        if self.scroll.winfo_ismapped():
            self.canvas.yview_scroll(int(-delta / 120), "units")


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tw = None
        self.widget.bind("<Enter>", self.show)
        self.widget.bind("<Leave>", self.hide)

    def show(self, _=None):
        try:
            x, y, _, _ = self.widget.bbox("insert")
        except Exception:
            x, y = 0, 0
        x += self.widget.winfo_rootx() + 22
        y += self.widget.winfo_rooty() + 18

        self.tw = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(
            tw, text=self.text, justify="left",
            background="#ffffe0", relief="solid", borderwidth=1,
            font=("Segoe UI", 9), wraplength=250
        )
        lbl.pack(ipadx=5, ipady=3)

    def hide(self, _=None):
        if self.tw is not None:
            self.tw.destroy()
            self.tw = None


class PlaceholderEntry(ttk.Entry):
    """Entry that shows a greyed-out default until the user types something."""

    def __init__(self, parent, placeholder: str, on_change: Callable[[], None], **kwargs):
        self.var = tk.StringVar()
        super().__init__(parent, textvariable=self.var, **kwargs)
        self.placeholder = str(placeholder)
        self.on_change = on_change
        self._is_placeholder = False

        self.bind("<FocusIn>", self._focus_in)
        self.bind("<FocusOut>", self._focus_out)
        self.bind("<KeyRelease>", self._key_rel)
        self._show_placeholder()

    def _show_placeholder(self):
        self._is_placeholder = True
        self.var.set(self.placeholder)
        self.configure(foreground="gray")

    def _hide_placeholder(self):
        if self._is_placeholder:
            self.var.set("")
            self.configure(foreground="black")
            self._is_placeholder = False

    def _focus_in(self, _):
        self._hide_placeholder()

    def _focus_out(self, _):
        if self.var.get().strip() == "":
            self._show_placeholder()

    def _key_rel(self, _):
        if not self._is_placeholder:
            self.on_change()

    def get_value_or_default(self, caster=float):
        txt = self.var.get().strip()
        if self._is_placeholder or txt == "":
            return caster(self.placeholder)
        return caster(txt)


class HoldToRepeat:
    """Fire `callback` once per click, then repeat every `repeat_ms` only once
    the button has been held for `delay_ms`.

    The widget must NOT also carry a `command=`: that fires again on release,
    so a single click would count twice.
    """

    def __init__(self, root: tk.Misc, callback: Callable[[], None],
                 repeat_ms: int = 5, delay_ms: int = 500):
        self._root = root
        self._callback = callback
        self._repeat_ms = repeat_ms
        self._delay_ms = delay_ms
        self._active = False
        self._job = None

    def bind(self, widget) -> None:
        widget.bind("<ButtonPress-1>", self._start, add="+")
        widget.bind("<ButtonRelease-1>", self._stop, add="+")
        widget.bind("<Leave>", self._stop, add="+")

    def _start(self, event=None):
        # A disabled ttk button still delivers the binding.
        if event is not None and "disabled" in getattr(event.widget, "state", tuple)():
            return
        self._active = True
        self._callback()
        self._job = self._root.after(self._delay_ms, self._tick)

    def _stop(self, _event=None):
        self._active = False
        if self._job is not None:
            try:
                self._root.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def _tick(self):
        if not self._active:
            return
        self._callback()
        self._job = self._root.after(self._repeat_ms, self._tick)


def format_trimmed_number(val: float, decimals: int = 2) -> str:
    """1.00 -> "1", 1.50 -> "1.5". Never returns an empty string."""
    s = f"{val:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s else "0"

"""Small reusable tkinter widgets for the main app."""

import bisect
import math
import re
from typing import Callable, List, Optional, Tuple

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
    """A note that appears below a widget once the pointer has rested on it.

    It is placed below the widget, or above it at the bottom of the screen, and
    never under the pointer: a tip under the pointer takes the pointer off the
    widget, which hides the tip, which puts the pointer back -- a flicker that
    lasts as long as the pointer stays. Pressing the widget hides it.
    """

    DELAY_MS = 450

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tw = None
        self._job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def _schedule(self, _=None):
        self._cancel()
        self._job = self.widget.after(self.DELAY_MS, self.show)

    def _cancel(self):
        if self._job is not None:
            self.widget.after_cancel(self._job)
            self._job = None

    def show(self, _=None):
        self._job = None
        if self.tw is not None or not self.widget.winfo_ismapped():
            return
        self.tw = tw = tk.Toplevel(self.widget)
        tw.withdraw()
        tw.wm_overrideredirect(True)
        tk.Label(tw, text=self.text, justify="left", background="#ffffe0",
                 relief="solid", borderwidth=1, font=("Segoe UI", 9),
                 wraplength=250).pack(ipadx=5, ipady=3)
        tw.update_idletasks()
        w, h = tw.winfo_reqwidth(), tw.winfo_reqheight()
        x = min(self.widget.winfo_rootx(), tw.winfo_screenwidth() - w)
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 2
        if y + h > tw.winfo_screenheight():
            y = self.widget.winfo_rooty() - h - 2
        tw.wm_geometry(f"+{max(x, 0)}+{max(y, 0)}")
        tw.deiconify()

    def hide(self, _=None):
        self._cancel()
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


MOVES = ("fast", "slow", "off")


def _is_number(text: str) -> bool:
    try:
        return math.isfinite(float(text))
    except ValueError:
        return False


class PointTable:
    """A small spreadsheet of points: X and Y in µm, and how the laser moves to
    each point, as one of three tick columns.

    The last row is always empty, and typing into it is what adds a point; a
    row whose X and Y are both cleared disappears. Cells are selected as in a
    spreadsheet -- click, drag, Shift+click, a row number or a column heading,
    Ctrl+A -- and Delete or Backspace clears them. Pressing on a move column and
    dragging sets that move on every row the pointer crosses. Ctrl+C and Ctrl+V
    copy and paste tab-, comma- or space-separated text, so columns can come
    straight from a spreadsheet; a third pasted column of fast, slow or off sets
    the moves too.

    The first point is where the cut starts, which is always reached with the
    laser off, so its row has no move to choose.
    """

    COLUMNS = (("", 30), ("X (µm)", 84), ("Y (µm)", 84), ("fast", 46), ("slow", 46), ("off", 46))
    ROW_H = 22
    EDIT = (1, 2)          # the X and Y columns
    FIRST_MOVE = 3         # MOVES[k] is column FIRST_MOVE + k

    INK, MUTED, BAD = "#1a1a1a", "#7F848E", "#B04A4A"
    GRID, HEAD, HEAD_PICKED, PICKED, ACTIVE = "#d6d6d6", "#f2f2f2", "#c9d9ec", "#dce8f6", "#2F6FB0"

    def __init__(self, parent, on_change: Callable[[], None], font=("Segoe UI", 9)):
        self.on_change = on_change
        self.font = font
        self.bold = (font[0], font[1], "bold")
        self._x = [0]
        for _title, width in self.COLUMNS:
            self._x.append(self._x[-1] + width)
        self.canvas = tk.Canvas(parent, width=self._x[-1], background="white",
                                highlightthickness=1, highlightbackground=self.GRID,
                                highlightcolor=self.ACTIVE, takefocus=1)
        self._rows: List[List[str]] = [["", "", "fast"]]
        self._anchor = (0, 1)    # the cell typing goes into
        self._corner = (0, 1)    # the far corner of the selection
        self._dragging: Optional[str] = None   # "cells", "rows", or a move being set
        self._editor: Optional[tk.Entry] = None
        self._editor_item = None
        self._edit_cell = (0, 1)
        self._edit_before = ""
        self._tab_origin: Optional[int] = None   # column a run of Tabs began in
        self._enabled = True
        for seq, fn in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._drag),
                        ("<ButtonRelease-1>", self._release),
                        ("<Double-Button-1>", self._double), ("<Key>", self._key),
                        ("<Control-c>", self._copy), ("<Control-C>", self._copy),
                        ("<Control-v>", self._paste), ("<Control-V>", self._paste),
                        ("<Control-a>", self._select_all), ("<Control-A>", self._select_all)):
            self.canvas.bind(seq, fn)
        self._redraw()

    # ----- what the app uses
    def rows(self) -> List[Tuple[int, str, str, str]]:
        """(number, x, y, move) for every row with anything typed in it."""
        return [(n, x.strip(), y.strip(), move)
                for n, (x, y, move) in enumerate(self._rows, start=1)
                if x.strip() or y.strip()]

    def set_rows(self, rows: List[Tuple[str, str, str]]):
        """Replace the table with these (x, y, move) rows."""
        self._end_edit(keep=False, refocus=False)
        self._rows = [[x, y, move] for x, y, move in rows]
        self._anchor = self._corner = (0, 1)
        self._tidy()
        self._changed()

    def shift(self, dx: float, dy: float):
        """Move every point rigidly. A box still empty or half-typed is left."""
        for row in self._rows:
            for i, d in ((0, dx), (1, dy)):
                if _is_number(row[i]):
                    row[i] = format_trimmed_number(float(row[i]) + d, 3)
        self._changed()

    def set_enabled(self, enabled: bool):
        if not enabled:
            self._end_edit(refocus=False)
        self._enabled = enabled

    def focus(self):
        self.canvas.focus_set()

    # ----- model
    def _changed(self):
        self._redraw()
        self.on_change()

    def _tidy(self):
        """Drop rows with no X and no Y, and keep exactly one empty row at the end
        to type the next point into. A new empty row takes the move of the row
        above it, so a run of points of one kind needs no clicking."""
        filled = lambda row: row[0].strip() or row[1].strip()
        last = self._rows[-1] if self._rows else None
        rows = [row for row in self._rows if filled(row)]
        if last is not None and not filled(last):
            rows.append(last)
        else:
            rows.append(["", "", rows[-1][2] if rows and rows[-1][2] in MOVES else "fast"])
        self._rows = rows
        top = len(rows) - 1
        self._anchor = (min(self._anchor[0], top), self._anchor[1])
        self._corner = (min(self._corner[0], top), self._corner[1])

    def _selection(self) -> Tuple[int, int, int, int]:
        (r0, c0), (r1, c1) = self._anchor, self._corner
        return min(r0, r1), max(r0, r1), min(c0, c1), max(c0, c1)

    def _set_move(self, row: int, move: str):
        if self._rows[row][2] != move:
            self._rows[row][2] = move
            if row == len(self._rows) - 2:      # the empty row below follows
                self._rows[-1][2] = move
            self._changed()

    def _clear(self):
        r0, r1, c0, c1 = self._selection()
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                self._rows[r][c - 1] = ""
        self._anchor = self._corner = (r0, c0)
        self._tidy()
        self._changed()

    def _cell_at(self, x: float, y: float) -> Tuple[int, int]:
        """(row, column) under a canvas point, row -1 being the heading. Points
        past the edges are clamped, so a drag may run off the table."""
        col = max(0, min(len(self.COLUMNS) - 1, bisect.bisect_right(self._x, x) - 1))
        row = max(-1, min(len(self._rows) - 1, int(y // self.ROW_H) - 1))
        return row, col

    def _step(self, cell: Tuple[int, int], how: str) -> Tuple[int, int]:
        r, c = cell
        if how == "down":
            r += 1
        elif how == "up":
            r -= 1
        elif how == "next":
            r, c = (r, 2) if c == 1 else (r + 1, 1)
        elif how == "back":
            r, c = (r, 1) if c == 2 else (r - 1, 2)
        elif how == "left":
            c = 1
        elif how == "right":
            c = 2
        return max(0, min(r, len(self._rows) - 1)), c

    def _advance(self, cell: Tuple[int, int], how: str) -> Tuple[int, int]:
        """Where the cursor goes after Tab or Enter. As in a spreadsheet, Enter
        after a run of Tabs goes one row down to the column the run began in, so
        X, Tab, Y, Enter lands on the next point's X."""
        if how == "next" and self._tab_origin is None:
            self._tab_origin = cell[1]
        if how == "down" and self._tab_origin is not None:
            cell, self._tab_origin = (cell[0], self._tab_origin), None
        elif how not in ("next", "back"):
            self._tab_origin = None
        return self._step(cell, how)

    # ----- mouse
    def _press(self, e):
        if not self._enabled:
            return
        self._end_edit()
        self.canvas.focus_set()
        self._tab_origin = None
        row, col = self._cell_at(e.x, e.y)
        top = len(self._rows) - 1
        if row < 0:
            if col in self.EDIT:        # a heading selects its whole column
                self._anchor, self._corner = (0, col), (top, col)
                self._redraw()
            return
        if col >= self.FIRST_MOVE:
            if row > 0:
                self._dragging = MOVES[col - self.FIRST_MOVE]
                self._set_move(row, self._dragging)
            return
        extend = e.state & 0x1
        if col == 0:                    # a row number selects the row
            self._dragging = "rows"
            if extend:
                self._corner = (row, 2)
            else:
                self._anchor, self._corner = (row, 1), (row, 2)
        else:
            self._dragging = "cells"
            if extend:
                self._corner = (row, col)
            else:
                self._anchor = self._corner = (row, col)
        self._redraw()

    def _drag(self, e):
        if not self._enabled or self._dragging is None:
            return
        row, col = self._cell_at(e.x, e.y)
        row = max(row, 0)
        if self._dragging in MOVES:
            if row > 0:
                self._set_move(row, self._dragging)
            return
        corner = (row, 2) if self._dragging == "rows" else (row, min(max(col, 1), 2))
        if corner != self._corner:
            self._corner = corner
            self._redraw()

    def _release(self, _e):
        self._dragging = None

    def _double(self, e):
        row, col = self._cell_at(e.x, e.y)
        if self._enabled and row >= 0 and col in self.EDIT:
            self._anchor = self._corner = (row, col)
            self._begin_edit(None)

    # ----- keyboard
    def _key(self, e):
        if not self._enabled or self._editor is not None:
            return None
        key, shift = e.keysym, bool(e.state & 0x1)
        if key in ("Delete", "BackSpace"):
            self._clear()
            return "break"
        if key in ("Tab", "ISO_Left_Tab"):
            self._anchor = self._corner = self._advance(
                self._anchor, "back" if shift or key == "ISO_Left_Tab" else "next")
            self._redraw()
            return "break"
        arrows = {"Up": "up", "Down": "down", "Left": "left", "Right": "right",
                  "Return": "down", "KP_Enter": "down"}
        if key in arrows:
            if shift and key in ("Up", "Down", "Left", "Right"):
                self._corner = self._step(self._corner, arrows[key])
            elif key in ("Return", "KP_Enter"):
                self._anchor = self._corner = self._advance(self._anchor, "down")
            else:
                self._tab_origin = None
                self._anchor = self._corner = self._step(self._anchor, arrows[key])
            self._redraw()
            return "break"
        if key == "F2":
            self._begin_edit(None)
            return "break"
        if e.char and e.char.isprintable() and not e.state & 0x4:
            self._begin_edit(e.char)
            return "break"
        return None

    def _select_all(self, _e=None):
        self._anchor, self._corner = (0, 1), (len(self._rows) - 1, 2)
        self._redraw()
        return "break"

    # ----- editing a cell
    def _begin_edit(self, text: Optional[str]):
        """An entry over the anchor cell: with `text` it replaces the cell, as
        typing over a spreadsheet cell does; with None it edits what is there."""
        row, col = self._anchor
        self._corner = self._anchor
        self._edit_cell = (row, col)
        self._edit_before = self._rows[row][col - 1]
        var = tk.StringVar(value=self._edit_before if text is None else text)
        ent = tk.Entry(self.canvas, textvariable=var, font=self.font, relief="flat",
                       highlightthickness=2, highlightcolor=self.ACTIVE,
                       highlightbackground=self.ACTIVE)
        x0 = self._x[col]
        self._editor_item = self.canvas.create_window(
            x0, (row + 1) * self.ROW_H, window=ent, anchor="nw",
            width=self._x[col + 1] - x0, height=self.ROW_H)
        self._editor = ent
        # The path is redrawn as the number is typed, not only once it is done.
        var.trace_add("write", lambda *_: self._live(var.get()))
        for seq, how in (("<Return>", "down"), ("<KP_Enter>", "down"), ("<Tab>", "next"),
                         ("<Shift-Tab>", "back"), ("<Up>", "up"), ("<Down>", "down")):
            ent.bind(seq, lambda _e, h=how: self._end_edit(move=h))
        ent.bind("<Escape>", lambda _e: self._end_edit(keep=False))
        ent.bind("<FocusOut>", lambda _e: self._end_edit(refocus=False))
        ent.focus_set()
        ent.icursor("end")
        if text is not None:
            self._live(text)

    def _live(self, value: str):
        row, col = self._edit_cell
        self._rows[row][col - 1] = value
        self.on_change()

    def _end_edit(self, move: Optional[str] = None, keep: bool = True, refocus: bool = True):
        ent, self._editor = self._editor, None
        if ent is None:
            return "break"
        row, col = self._edit_cell
        self._rows[row][col - 1] = ent.get().strip() if keep else self._edit_before
        self.canvas.delete(self._editor_item)
        ent.destroy()
        emptied = not (self._rows[row][0].strip() or self._rows[row][1].strip())
        target = self._advance((row, col), move) if move else (row, col)
        if emptied and row < len(self._rows) - 1 and target[0] > row:
            target = (target[0] - 1, target[1])     # the row below slides up into place
        self._tidy()
        top = len(self._rows) - 1
        self._anchor = self._corner = (min(target[0], top), target[1])
        if refocus:
            self.canvas.focus_set()
        self._changed()
        return "break"

    # ----- clipboard
    def _copy(self, _e=None):
        r0, r1, c0, c1 = self._selection()
        lines = []
        for r in range(r0, r1 + 1):
            x, y, move = self._rows[r]
            if not (x or y):
                continue
            cells = [x, y][c0 - 1:c1]
            if (c0, c1) == (1, 2) and r > 0:
                cells.append(move)
            lines.append("\t".join(cells))
        self.canvas.clipboard_clear()
        self.canvas.clipboard_append("\n".join(lines))
        return "break"

    def _paste(self, _e=None):
        if not self._enabled:
            return "break"
        try:
            text = self.canvas.clipboard_get()
        except tk.TclError:
            return "break"
        lines = [re.split(r"[\t,;\s]+", line.strip()) for line in text.splitlines() if line.strip()]
        if not lines:
            return "break"
        row0, col0 = self._anchor
        for i, fields in enumerate(lines):
            r = row0 + i
            while r >= len(self._rows):
                self._rows.append(["", "", self._rows[-1][2]])
            for k, field in enumerate(fields):
                c = col0 + k
                if c in self.EDIT:
                    self._rows[r][c - 1] = field
                elif c == self.EDIT[-1] + 1 and field.lower() in MOVES:
                    self._rows[r][2] = field.lower()
        widest = max(len(fields) for fields in lines)
        self._anchor, self._corner = (row0, col0), (row0 + len(lines) - 1, min(2, col0 + widest - 1))
        self._tidy()
        self._changed()
        return "break"

    # ----- drawing
    def _redraw(self):
        c, x, h = self.canvas, self._x, self.ROW_H
        c.delete("cells")      # everything but an open cell editor
        r0, r1, c0, c1 = self._selection()
        several = (r0, c0) != (r1, c1)
        top = len(self._rows) - 1

        def box(col0, row, col1, fill):
            y0 = (row + 1) * h
            c.create_rectangle(x[col0], y0, x[col1], y0 + h, fill=fill, outline=self.GRID,
                               tags="cells")

        def write(px, row, text, colour=self.INK, anchor="w", font=None):
            c.create_text(px, (row + 1.5) * h, text=text, fill=colour, anchor=anchor,
                          font=font or self.font, tags="cells")

        for col, (title, _w) in enumerate(self.COLUMNS):
            box(col, -1, col + 1, self.HEAD)
            write((x[col] + x[col + 1]) / 2, -1, title, anchor="center", font=self.bold)

        for r, (xs, ys, move) in enumerate(self._rows):
            picked = r0 <= r <= r1
            box(0, r, 1, self.HEAD_PICKED if picked and (c0, c1) == (1, 2) else self.HEAD)
            if r < top:
                write(x[1] - 6, r, str(r + 1), colour=self.MUTED, anchor="e")
            for col, value in ((1, xs), (2, ys)):
                box(col, r, col + 1, self.PICKED if several and picked and c0 <= col <= c1 else "white")
                if value:
                    write(x[col] + 5, r, value, colour=self.INK if _is_number(value) else self.BAD)
            if r == 0:
                box(self.FIRST_MOVE, r, len(self.COLUMNS), self.HEAD)
                write((x[self.FIRST_MOVE] + x[-1]) / 2, r, "start, laser off",
                      colour=self.MUTED, anchor="center")
                continue
            for k, name in enumerate(MOVES):
                col = self.FIRST_MOVE + k
                box(col, r, col + 1, "white")
                cx, cy, on = (x[col] + x[col + 1]) / 2, (r + 1.5) * h, move == name
                c.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, width=1.5,
                              outline=self.ACTIVE if on else self.MUTED,
                              fill=self.ACTIVE if on else "white", tags="cells")

        ar, ac = self._anchor
        c.create_rectangle(x[ac] + 1, (ar + 1) * h + 1, x[ac + 1] - 1, (ar + 2) * h - 1,
                           outline=self.ACTIVE, width=2, tags="cells")
        c.configure(height=(len(self._rows) + 1) * h)


def format_trimmed_number(val: float, decimals: int = 2) -> str:
    """1.00 -> "1", 1.50 -> "1.5". Never returns an empty string."""
    s = f"{val:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s else "0"

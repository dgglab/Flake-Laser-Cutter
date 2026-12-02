# Isolate the kept area first — design

Date: 2026-12-02 · Branch: `jordan/isolate-first` · Status: approved by Jordan

## Why

Rhombohedral (ABC) graphene domains cut out with the free-shape planner sometimes
revert to Bernal (ABA) stacking at some point during the cut. The working
hypothesis is that laser heating drives domain-wall motion. Today the free-shape
plan keeps the domain mechanically and thermally attached to the surrounding
sheet for almost the whole cut: the raster fill sweeps past it on both sides,
line after line, and in-plane conduction through the graphene carries that heat
into the domain. When and where the reversion happens is not known, and checking
with Raman spectra partway through a cut is not possible, so the change is to the
cut path only.

The aim is to cut the domain free first, with as little exposure close to it as
possible, and only then clear the excess material.

## Goals

- An option for free shapes (and rotated rectangles, which use the same planner)
  that cuts a closed **isolation band** around the kept area before anything else.
- The band is thick enough that stage drift between cutting the band and cutting
  the fill cannot leave a strip of uncut material between them.
- The innermost ring of the band is the first laser-on cut in the plan, so the
  domain is detached as early as possible.

## Non-goals

- Axis-aligned rectangle cutouts. Their outward spiral already starts with the
  ring next to the kept rectangle.
- Pausing for, or integrating, Raman checks.
- Repeating the isolation loop as separate passes (the band's thickness replaces this).
- Ordering the fill by distance from the domain, and cutting a moat first then
  clearing inward (considered and rejected, below).

## Anti-goals

- Any extra laser exposure right against the domain beyond what the band needs:
  no fast-move staircase there (each fast move dwells ~0.15 s with the shutter
  open, `speed_analysis/README.md`), and the fill must not come back to the
  domain edge.
- Weakening the existing legality guarantee (`_assert_ops_legal`): no laser-on
  centreline may come closer to the kept shape than the clearance.

## Approaches considered

- **A. Isolation band of line-scan rings first, then the existing plan
  (chosen).** Reuses the inner-safe-layer offset rings, which are accurate at any
  angle and have no stage-corner dwells. Costs about 10 s per edge per ring.
- **B. Isolation loop as a fast staircase** (reuse `zigzag_safe_edge`). Faster
  for shapes with many edges, but puts a corner dwell every step right against
  the domain. Rejected.
- **C. Moat first, then clear inward.** Detaches the domain from the large sheet
  without the laser coming close at first, but the final cut at the domain edge
  then happens on a small island that cannot spread heat into the sheet. Rejected.

## Design

### Settings

| Key | Kind | Default | Meaning |
| --- | --- | --- | --- |
| `isolate_first` | switch (like `zigzag_safe_edge`) | off | Cut the isolation band before anything else. |
| `isolation_width_um` | parameter | 2.0 | Width of material the band ablates, measured outward from the inner edge of ring 0's footprint. |
| `drift_allowance_um` | parameter | 1.0 | How far the fill's footprint overlaps into the band, so drift up to this much leaves no gap. |

The 1 µm default comes from the README's "expect roughly 1 µm of offset".

The switch goes in `design_file.SWITCHES`. Both parameters go in
`run.PARAMETERS` and `gui_app.FREE_GEOMETRY_KEYS`, and like the other params they
are written to the design block and run log. A file without them reads back as
"off" with the defaults.

### Geometry

Let `c` = clearance (beam radius + margin), `r` = beam radius,
`s` = spacing (beam size − overlap).

- **Ring count:** `n = max(1, ceil((isolation_width_um − beam_size) / s) + 1)`,
  the fewest rings whose combined footprint `(n−1)·s + beam_size` is at least the
  requested width. With the defaults (0.66 µm spot, 0.46 µm pitch, 2 µm width)
  that is n = 4.
- **Ring k** (k = 0 … n−1) is the kept shape's boundary offset by `c + k·s`,
  exactly as inner safe layer k is today (`_offset_paths(geom.safe_poly, c + k·s, legal_clip, beam_size)`).
- **Band outer footprint edge:** `B = c + (n−1)·s + r` from the kept shape.
- **Fill:** its region is cut back from the kept shape by
  `B − drift_allowance_um + r` instead of the current `c + inner_setback`.
  Its footprint therefore overlaps the band by `drift_allowance_um`.

### Order of the plan when `isolate_first` is on

1. Band rings, innermost (ring 0) first, working outward. Rings within one layer
   are ordered for short travel as now (`_order_paths`). Ring 0 is the first
   laser-on op of the plan.
2. Outer (remove-edge) line-scan layers, if `safe_layers_outer` ≠ 0, as now.
3. Raster fill, as now, over the reduced region.

When `isolate_first` is on, `safe_layers_inner`, `safe_edge_gap_um` and
`zigzag_safe_edge` are ignored: the band takes their place. The GUI disables
those three controls while the switch is ticked *(my call: disabling rather than
hiding keeps the layout stable)*.

### Validation (raised as `ValueError` from the planner, so any caller gets it)

- `isolation_width_um` must be ≥ the spot size (one ring minimum).
- `0 ≤ drift_allowance_um < isolation_width_um`. Otherwise the fill footprint
  would reach the kept shape's clearance line.
- No kept shape drawn → error: "Isolate first needs an area to keep."

### Warnings (in `PlanResult.warnings`, shown in the status bar as now)

- If ring 0 does not come back as closed rings around every kept polygon (it was
  clipped because the kept shape touches or crosses the remove outline), warn
  that the domain cannot be fully isolated.
- If a deeper ring comes back empty before `n` (the band is wider than the room
  available), warn that the band is thinner than asked.

### Legality

`_assert_ops_legal` keeps its current `allow_safe = c`. The band rings sit at
`c + k·s ≥ c` and the fill sits further out than that, so the existing check
covers the new path unchanged.

### GUI

A checkbox "Isolate keep area first" in the fill frame, beside "Zigzag keep
edge first", with a tooltip explaining the order and the drift overlap. Two
entries, "Isolation width (µm)" and "Drift allowance (µm)", are active only when
it is ticked. The checkbox triggers re-planning like the existing switches
(`_on_fill_option_change`). The design block and run log record `isolate_first`
next to `zigzag_safe_edge` (`gui_app.py:742`, `:767`, `:2448`).

### Cost

One line scan (~9.6 s including setup) per kept-shape edge per ring. A
six-edged domain with the default 4 rings adds 24 scans, about 4 minutes.

## Left to the builder

- Whether band rings get their own `PassType` (e.g. `ISOLATE`) for a distinct
  preview colour, or reuse `OUTLINE`.
- Test layout. The repo has no tests yet. Add pytest tests for the planner only
  (no GUI, no hardware), run with `uv run --with pytest pytest`, covering:
  ring 0 being the first laser-on op; the ring count; the fill-to-band overlap
  equalling the drift allowance; the validation errors; the touching-edge
  warning; and the legality check passing.
- README: a short paragraph under "Four ways to define a cut → Free shape".

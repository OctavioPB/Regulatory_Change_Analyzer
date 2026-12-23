"""The anchor-case chart: system IMOR, total portfolio and credit cards, with both definition changes.

Usage (after ``dbt build`` in ``dbt/bank_metrics``; needs the ``metrics`` extra)::

    python -m src.metric_impact.chart --db dbt/bank_metrics/target/bank_metrics.duckdb \
        --out docs/metric-impact/imor_definition_breaks.svg

Rules (CONTEXT.md, dbt/bank_metrics/CLAUDE.md):
- Each point is the figure as **first published**: the bulletin of that month when it exists, otherwise the
  earliest bulletin that printed it. Restated figures are not mixed in.
- A line never joins two definition versions, nor two months with a gap between them.
- The chart says "definition change", never what caused the movement.
- The figure carries its own citation: source, bulletins drawn and the date they were collected. The data
  are open on that condition, and a note in a README does not travel with the image.

A static SVG with no scripts: GitHub renders it as an image. Colours are slots 1 and 2 of the dataviz
skill's validated categorical palette, on a white surface.
"""
from __future__ import annotations

import argparse
import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

SERIES = (("imor_total", "Total portfolio", "#257de0"), ("imor_cards", "Credit cards", "#f47230"))
BREAKS = ((dt.date(2022, 1, 1), "v1 → v2: IFRS 9 stages", "Jan 2022 bulletin, resolution of 2020"),
          (dt.date(2023, 3, 1), "v2 → v3: fair value removed", "Mar 2023 bulletin, footnote only"))
TEXT, TEXT_2, GRID, SURFACE = "#191919", "#666666", "#e5e5e5", "#ffffff"


@dataclass(frozen=True)
class Point:
    period: dt.date
    version: int
    value: float
    bulletin: dt.date | None = None
    collected_on: dt.date | None = None


def first_published(rows: list[tuple]) -> list[Point]:
    """rows: (bulletin, period, definition_version, value_published[, collected_on]). One point per period:
    the earliest bulletin that printed a value for it."""
    best: dict[dt.date, tuple] = {}
    for row in rows:
        bulletin, period, version, value = row[:4]
        if value is None:
            continue
        if period not in best or bulletin < best[period][0]:
            best[period] = (bulletin, version, value, row[4] if len(row) > 4 else None)
    return [Point(p, v, float(x), b, c) for p, (b, v, x, c) in sorted(best.items())]


def source_note(series: dict[str, list[Point]]) -> str:
    """The citation the figure carries: source, the bulletins drawn and the collection date. The data are
    open on the condition that every use cites the source with the date it was collected."""
    pts = [p for s in series.values() for p in s if p.bulletin]
    if not pts or any(p.collected_on is None for p in pts):
        raise ValueError("points without a collection date: every figure must be cited with it")
    bulletins = sorted({p.bulletin for p in pts})
    dates = sorted({p.collected_on for p in pts})
    when = (f"collected {dates[0].isoformat()}" if len(dates) == 1
            else f"collected {dates[0].isoformat()} to {dates[-1].isoformat()}")
    return (f"Source: CNBV, Boletín estadístico de Banca Múltiple, {len(bulletins)} bulletins "
            f"{bulletins[0]:%Y-%m} to {bulletins[-1]:%Y-%m}, portafolioinfo.cnbv.gob.mx, {when}.")


def _next_month(d: dt.date) -> dt.date:
    return dt.date(d.year + d.month // 12, d.month % 12 + 1, 1)


def segments(points: list[Point]) -> list[list[Point]]:
    """Split where the definition version changes or a month is missing."""
    out: list[list[Point]] = []
    for p in points:
        if out and out[-1][-1].version == p.version and _next_month(out[-1][-1].period) == p.period:
            out[-1].append(p)
        else:
            out.append([p])
    return out


def render_svg(series: dict[str, list[Point]], width: int = 860, height: int = 440) -> str:
    left, right, top, bottom = 56, 150, 100, 40
    pts = [p for s in series.values() for p in s]
    if not pts:
        raise ValueError("no data to draw")
    x0, x1 = min(p.period for p in pts), max(p.period for p in pts)
    y_max = max(4.0, max(p.value for p in pts) * 1.1)
    months = (x1.year - x0.year) * 12 + x1.month - x0.month or 1

    def x(d: dt.date) -> float:
        return left + ((d.year - x0.year) * 12 + d.month - x0.month) / months * (width - left - right)

    def y(v: float) -> float:
        return top + (1 - v / y_max) * (height - top - bottom)

    e = []
    e.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
             f'height="{height}" font-family="system-ui, -apple-system, Segoe UI, sans-serif" role="img" '
             f'aria-labelledby="t d">')
    e.append('<title id="t">System IMOR, Mexican multiple banking, as first published</title>')
    e.append('<desc id="d">Delinquency ratio of the total portfolio and of credit cards, monthly. The line is '
             'cut at the two definition changes (January 2022 and the March 2023 bulletin) and at months '
             f'with no bulletin. {escape(source_note(series))}</desc>')
    e.append(f'<rect width="{width}" height="{height}" fill="{SURFACE}"/>')
    e.append(f'<text x="{left}" y="26" font-size="16" font-weight="600" fill="{TEXT}">'
             'System IMOR (%), as first published</text>')
    e.append(f'<text x="{left}" y="46" font-size="12" fill="{TEXT_2}">Same name, three formulas. '
             'Lines are not joined across a definition change or a missing month.</text>')
    # Grid and y axis
    step = 1.0
    v = 0.0
    while v <= y_max + 1e-9:
        e.append(f'<line x1="{left}" x2="{width - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRID}" '
                 f'stroke-width="1"/>')
        e.append(f'<text x="{left - 8}" y="{y(v) + 4:.1f}" font-size="11" fill="{TEXT_2}" '
                 f'text-anchor="end">{v:.0f}</text>')
        v += step
    for year in range(x0.year, x1.year + 1):
        d = dt.date(year, 1, 1)
        if x0 <= d <= x1:
            e.append(f'<line x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{height - bottom}" y2="{height - bottom + 4}" '
                     f'stroke="{TEXT_2}"/>')
            e.append(f'<text x="{x(d):.1f}" y="{height - bottom + 17}" font-size="11" fill="{TEXT_2}" '
                     f'text-anchor="middle">{year}</text>')
    # Definition changes: reference lines in the secondary text colour, named
    for i, (d, name, note) in enumerate(BREAKS):
        if not x0 <= d <= x1:
            continue
        bx = x(d)
        e.append(f'<line x1="{bx:.1f}" x2="{bx:.1f}" y1="{top - 36}" y2="{height - bottom}" stroke="{TEXT_2}" '
                 f'stroke-width="1.5" stroke-dasharray="6 4"/>')
        # Above the plot, beside its line: the first to the left, the second to the right
        anchor, dx = ("end", -6) if i == 0 else ("start", 6)
        e.append(f'<text x="{bx + dx:.1f}" y="{top - 24}" font-size="11" fill="{TEXT}" '
                 f'text-anchor="{anchor}">{escape(name)}</text>')
        e.append(f'<text x="{bx + dx:.1f}" y="{top - 10}" font-size="11" fill="{TEXT_2}" '
                 f'text-anchor="{anchor}">{escape(note)}</text>')
    # Series: one path per unbroken segment, direct label at the end
    ends = []
    for metric_id, label, colour in SERIES:
        pts_s = series.get(metric_id, [])
        for seg in segments(pts_s):
            if len(seg) == 1:
                p = seg[0]
                e.append(f'<circle cx="{x(p.period):.1f}" cy="{y(p.value):.1f}" r="3" fill="{colour}"/>')
                continue
            d_attr = " ".join(f"{'M' if k == 0 else 'L'}{x(p.period):.1f},{y(p.value):.1f}"
                              for k, p in enumerate(seg))
            e.append(f'<path d="{d_attr}" fill="none" stroke="{colour}" stroke-width="2" '
                     f'stroke-linejoin="round" stroke-linecap="round"/>')
        if pts_s:
            last = pts_s[-1]
            ends.append([y(last.value), x(last.period), label, colour, last])
    ends.sort()
    for k in range(1, len(ends)):          # keep end labels at least 16px apart
        ends[k][0] = max(ends[k][0], ends[k - 1][0] + 16)
    for ly, lx, label, colour, last in ends:
        e.append(f'<circle cx="{lx:.1f}" cy="{y(last.value):.1f}" r="4" fill="{colour}" stroke="{SURFACE}" '
                 f'stroke-width="2"/>')
        e.append(f'<text x="{lx + 10:.1f}" y="{ly + 4:.1f}" font-size="12" fill="{TEXT}">{escape(label)} '
                 f'<tspan fill="{TEXT_2}">{last.value:.2f}</tspan></text>')
    e.append(f'<text x="{left}" y="{height - 8}" font-size="10" fill="{TEXT_2}">'
             f'{escape(source_note(series))} Formula version per each bulletin\'s note 5/.</text>')
    e.append("</svg>")
    return "\n".join(e) + "\n"


def load(db: Path) -> dict[str, list[Point]]:
    import duckdb

    con = duckdb.connect(str(db), read_only=True)
    try:
        return {metric_id: first_published(con.execute(
            f"select bulletin, period, definition_version, value_published, source_collected_on from metric_{metric_id} "
            "where entity = 'Sistema'").fetchall()) for metric_id, _, _ in SERIES}
    finally:
        con.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=Path("dbt/bank_metrics/target/bank_metrics.duckdb"))
    ap.add_argument("--out", type=Path, default=Path("docs/metric-impact/imor_definition_breaks.svg"))
    a = ap.parse_args(argv)
    a.out.write_text(render_svg(load(a.db)), encoding="utf-8")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

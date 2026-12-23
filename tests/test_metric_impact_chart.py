"""Anchor-case chart (src/metric_impact/chart.py): never joins a line across a definition change or a gap."""
import datetime as dt

import pytest

from src.metric_impact.chart import Point, first_published, render_svg, segments, source_note

D = dt.date
GOT = D(2026, 12, 23)


def cited(period, version, value, bulletin=None):
    return Point(period, version, value, bulletin or period, GOT)


def test_first_published_takes_the_earliest_bulletin_not_the_restatement():
    rows = [(D(2023, 1, 1), D(2022, 1, 1), 2, 2.595, GOT),     # restated a year later
            (D(2022, 1, 1), D(2022, 1, 1), 2, 2.437, GOT),     # the month's own bulletin
            (D(2022, 2, 1), D(2022, 1, 1), 2, 2.4373, GOT),
            (D(2022, 3, 1), D(2022, 3, 1), 2, None, GOT)]      # n.d.: no point, not zero
    assert first_published(rows) == [Point(D(2022, 1, 1), 2, 2.437, D(2022, 1, 1), GOT)]


def test_segments_break_at_a_definition_change_and_at_a_missing_month():
    pts = [Point(D(2021, 11, 1), 1, 2.1), Point(D(2021, 12, 1), 1, 2.05),
           Point(D(2022, 1, 1), 2, 2.44), Point(D(2022, 2, 1), 2, 2.43),
           Point(D(2022, 4, 1), 2, 2.4)]                  # March missing
    assert [[p.period.month for p in s] for s in segments(pts)] == [[11, 12], [1, 2], [4]]


def test_render_svg_is_static_and_marks_both_changes():
    series = {"imor_total": [cited(D(2021, 12, 1), 1, 2.05), cited(D(2022, 1, 1), 2, 2.44),
                             cited(D(2023, 3, 1), 3, 2.09), cited(D(2023, 4, 1), 3, 2.1)],
              "imor_cards": [cited(D(2021, 12, 1), 1, 3.28), cited(D(2022, 1, 1), 2, 2.51)]}
    svg = render_svg(series)
    assert svg.startswith("<svg") and "<script" not in svg
    assert "v1 → v2" in svg and "v2 → v3" in svg
    assert svg.count('stroke-dasharray="6 4"') == 2
    # Each version of the total is its own mark: no path runs from 2021 into 2022
    assert svg.count("<path") == 1          # only the two March–April 2023 points form a line
    assert "Credit cards" in svg and "Total portfolio" in svg
    assert "collected 2026-12-23" in svg and "4 bulletins 2021-12 to 2023-04" in svg


def test_a_figure_without_its_collection_date_is_not_drawn():
    with pytest.raises(ValueError, match="collection date"):
        render_svg({"imor_total": [Point(D(2022, 1, 1), 2, 2.44, D(2022, 1, 1), None)]})


def test_source_note_gives_the_range_of_collection_dates():
    note = source_note({"a": [Point(D(2022, 1, 1), 2, 2.4, D(2022, 1, 1), D(2026, 12, 23)),
                              Point(D(2022, 2, 1), 2, 2.4, D(2022, 2, 1), D(2027, 1, 5))]})
    assert "collected 2026-12-23 to 2027-01-05" in note and note.startswith("Source: CNBV")


def test_render_svg_needs_data():
    with pytest.raises(ValueError):
        render_svg({})

"""The chart in the README must match the saved runs."""

from xml.etree import ElementTree

from benchmark import chart


def test_the_chart_is_up_to_date():
    assert chart.CHART.read_text(encoding="utf-8") == chart.draw_saved_runs()


def test_bars_are_as_long_as_their_values():
    values = {("tools", "Before"): 50, ("tools", "After"): 25}
    values |= {("text", "Before"): 10, ("text", "After"): 40}
    drawn = ElementTree.fromstring(chart.draw(values))
    bars = [p.get("d") for p in drawn.findall(".//{*}path") if p.get("fill")]
    ends = [int(d.split("H")[1].split("q")[0]) + 4 for d in bars]
    assert [(end - chart.LEFT) / chart.PIXELS_PER_QUESTION for end in ends] == [50, 25, 10, 40]

"""Draw the results as results/chart.svg: uv run python -m benchmark.chart

Free: it reads the saved runs from before and after the instructions changed.
"""

from pathlib import Path

from agent.main import PROJECT
from benchmark.build import QUESTIONS
from benchmark.compare import load
from benchmark.run import RESULTS, read_questions
from benchmark.score import summarise

CHART = PROJECT / "results" / "chart.svg"
RUNS = {"Before": "2026-12-31_124045", "After": "2026-12-31_125456"}
SETUPS = {"tools": "With tools", "text": "Report text, no tools"}
COLORS = {"Before": "#84b9f3", "After": "#1b64be"}

LEFT, PIXELS_PER_QUESTION, BAR, TOP = 170, 8, 20, 92


def count_correct(setup: str, when: str, results: Path = RESULTS) -> int:
    run = load(results / f"{RUNS[when]}_full_{setup}", read_questions(QUESTIONS))
    return summarise(run["graded"])["all"]["correct"]


def draw(correct: dict[tuple[str, str], int]) -> str:
    """The chart as SVG. The keys are (setup, "Before" or "After")."""
    parts = []

    def text(x, y, words, size=13, color="#666666", more=""):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}"{more}>{words}</text>')

    text(20, 30, "Correct answers out of 50", 16, "#191919", ' font-weight="600"')
    x = 20
    for when, color in COLORS.items():
        parts.append(f'<rect x="{x}" y="46" width="12" height="12" rx="2" fill="{color}"/>')
        text(x + 18, 57, f"{when} the instructions changed")
        x += 220

    bottom = TOP + 2 * 66 - 14
    for tick in range(0, 51, 10):
        x = LEFT + tick * PIXELS_PER_QUESTION
        color = "#c2c2c2" if tick == 0 else "#e7e7e7"
        parts.append(f'<path d="M{x}.5 {TOP - 10}V{bottom}" stroke="{color}"/>')
        text(x, bottom + 18, tick, 12, more=' text-anchor="middle"')
    for group, (setup, name) in enumerate(SETUPS.items()):
        top = TOP + group * 66
        text(LEFT - 12, top + BAR + 5, name, more=' text-anchor="end"')
        for i, (when, color) in enumerate(COLORS.items()):
            value, y = correct[setup, when], top + i * (BAR + 2)
            end = LEFT + value * PIXELS_PER_QUESTION
            parts.append(
                f'<path d="M{LEFT} {y}H{end - 4}q4 0 4 4v{BAR - 8}q0 4 -4 4H{LEFT}z" fill="{color}"/>'
            )
            text(end + 8, y + 15, value, color="#191919", more=' font-weight="600"')

    summary = "; ".join(
        f"{name}: {correct[setup, 'Before']} before, {correct[setup, 'After']} after"
        for setup, name in SETUPS.items()
    )
    body = "\n".join(parts)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 620 246" width="620" height="246" role="img" font-family="system-ui, -apple-system, 'Segoe UI', sans-serif">
<title>Correct answers out of 50. {summary}.</title>
<rect width="620" height="246" fill="#ffffff"/>
{body}
</svg>
"""


def draw_saved_runs() -> str:
    return draw({(setup, when): count_correct(setup, when) for setup in SETUPS for when in RUNS})


def main() -> None:
    CHART.write_text(draw_saved_runs(), encoding="utf-8")
    print(f"Written to {CHART.relative_to(PROJECT).as_posix()}")


if __name__ == "__main__":
    main()

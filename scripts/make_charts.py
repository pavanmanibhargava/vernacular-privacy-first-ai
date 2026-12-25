"""Draw the README's charts from the saved results. No model is loaded and nothing is typed in by hand.

    results/charts/models.svg   untrained model, version 1 and version 2: 100 dev rows and 740 final test rows
    results/charts/styles.svg   version 1 and version 2 on the dev rows in four writing styles
    results/charts/final.svg    version 1 and version 2 in the three parts of the final test

All show "whole answer right": the intent, every field and no extra value are all correct.
The charts are SVG (plain text drawings), so no chart library is needed. Version 2 is always blue.
In models.svg an outlined bar is a dev score and a filled bar is a final score.

Run from the project root:
    python scripts/make_charts.py
"""

import json
from html import escape

import run_baseline as rb
from compare_versions import all_right

OUT_DIR = rb.RESULTS_DIR / "charts"
SURFACE, INK, SOFT_INK, LINE = "#ffffff", "#191919", "#666666", "#d9d9d9"
COLOURS = {"v2": "#257de0", "other": "#a3a3a3"}
LEFT, BAR, WIDTH, SCALE = 250, 20, 760, 4.4  # pixels; SCALE = pixels for 1%


def whole_right(name: str) -> int:
    """Rows of results/preds_<name>.jsonl that are completely right, out of the 100 dev rows."""
    gold = {r["id"]: r["output"] for r in rb.load_rows(rb.GOLD_PATH)}
    answers = {a["id"]: a["prediction"] for a in rb.load_rows(rb.RESULTS_DIR / f"preds_{name}.jsonl")}
    assert len(gold) == 100 and gold.keys() == answers.keys()
    return sum(all_right(gold[i], answers[i]) for i in gold)


def text(x: float, y: float, words: str, size: int = 14, colour: str = INK, more: str = "") -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{colour}" {more}>{escape(words)}</text>'


def bar(y: float, value: float, colour: str, data: str = "") -> str:
    """A bar with round corners only at its end, and its value next to it.

    data is written after the value: "dev" (outlined bar), "final", or counts such as "(38/60)".
    """
    end = round(LEFT + value * SCALE, 1)
    fill = f'fill="{colour}"'
    top, bottom = y, y + BAR
    if data.startswith("dev"):  # the outline is drawn inside the bar's area, so both kinds look equally tall
        fill, top, bottom, end = f'fill="{SURFACE}" stroke="{colour}" stroke-width="2"', y + 1, y + BAR - 1, end - 1
    shape = f"M{LEFT} {top}H{end - 4}q4 0 4 4V{bottom - 4}q0 4 -4 4H{LEFT}Z"
    return f'<path d="{shape}" {fill}/>' + text(end + 8, y + 15, f"{value:g}% {data}".strip(), more='font-weight="600"')


def chart(title: str, subtitle: str, groups: list[tuple[str, list[tuple]]], legend: bool) -> str:
    """groups: [(label, [(version, value, words after the value if any), ...]), ...]. One group stays together."""
    parts, y = [text(24, 36, title, 18, more='font-weight="600"'), text(24, 58, subtitle, 13, SOFT_INK)], 84
    if legend:
        for x, colour, name in ((24, COLOURS["other"], "Version 1"), (124, COLOURS["v2"], "Version 2")):
            parts += [f'<rect x="{x}" y="{y - 10}" width="12" height="12" rx="3" fill="{colour}"/>', text(x + 18, y, name, 13)]
        y += 24
    top = y - 6
    for label, bars in groups:
        height = len(bars) * (BAR + 2) - 2  # 2 pixels between bars of the same group
        parts.append(text(LEFT - 14, y + height / 2 + 5, label, more='text-anchor="end"'))
        for version, value, *data in bars:
            parts.append(bar(y, value, COLOURS.get(version, COLOURS["other"]), *data))
            y += BAR + 2
        y += 16
    parts.append(f'<path d="M{LEFT} {top}V{y - 10}" stroke="{LINE}"/>')
    described = "; ".join(f"{label}: " + ", ".join(" ".join([v, f"{n:g}%", *data]) for v, n, *data in bars) for label, bars in groups)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {y + 8}" width="{WIDTH}" height="{y + 8}" '
            f'role="img" font-family="system-ui, Segoe UI, Helvetica, Arial, sans-serif"><title>{escape(title)}</title>'
            f'<desc>{escape(described)}</desc><rect width="100%" height="100%" rx="8" fill="{SURFACE}"/>'
            + "".join(parts) + "</svg>\n")


def main() -> None:
    scores = json.loads((rb.RESULTS_DIR / "compare_v1_v2.json").read_text(encoding="utf-8"))
    both = {s: [(v, scores[s][v]["whole_answer"]["count"]) for v in ("v1", "v2")] for s in ("original", "a", "b", "c")}
    # The untrained answers are counted here in the same way as compare_versions.py counted v1 and v2
    dev = {"untrained": whole_right("zeroshot"), **dict(both["original"])}
    final = json.loads((rb.RESULTS_DIR / "final" / "massive.json").read_text(encoding="utf-8"))["scores"]

    def dev_and_final(v: str) -> list[tuple]:
        return [(v, dev[v], "dev"), (v, round(final[v]["whole_answer"]["rate"] * 100, 1), "final")]

    models = [("Untrained, no examples", dev_and_final("untrained")),
              ("Untrained, 3 examples", [("untrained", whole_right("3shot"), "dev only")]),
              ("Version 1", dev_and_final("v1")), ("Version 2", dev_and_final("v2"))]
    styles = [("Telugu script", both["original"]), ("English words in English letters", both["a"]),
              ("All in English letters", both["b"]), ("Common words in English", both["c"])]

    def final_part(name: str, kind: str = "") -> list[tuple]:
        """Version 1 and version 2 in one part of the final test, with the counts next to the percentage."""
        part = json.loads((rb.RESULTS_DIR / "final" / f"{name}.json").read_text(encoding="utf-8"))["scores"]
        whole = {v: part[v + kind]["whole_answer"] for v in ("v1", "v2")}
        return [(v, round(w["rate"] * 100, 1), f"({w['count']}/{w['total']})") for v, w in whole.items()]

    finals = [("MASSIVE commands", final_part("massive")), ("Friends, typed messages", final_part("typed")),
              ("Friends, voice: speech text", final_part("clips", ", speech text")),
              ("Friends, voice: true words", final_part("clips", ", true words"))]

    OUT_DIR.mkdir(exist_ok=True)
    for name, title, subtitle, groups, legend in (
            ("models", "Training about doubled the fully correct answers",
             "Whole answer right, Telugu script. Outlined: 100 dev commands. Filled: 740 final test commands",
             models, False),
            ("styles", "Version 2 also understands Telugu typed in English letters",
             "Whole answer right, dev scores: the same 100 commands in four writing styles", styles, True),
            ("final", "Final test: typing works much better than voice",
             "Whole answer right. Speech text: what the speech model heard. True words: what was really said", finals, True)):
        (OUT_DIR / f"{name}.svg").write_text(chart(title, subtitle, groups, legend), encoding="utf-8", newline="\n")
        print(name, groups)


if __name__ == "__main__":
    main()

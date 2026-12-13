#!/usr/bin/env python3
import json
from html import escape
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "charts"
WIDTH = 760
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
THEMES = {
    "light": {"surface": "#ffffff", "text": "#191919", "muted": "#666666", "grid": "#e4e4e4", "stock": "#a3a3a3", "changed": "#257de0", "failed": "#f47230"},
    "dark": {"surface": "#191919", "text": "#efefef", "muted": "#9c9c9c", "grid": "#333333", "stock": "#7d7d7d", "changed": "#338ced", "failed": "#e76624"},
}
VARIANTS = {"stock": "Stock", "orderer": "Orderer only", "endorser": "Endorser cache only", "both": "Both"}


def load(name: str) -> list[dict]:
    return [json.loads(line) for line in (HERE / name).read_text().splitlines()]


class Chart:
    def __init__(self, theme: dict[str, str], height: int, title: str, subtitle: str) -> None:
        self.theme = theme
        self.height = height
        self.title = title
        self.parts: list[str] = []
        self.text(24, 34, title, size=17, weight=600)
        self.text(24, 56, subtitle, color="muted")

    def text(self, x: float, y: float, value: str, size: int = 13, weight: int = 400, color: str = "text", anchor: str = "start") -> None:
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
            f'fill="{self.theme[color]}" text-anchor="{anchor}">{escape(value)}</text>'
        )

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str = "grid", width: float = 1) -> None:
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{self.theme[color]}" stroke-width="{width}"/>')

    def dot(self, x: float, y: float, color: str, radius: float = 6, ring: float = 2) -> None:
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{self.theme[color]}" stroke="{self.theme["surface"]}" stroke-width="{ring}"/>')

    def bar(self, x: float, y: float, width: float, height: float, color: str, rounded: bool = True) -> None:
        r = min(4, width) if rounded else 0
        self.parts.append(
            f'<path d="M{x:.1f},{y:.1f}h{width - r:.1f}q{r},0 {r},{r}v{height - 2 * r:.1f}q0,{r} {-r},{r}h{-(width - r):.1f}z" fill="{self.theme[color]}"/>'
        )

    def legend(self, x: float, y: float, entries: list[tuple[str, str]]) -> None:
        for color, label in entries:
            self.dot(x + 5, y - 4, color, radius=5, ring=0)
            self.text(x + 16, y, label, color="muted")
            x += 34 + 7 * len(label)

    def svg(self) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {self.height}" width="{WIDTH}" height="{self.height}" '
            f'role="img" font-family="{FONT}"><title>{escape(self.title)}</title>'
            f'<rect width="{WIDTH}" height="{self.height}" rx="8" fill="{self.theme["surface"]}"/>{"".join(self.parts)}</svg>\n'
        )


def paired(theme: dict[str, str]) -> Chart:
    runs = {(run["variant"], run["repeat"]): run["valid_per_second"] for run in load("results-paired.jsonl")}
    repeats = sorted({repeat for _, repeat in runs})
    chart = Chart(theme, 356, "Both changes beat stock Fabric in five of six pairs", "Valid transactions per second, heavy contention, 1,200 offered")
    chart.legend(24, 84, [("stock", "Stock"), ("changed", "Both changes")])
    left, right, low, high = 90, 660, 150, 450
    scale = lambda value: left + (value - low) / (high - low) * (right - left)
    for tick in range(low, high + 1, 50):
        chart.line(scale(tick), 102, scale(tick), 316)
        chart.text(scale(tick), 336, str(tick), size=12, color="muted", anchor="middle")
    for row, repeat in enumerate(repeats):
        y = 122 + row * 35
        stock, both = runs["stock", repeat], runs["both", repeat]
        chart.text(24, y + 4, f"Pair {repeat + 1}")
        chart.line(scale(stock), y, scale(both), y, color="stock", width=2)
        chart.dot(scale(stock), y, "stock")
        chart.dot(scale(both), y, "changed")
        chart.text(736, y + 4, f"{both / stock - 1:+.0%}", weight=600, anchor="end")
    return chart


def block_contents(theme: dict[str, str]) -> Chart:
    runs = load("results-paired.jsonl")
    chart = Chart(theme, 226, "Far fewer doomed transactions reach a block", "Full transactions that reached a block, median per 20-second run")
    chart.legend(24, 84, [("changed", "Valid"), ("failed", "Failed validation")])
    left, right, high = 130, 640, 12500
    scale = lambda value: value / high * (right - left)
    for tick in range(0, high + 1, 2500):
        chart.line(left + scale(tick), 102, left + scale(tick), 186)
        chart.text(left + scale(tick), 206, f"{tick:,}", size=12, color="muted", anchor="middle")
    for row, (variant, label) in enumerate([("stock", "Stock"), ("both", "Both changes")]):
        y = 112 + row * 40
        mine = [run for run in runs if run["variant"] == variant]
        valid = median(run["valid"] for run in mine)
        failed = median(run["ordered"] - run["valid"] for run in mine)
        chart.text(24, y + 16, label)
        chart.bar(left, y, scale(valid), 24, "changed", rounded=False)
        chart.bar(left + scale(valid) + 2, y, scale(failed), 24, "failed")
        chart.text(left + scale(valid + failed) + 12, y + 17, f"{failed:,.0f} failed", weight=600)
    return chart


def variants(theme: dict[str, str]) -> Chart:
    runs = [run for run in load("results.jsonl") if run["zipf"] == 1.0]
    chart = Chart(theme, 478, "The endorser cache does nearly all of the work", "Valid transactions per second, heavy contention. Bars are medians; dots are the three runs")
    left, right, high = 180, 670, 400
    scale = lambda value: value / high * (right - left)
    for tick in range(0, high + 1, 100):
        chart.line(left + scale(tick), 76, left + scale(tick), 438)
        chart.text(left + scale(tick), 458, str(tick), size=12, color="muted", anchor="middle")
    chart.text(736, 92, "Median", size=12, color="muted", anchor="end")
    for group, tps in enumerate([600, 1200, 2000]):
        top = 92 + group * 120
        chart.text(24, top, f"{tps:,} offered", weight=600)
        for row, (variant, label) in enumerate(VARIANTS.items()):
            y = top + 10 + row * 22
            rates = [run["valid_per_second"] for run in runs if run["tps"] == tps and run["variant"] == variant]
            chart.text(24, y + 12, label, color="muted")
            chart.bar(left, y, scale(median(rates)), 16, "stock" if variant == "stock" else "changed")
            for rate in rates:
                chart.dot(left + scale(rate), y + 8, "text", radius=3.5, ring=1.5)
            chart.text(736, y + 13, f"{median(rates):.0f}", weight=600, anchor="end")
    return chart


def attacks(theme: dict[str, str]) -> Chart:
    chart = Chart(theme, 306, "Attacks no longer lock honest clients out", "Share of honest transactions on the 100 attacked accounts that committed, four runs each")
    left, right = 250, 670
    scale = lambda share: share * (right - left)
    for tick in range(0, 101, 25):
        chart.line(left + scale(tick / 100), 76, left + scale(tick / 100), 266)
        chart.text(left + scale(tick / 100), 286, f"{tick}%", size=12, color="muted", anchor="middle")
    groups = [("results-fake.jsonl", "Fake transactions"), ("results-hold.jsonl", "Requests never submitted")]
    rows = [("stock", "Stock", "stock"), ("both-before-hardening", "Both changes, first version", "failed"), ("both", "Both changes, now", "changed")]
    for group, (name, label) in enumerate(groups):
        top = 92 + group * 98
        chart.text(24, top, label, weight=600)
        for row, (variant, variant_label, color) in enumerate(rows):
            y = top + 10 + row * 22
            mine = [run for run in load(name) if run["variant"] == variant]
            share = sum(run["targeted_valid"] for run in mine) / sum(run["targeted_submitted"] for run in mine)
            chart.text(24, y + 12, variant_label, color="muted")
            chart.bar(left, y, scale(share), 16, color)
            chart.text(736, y + 13, f"{share:.0%}", weight=600, anchor="end")
    return chart


def main() -> None:
    OUTPUT.mkdir(exist_ok=True)
    for draw in (paired, block_contents, variants, attacks):
        for mode, theme in THEMES.items():
            (OUTPUT / f"{draw.__name__.replace('_', '-')}-{mode}.svg").write_text(draw(theme).svg())


if __name__ == "__main__":
    main()

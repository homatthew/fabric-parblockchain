#!/usr/bin/env python3
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("results.jsonl")
cells = defaultdict(list)
for line in path.read_text().splitlines():
    cell = json.loads(line)
    cells[cell["zipf"], cell["tps"], cell["variant"]].append(cell)

print("| Zipf | Offered TPS | Variant | Valid TPS, median (range) | Valid share of full transactions | Valid share of submitted |")
print("|---|---|---|---|---|---|")
for (zipf, tps, variant), runs in cells.items():
    rates = [run["valid_per_second"] for run in runs]
    in_block = median(run["valid_share_of_block"] for run in runs)
    submitted = median(run["valid"] / run["submitted"] for run in runs)
    print(f"| {zipf} | {tps} | {variant} | {median(rates):.0f} ({min(rates)}–{max(rates)}) | {in_block:.0%} | {submitted:.0%} |")

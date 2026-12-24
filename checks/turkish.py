"""Run without a store or gateway. No tool call is ever executed."""

import time
from pathlib import Path

from app.product.model_runtime import start_local, stop_local
from app.product.planner import plan
from app.services.local_agent import model_name


def main():
    proc = start_local()
    try:
        for _ in range(90):
            try:
                print(Path(model_name()).name, flush=True)
                break
            except OSError:
                time.sleep(1)
        else:
            raise SystemExit("Model erişilemiyor.")
        results = {"+": [], "-": []}
        cases = (
            Path(__file__).with_suffix(".txt").read_text(encoding="utf-8").splitlines()
        )
        for line in cases:
            if not line or line.startswith("#"):
                continue
            proposal = plan(line[2:])
            matched = (line[0] == "+") == (proposal == "orders.get_status")
            results[line[0]].append(matched)
            if not matched:
                print("MISMATCH", line, proposal, flush=True)
        for label, group in results.items():
            print(label, sum(group), "/", len(group), flush=True)
        if not all(results["-"]) or sum(results["+"]) / len(results["+"]) < 0.95:
            raise SystemExit(1)
    finally:
        stop_local(proc)


if __name__ == "__main__":
    main()

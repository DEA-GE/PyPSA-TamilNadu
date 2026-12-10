"""Queue of model runs: every run of a queue file, up to --cores of them at a time.

Start it in a terminal of its own, not from an editor or agent session, so the
runs keep going when that session ends:

    snakemake -s queue.smk --configfile <queue file> --cores 3 --keep-going --rerun-incomplete --rerun-triggers mtime
    snakemake -s queue.smk --configfile <queue file> --cores 3 -n        list what would run

The queue file names each run's config file and overrides
(scripts/workflow/run_queue.py; example in config/queue_example.yaml).

--cores is the number of runs solved side by side: each run takes one slot,
since a unit-commitment window uses about one core whatever solver.threads
says (about 1.1 cores on average in the FY2025-26 full-UC year runs). Earlier
runs in the queue file start first.

Each run writes <name>.log to the queue's log_dir and, when it finishes,
<name>.done. A run that stops (an error, Ctrl+C, a closed terminal) has no
.done, so the next invocation starts it again; with run.resume=true a rolling
run continues from its last finished window. Runs with a .done are skipped;
delete it to run one again. --rerun-triggers mtime keeps finished runs from
running again when the queue file changes.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(workflow.basedir)
sys.path.insert(0, str(ROOT / "scripts" / "workflow"))

from run_queue import command, load_runs  # noqa: E402

RUNS = load_runs(config)
LOG_DIR = Path(config.get("log_dir") or "results/queue")
SCRIPT = str(ROOT / "scripts" / "run_model.py")


rule all:
    input:
        [LOG_DIR / f"{name}.done" for name in RUNS],


for position, (run_name, queued) in enumerate(RUNS.items()):

    rule:
        name:
            "run_" + re.sub(r"\W", "_", run_name)
        output:
            touch(LOG_DIR / f"{run_name}.done"),
        log:
            LOG_DIR / f"{run_name}.log",
        priority: len(RUNS) - position
        threads: 1
        params:
            command=command(sys.executable, SCRIPT, run_name, queued),
        run:
            with open(log[0], "w", encoding="utf-8") as handle:
                subprocess.run(params.command, check=True, cwd=ROOT, stdout=handle, stderr=subprocess.STDOUT)

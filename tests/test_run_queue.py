import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "workflow"))

from run_queue import QueueError, command, load_runs  # noqa: E402


def test_runs_take_common_settings_then_their_own_and_extend_in_order():
    queue = {
        "common": {"config": "config/runs/a.yaml", "set": ["run.mode=rolling"]},
        "runs": {
            "plain": None,
            "capped": {"extends": "floor", "set": ["outages.output_cap=[A]"]},
            "floor": {"set": "outages.energy_floor=[A]"},
            "other": {"config": "config/runs/b.yaml"},
        },
    }
    runs = load_runs(queue)
    assert list(runs) == ["plain", "capped", "floor", "other"]
    assert runs["plain"] == {"config": "config/runs/a.yaml", "set": ["run.mode=rolling"]}
    assert runs["capped"]["set"] == ["run.mode=rolling", "outages.energy_floor=[A]", "outages.output_cap=[A]"]
    assert runs["other"]["config"] == "config/runs/b.yaml"
    assert command("python", "run_model.py", "capped", runs["capped"]) == [
        "python", "run_model.py", "config/runs/a.yaml",
        "--set", "run.mode=rolling", "--set", "outages.energy_floor=[A]", "--set", "outages.output_cap=[A]",
        "--set", "run.name=capped",
    ]


@pytest.mark.parametrize(
    "queue, message",
    [
        ({}, "no runs"),
        ({"runs": {"a": {}}}, "no config file"),
        ({"common": {"config": "c.yaml"}, "runs": {"a": {"extends": "b"}}}, "not in the queue"),
        ({"common": {"config": "c.yaml"}, "runs": {"a": {"extends": "b"}, "b": {"extends": "a"}}}, "loop"),
        ({"common": {"config": "c.yaml"}, "runs": {"a": {"sets": []}}}, "unknown keys"),
        ({"common": {"config": "c.yaml"}, "runs": {"a": {"set": ["no_equals"]}}}, "section.key=value"),
    ],
)
def test_invalid_queues_are_rejected(queue, message):
    with pytest.raises(QueueError, match=message):
        load_runs(queue)


def test_example_queue_loads():
    queue = yaml.safe_load((ROOT / "config" / "queue_example.yaml").read_text(encoding="utf-8"))
    runs = load_runs(queue)
    assert runs["queue_example_floor"]["set"][:2] == runs["queue_example_plain"]["set"]

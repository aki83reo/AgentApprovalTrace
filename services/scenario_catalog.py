import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "scenarios" / "catalog.json"
FILE_NAME = re.compile(r"^[a-z0-9._-]+\.html$")
SCENARIO_ID = re.compile(r"^[a-z0-9-]+$")


def load_catalog() -> dict:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    seen = set()
    for scenario in catalog["scenarios"]:
        scenario_id = scenario["scenario_id"]
        filename = scenario["file"]
        if SCENARIO_ID.fullmatch(scenario_id) is None or FILE_NAME.fullmatch(filename) is None:
            raise ValueError(f"Invalid scenario entry: {scenario_id}")
        if scenario_id in seen:
            raise ValueError(f"Duplicate scenario id: {scenario_id}")
        seen.add(scenario_id)
    return catalog


def scenario_map() -> dict:
    return {scenario["scenario_id"]: scenario for scenario in load_catalog()["scenarios"]}

from pathlib import Path

from services.scenario_catalog import ROOT, scenario_map

POLICIES_DIR = ROOT / "policies"


def policy_paths() -> dict:
    return {
        scenario_id: POLICIES_DIR / scenario["file"]
        for scenario_id, scenario in scenario_map().items()
    }


def read_policy(policy_type: str) -> tuple[str, str]:
    path = policy_paths().get(policy_type)
    if path is None:
        raise ValueError(f"Unknown policy type: {policy_type}")
    path = path.resolve()
    root = POLICIES_DIR.resolve()
    if path.parent != root or not path.is_file():
        raise ValueError(f"Unknown policy type: {policy_type}")
    return path.name, path.read_text(encoding="utf-8")

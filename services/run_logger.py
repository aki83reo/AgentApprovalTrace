import json
import os
import re
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import fcntl

RUNS_DIR = Path(__file__).resolve().parent.parent / "runs"
RUN_ID_PATTERN = re.compile(
    r"^RUN-[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def new_run_id() -> str:
    return f"RUN-{uuid.uuid4()}"


def run_path(run_id: str) -> Path:
    if RUN_ID_PATTERN.fullmatch(run_id) is None:
        raise ValueError(f"Invalid run ID: {run_id}")
    path = (RUNS_DIR / f"{run_id}.json").resolve()
    if path.parent != RUNS_DIR.resolve():
        raise ValueError(f"Invalid run ID: {run_id}")
    return path


def save_run(record: dict) -> str:
    write_run(record)
    return f"runs/{record['run_id']}.json"


def list_runs() -> list:
    if not RUNS_DIR.is_dir():
        return []
    found = []
    for path in RUNS_DIR.glob("RUN-*.json"):
        run_id = path.name.removesuffix(".json")
        if RUN_ID_PATTERN.fullmatch(run_id) is None or path.resolve().parent != RUNS_DIR.resolve():
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        approval = record.get("approval") if isinstance(record.get("approval"), dict) else {}
        found.append(
            {
                "run_id": run_id,
                "policy_type": record.get("policy_type", ""),
                "scenario_id": record.get("scenario_id", ""),
                "scenario_name": record.get("scenario_name", ""),
                "status": record.get("status", ""),
                "approval_status": approval.get("approval_status", ""),
                "has_outbox": isinstance(record.get("outbox"), dict),
                "modified": path.stat().st_mtime,
            }
        )
    found.sort(key=lambda item: item["modified"], reverse=True)
    for item in found:
        item.pop("modified", None)
    return found


def load_run(run_id: str) -> dict:
    path = run_path(run_id)
    if not path.is_file():
        raise FileNotFoundError(f"Unknown run ID: {run_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def write_run(record: dict) -> None:
    path = run_path(record["run_id"])
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=RUNS_DIR, prefix=f".{record['run_id']}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


@contextmanager
def locked_run(run_id: str):
    # One lock per run so approve and reject cannot both pass the PENDING check.
    run_path(run_id)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    lock_path = RUNS_DIR / f"{run_id}.lock"
    with lock_path.open("a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

import json

from services.run_logger import RUN_ID_PATTERN, RUNS_DIR


def list_simulated_emails() -> list:
    if not RUNS_DIR.is_dir():
        return []
    emails = []
    for path in sorted(RUNS_DIR.glob("RUN-*.json")):
        run_id = path.name.removesuffix(".json")
        if RUN_ID_PATTERN.fullmatch(run_id) is None:
            continue
        resolved = path.resolve()
        if resolved.parent != RUNS_DIR.resolve():
            continue
        try:
            record = json.loads(resolved.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        outbox = record.get("outbox")
        if isinstance(outbox, dict) and outbox.get("status") == "SIMULATED_SENT":
            emails.append(outbox)
    return emails

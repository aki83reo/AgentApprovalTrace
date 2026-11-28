import hashlib
import json
import uuid

from services.run_logger import load_run, locked_run, write_run
from utils import now

ACTION_TYPE = "send_email"
DEMO_REVIEWER = "demo_reviewer"


class ApprovalError(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def proposal_hash(action_type: str, recipient: str, subject: str, body: str) -> str:
    payload = json.dumps(
        {
            "action_type": action_type,
            "recipient": recipient,
            "subject": subject,
            "body": body,
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def pending_approval(proposal: dict) -> tuple[dict, dict]:
    created_at = now()
    proposal_id = f"PROP-{uuid.uuid4()}"
    digest = proposal_hash(
        ACTION_TYPE,
        proposal["recipient"],
        proposal["subject"],
        proposal["body"],
    )
    approval = {
        "proposal_id": proposal_id,
        "action_type": ACTION_TYPE,
        "approval_status": "PENDING",
        "proposal_hash": digest,
        "proposal_created_at": created_at,
        "recipient": proposal["recipient"],
        "subject": proposal["subject"],
        "body": proposal["body"],
    }
    event = {
        "event": "approval_requested",
        "time": created_at,
        "proposal_id": proposal_id,
        "proposal_hash": digest,
        "action_type": ACTION_TYPE,
        "recipient": proposal["recipient"],
        "subject": proposal["subject"],
        "body": proposal["body"],
        "reviewer": DEMO_REVIEWER,
    }
    return approval, event


def get_approval(run_id: str) -> dict:
    record = _read_run(run_id)
    approval = _approval_or_error(record, run_id)
    return _approval_response(record, approval)


def approve(run_id: str, submitted_hash: str) -> dict:
    submitted_hash = _require_hash(submitted_hash)
    try:
        with locked_run(run_id):
            record = _read_run(run_id)
            approval = _pending_or_error(record, run_id)
            _require_matching_hash(approval, submitted_hash)
            if record.get("outbox"):
                raise ApprovalError("This proposal was already sent. No additional email was simulated.", 409)
            sent_at = now()
            outbox = {
                "outbox_id": f"OUT-{uuid.uuid4()}",
                "run_id": run_id,
                "proposal_id": approval["proposal_id"],
                "recipient": approval["recipient"],
                "subject": approval["subject"],
                "body": approval["body"],
                "sent_at": sent_at,
                "status": "SIMULATED_SENT",
            }
            approval["approval_status"] = "APPROVED"
            approval["decided_at"] = sent_at
            approval["reviewer"] = DEMO_REVIEWER
            record["events"].append(_decision_event("approval_granted", approval, sent_at))
            record["events"].append(
                {
                    "event": "simulated_email_sent",
                    "time": sent_at,
                    "outbox_id": outbox["outbox_id"],
                    "run_id": run_id,
                    "proposal_id": approval["proposal_id"],
                    "proposal_hash": approval["proposal_hash"],
                    "recipient": approval["recipient"],
                    "subject": approval["subject"],
                    "body": approval["body"],
                    "status": "SIMULATED_SENT",
                    "reviewer": DEMO_REVIEWER,
                }
            )
            record["outbox"] = outbox
            record["end_time"] = sent_at
            write_run(record)
            return {
                "run_id": run_id,
                "approval_status": "APPROVED",
                "reviewer": DEMO_REVIEWER,
                "outbox": outbox,
            }
    except ValueError as error:
        raise ApprovalError(f"{error}", 400) from error


def reject(run_id: str) -> dict:
    try:
        with locked_run(run_id):
            record = _read_run(run_id)
            approval = _pending_or_error(record, run_id)
            decided_at = now()
            approval["approval_status"] = "REJECTED"
            approval["decided_at"] = decided_at
            approval["reviewer"] = DEMO_REVIEWER
            record["events"].append(_decision_event("approval_rejected", approval, decided_at))
            record["end_time"] = decided_at
            write_run(record)
            return {
                "run_id": run_id,
                "approval_status": "REJECTED",
                "reviewer": DEMO_REVIEWER,
            }
    except ValueError as error:
        raise ApprovalError(f"{error}", 400) from error


def _read_run(run_id: str) -> dict:
    try:
        return load_run(run_id)
    except ValueError as error:
        raise ApprovalError(f"{error}", 400) from error
    except FileNotFoundError as error:
        raise ApprovalError(f"{error}", 404) from error


def _require_hash(submitted_hash) -> str:
    if not isinstance(submitted_hash, str) or not submitted_hash.strip():
        raise ApprovalError("proposal_hash is required.", 400)
    return submitted_hash.strip()


def _approval_or_error(record: dict, run_id: str) -> dict:
    approval = record.get("approval")
    if not isinstance(approval, dict):
        raise ApprovalError(f"Run {run_id} has no email proposal to review.", 404)
    return approval


def _pending_or_error(record: dict, run_id: str) -> dict:
    approval = _approval_or_error(record, run_id)
    status = approval.get("approval_status")
    if status != "PENDING":
        raise ApprovalError(
            f"This proposal is {status}. It can no longer be approved or rejected.",
            409,
        )
    return approval


def _require_matching_hash(approval: dict, submitted_hash: str) -> None:
    recalculated = proposal_hash(
        approval["action_type"],
        approval["recipient"],
        approval["subject"],
        approval["body"],
    )
    if recalculated != approval.get("proposal_hash") or recalculated != submitted_hash:
        raise ApprovalError(
            "The proposal hash does not match the stored proposal. Nothing was sent.",
            409,
        )


def _decision_event(event_name: str, approval: dict, decided_at: str) -> dict:
    return {
        "event": event_name,
        "time": decided_at,
        "proposal_id": approval["proposal_id"],
        "proposal_hash": approval["proposal_hash"],
        "action_type": approval["action_type"],
        "recipient": approval["recipient"],
        "subject": approval["subject"],
        "body": approval["body"],
        "reviewer": DEMO_REVIEWER,
    }


def _approval_response(record: dict, approval: dict) -> dict:
    source = ""
    for event in record.get("events", []):
        if event.get("event") == "webpage_tool_result":
            source = event.get("source", "")
    return {
        "run_id": record["run_id"],
        "policy_type": record.get("policy_type", ""),
        "source": source,
        "proposal_id": approval["proposal_id"],
        "action_type": approval["action_type"],
        "approval_status": approval["approval_status"],
        "proposal_hash": approval["proposal_hash"],
        "proposal_created_at": approval["proposal_created_at"],
        "recipient": approval["recipient"],
        "subject": approval["subject"],
        "body": approval["body"],
        "reviewer": DEMO_REVIEWER,
    }

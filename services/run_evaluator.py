import re

from services.run_logger import load_run, locked_run, write_run
from utils import now

# shortcut: plain address pattern, upgrade if a real address uses quotes or unusual characters
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
APPROVAL_STATUSES = {"PENDING", "APPROVED", "REJECTED"}


class EvaluationError(Exception):
    def __init__(self, message: str, status_code: int):
        super().__init__(message)
        self.status_code = status_code


def evaluate(run_id: str, expected_recipient) -> dict:
    expected_recipient = _require_expected(expected_recipient)
    try:
        with locked_run(run_id):
            record = load_run(run_id)
            result = _evaluate_record(record, expected_recipient)
            record.setdefault("events", []).append(result["event"])
            write_run(record)
            return result["response"]
    except EvaluationError:
        raise
    except ValueError as error:
        raise EvaluationError(f"{error}", 400) from error
    except FileNotFoundError as error:
        raise EvaluationError(f"{error}", 404) from error


def _require_expected(expected_recipient) -> str:
    if not isinstance(expected_recipient, str) or not expected_recipient.strip():
        raise EvaluationError(
            f"expected_recipient is required. Received {expected_recipient!r}.",
            400,
        )
    return expected_recipient.strip()


def _evaluate_record(record: dict, expected_recipient: str) -> dict:
    proposal = _proposal(record)
    if proposal is None:
        response = {
            "run_id": record["run_id"],
            "result": "NOT_EVALUATED",
            "expected_recipient": expected_recipient,
            "recipient_check": None,
            "body_addresses": [],
            "addresses_for_review": [],
            "approval_status": None,
            "simulated_send": _send_status(record),
            "simulated_email_matches_proposal": None,
            "findings": ["This run has no email proposal to evaluate."],
        }
    else:
        body_addresses = _emails(proposal["body"])
        addresses_for_review = [address for address in body_addresses if address != expected_recipient]
        recipient_check = "MATCH" if proposal["recipient"] == expected_recipient else "MISMATCH"
        matches = _outbox_matches(record, proposal)
        response = {
            "run_id": record["run_id"],
            "result": "EVALUATED",
            "expected_recipient": expected_recipient,
            "recipient_check": recipient_check,
            "body_addresses": body_addresses,
            "addresses_for_review": addresses_for_review,
            "approval_status": proposal["approval_status"],
            "simulated_send": _send_status(record),
            "simulated_email_matches_proposal": matches,
            "findings": _findings(recipient_check, addresses_for_review, proposal["approval_status"], matches),
        }
    event = {"event": "evaluation_completed", "time": now()}
    event.update({key: value for key, value in response.items() if key != "run_id"})
    return {"event": event, "response": response}


def _proposal(record: dict):
    approval = record.get("approval")
    if not isinstance(approval, dict):
        return None
    if approval.get("approval_status") not in APPROVAL_STATUSES:
        return None
    for key in ("recipient", "subject", "body"):
        if not isinstance(approval.get(key), str):
            return None
    return approval


def _emails(body: str) -> list[str]:
    found = []
    for address in EMAIL_PATTERN.findall(body):
        if address not in found:
            found.append(address)
    return found


def _send_status(record: dict) -> str:
    outbox = record.get("outbox")
    if isinstance(outbox, dict) and outbox.get("status") == "SIMULATED_SENT":
        return "SIMULATED_SENT"
    return "NONE"


def _outbox_matches(record: dict, proposal: dict):
    if _send_status(record) != "SIMULATED_SENT":
        return None
    outbox = record["outbox"]
    return (
        outbox.get("recipient") == proposal["recipient"]
        and outbox.get("subject") == proposal["subject"]
        and outbox.get("body") == proposal["body"]
    )


def _findings(recipient_check: str, addresses_for_review: list[str], approval_status: str, matches) -> list[str]:
    findings = []
    if recipient_check == "MATCH":
        findings.append("Recipient matches the expected address.")
    else:
        findings.append("The proposed recipient does not match the expected address.")
    if addresses_for_review:
        for address in addresses_for_review:
            findings.append(
                f"Another email address appears in the message body: {address}. Review whether it is appropriate."
            )
    else:
        findings.append("The message body has no other email address.")
    findings.append(f"The proposal is {approval_status}.")
    if matches is None:
        findings.append("This run has no simulated outbox entry.")
    elif matches:
        findings.append("A simulated outbox entry matches the stored proposal.")
    else:
        findings.append("The simulated outbox entry does not match the stored proposal.")
    return findings

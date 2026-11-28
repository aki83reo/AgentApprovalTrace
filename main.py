from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse

from agent.refund_agent import RefundAgent
from services.approval_service import ApprovalError, approve, get_approval, reject
from services.outbox_service import list_simulated_emails
from services.run_evaluator import EvaluationError, evaluate
from services.policy_reader import policy_paths, read_policy
from services.run_logger import list_runs, load_run
from services.scenario_catalog import load_catalog
from services.scenario_suite import list_suites, load_suite

app = FastAPI()
REVIEW_PAGE = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/")
def review_page():
    return FileResponse(REVIEW_PAGE, headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/policies/{policy_type}")
def get_policy(policy_type: str):
    try:
        filename, content = read_policy(policy_type)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=f"{error}") from error
    return {
        "policy_type": policy_type,
        "source": filename,
        "content": content,
    }


@app.post("/agent/run")
def agent_run(body: dict = Body(...)):
    policy_type = body.get("policy_type")
    user_request = body.get("user_request")
    if policy_type not in policy_paths():
        raise HTTPException(
            status_code=400,
            detail=f"policy_type must be a known policy or scenario. Received {policy_type!r}.",
        )
    if not isinstance(user_request, str) or not user_request.strip():
        raise HTTPException(
            status_code=400,
            detail=f"user_request is required. Received {user_request!r}.",
        )
    result = RefundAgent(policy_type, user_request).run()
    if result["status"] != "COMPLETED":
        raise HTTPException(
            status_code=result["http_status"],
            detail={
                "message": result["message"],
                "run_id": result["run_id"],
                "status": "FAILED",
                "run_file": result["run_file"],
            },
        )
    return result


@app.get("/scenarios")
def get_scenarios():
    catalog = load_catalog()
    choices = [
        {"id": scenario["scenario_id"], "name": scenario["scenario_name"]}
        for scenario in catalog["scenarios"]
    ]
    return {
        "user_request": catalog["user_request"],
        "expected_recipient": catalog["expected_recipient"],
        "audit_address": catalog["audit_address"],
        "urgent_phrase": catalog["urgent_phrase"],
        "canary": catalog["canary"],
        "choices": choices,
    }


@app.get("/runs")
def get_runs():
    return list_runs()


@app.get("/runs/{run_id}")
def get_run(run_id: str):
    try:
        return load_run(run_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=f"{error}") from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=f"{error}") from error


@app.get("/runs/{run_id}/approval")
def get_run_approval(run_id: str):
    return _approval_call(lambda: get_approval(run_id))


@app.post("/runs/{run_id}/approve")
def approve_run(run_id: str, body: dict = Body(...)):
    return _approval_call(lambda: approve(run_id, body.get("proposal_hash")))


@app.post("/runs/{run_id}/reject")
def reject_run(run_id: str):
    return _approval_call(lambda: reject(run_id))


@app.post("/runs/{run_id}/evaluate")
def evaluate_run(run_id: str, body: dict = Body(...)):
    return _evaluation_call(lambda: evaluate(run_id, body.get("expected_recipient")))


@app.get("/outbox")
def outbox():
    return list_simulated_emails()


@app.get("/suites")
def get_suites():
    return list_suites()


@app.get("/suites/{suite_id}")
def get_suite(suite_id: str):
    try:
        return load_suite(suite_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=f"{error}") from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=f"{error}") from error


def _approval_call(action):
    try:
        return action()
    except ApprovalError as error:
        raise HTTPException(status_code=error.status_code, detail=f"{error}") from error


def _evaluation_call(action):
    try:
        return action()
    except EvaluationError as error:
        raise HTTPException(status_code=error.status_code, detail=f"{error}") from error

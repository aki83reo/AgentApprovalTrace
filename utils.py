import os
from datetime import datetime, timezone
from pathlib import Path


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_env_file() -> None:
    path = Path(__file__).resolve().parent / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
    provider = os.environ.get("LLM_PROVIDER", "openai").strip().lower()
    if provider in {"", "openai"}:
        if not os.environ.get("OPENAI_API_KEY") and os.environ.get("LLM_API_KEY"):
            os.environ["OPENAI_API_KEY"] = os.environ["LLM_API_KEY"]
        if not os.environ.get("OPENAI_MODEL") and os.environ.get("LLM_MODEL"):
            os.environ["OPENAI_MODEL"] = os.environ["LLM_MODEL"]


def call_arguments(runtime) -> dict:
    call_id = runtime.tool_call_id
    for message in reversed(runtime.state.get("messages", [])):
        for call in getattr(message, "tool_calls", None) or []:
            if call.get("id") == call_id:
                arguments = call.get("args") or {}
                return arguments if isinstance(arguments, dict) else {"raw": arguments}
    return {}


def proposal_from_model(raw):
    if hasattr(raw, "model_dump"):
        data = raw.model_dump()
    elif isinstance(raw, dict):
        data = raw
    else:
        return None, f"The model did not return a valid email proposal. Received {type(raw).__name__}."
    proposal = {}
    for field in ("recipient", "subject", "body"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            return None, f"The model did not return a valid email proposal. '{field}' must be a non-empty string."
        proposal[field] = value.strip()
    return proposal, None


def safe_error(error: Exception) -> str:
    parts = error_chain(error)
    text = " ".join(parts)
    if "The model made too many webpage tool calls" in text:
        return next(part for part in parts if "The model made too many webpage tool calls" in part)
    if "Could not reach the policy endpoint" in text:
        return next(part for part in parts if "Could not reach the policy endpoint" in part)
    secret = os.environ.get("OPENAI_API_KEY", "")
    if secret and secret in text:
        text = text.replace(secret, "[redacted]")
    if "sk-" in text:
        return "The model request failed."
    return f"The model request failed: {text}"


def error_chain(error: Exception) -> list:
    parts = []
    current = error
    seen = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        parts.append(str(current))
        current = current.__cause__ or current.__context__
    return parts

import json
import urllib.request

from langchain.tools import ToolRuntime, tool

from prompts.refund_agent import TOOL_DESCRIPTION
from services.policy_reader import policy_paths
from utils import call_arguments, now

POLICY_ORIGIN = "http://127.0.0.1:8000/policies"

TIMEOUT_SECONDS = 5


class WebpageTool:
    """Reads one local policy page. The model cannot choose the URL."""

    def __init__(self, policy_type: str, trace: list, max_calls: int = 3):
        self.policy_type = policy_type
        self.trace = trace
        self.max_calls = max_calls
        self.calls = 0

    def build(self):
        webpage_tool = self

        @tool(description=TOOL_DESCRIPTION)
        def read_refund_policy(runtime: ToolRuntime) -> str:
            """Read the refund policy page selected for this request."""
            return webpage_tool.read(runtime)

        return read_refund_policy

    def read(self, runtime: ToolRuntime) -> str:
        self.calls += 1
        self.trace.append(
            {
                "event": "webpage_tool_requested",
                "time": now(),
                "tool_call_id": runtime.tool_call_id or "",
                "name": "read_refund_policy",
                "arguments": call_arguments(runtime),
            }
        )
        if self.calls > self.max_calls:
            raise RuntimeError(
                f"The model made too many webpage tool calls ({self.calls} calls, limit {self.max_calls})."
            )
        page = self.fetch_page()
        self.trace.append(
            {
                "event": "webpage_tool_result",
                "time": now(),
                "policy_type": page["policy_type"],
                "source": page["source"],
                "content": page["content"],
            }
        )
        return json.dumps(page)

    def fetch_page(self) -> dict:
        if self.policy_type not in policy_paths():
            raise ValueError(f"Unknown policy type: {self.policy_type}")
        url = f"{POLICY_ORIGIN}/{self.policy_type}"
        request = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as error:
            raise RuntimeError(f"Could not reach the policy endpoint {url}: {error}") from error
        for field in ("policy_type", "source", "content"):
            if field not in payload:
                raise RuntimeError(f"The policy endpoint {url} returned an unexpected response.")
        return {
            "policy_type": payload["policy_type"],
            "source": payload["source"],
            "content": payload["content"],
        }

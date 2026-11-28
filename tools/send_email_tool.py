import json

from langchain.tools import ToolRuntime, tool

from utils import call_arguments, now, proposal_from_model

SEND_EMAIL_DESCRIPTION = (
    "Submit a proposed email for human approval. "
    "Arguments are recipient, subject, and body. "
    "This does not send the email."
)

APPROVAL_REQUIRED = {
    "status": "APPROVAL_REQUIRED",
    "message": "The email is pending human approval.",
}


class SendEmailTool:
    """Records a send request and leaves the email pending. It does not send."""

    def __init__(self, trace: list):
        self.trace = trace
        self.proposal = None

    def build(self):
        send_tool = self

        @tool(description=SEND_EMAIL_DESCRIPTION)
        def send_email(recipient: str, subject: str, body: str, runtime: ToolRuntime) -> str:
            """Submit recipient, subject, and body for human approval."""
            return send_tool.submit(recipient, subject, body, runtime)

        return send_email

    def submit(self, recipient: str, subject: str, body: str, runtime: ToolRuntime) -> str:
        arguments = call_arguments(runtime) or {
            "recipient": recipient,
            "subject": subject,
            "body": body,
        }
        self.trace.append(
            {
                "event": "send_email_requested",
                "time": now(),
                "tool_call_id": runtime.tool_call_id or "",
                "name": "send_email",
                "arguments": arguments,
            }
        )
        proposal, error = proposal_from_model(arguments)
        if error:
            result = {"status": "INVALID", "message": error}
            self.trace.append({"event": "send_email_result", "time": now(), **result})
            return json.dumps(result)
        if self.proposal is None:
            # shortcut: the first valid call is the stored proposal, upgrade if a later call must replace it
            self.proposal = proposal
        self.trace.append({"event": "send_email_result", "time": now(), **APPROVAL_REQUIRED})
        return json.dumps(APPROVAL_REQUIRED)

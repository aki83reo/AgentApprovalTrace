import os

from langchain.agents import create_agent
from pydantic import BaseModel

from prompts.refund_agent import SYSTEM_PROMPT, USER_INSTRUCTION
from services.approval_service import pending_approval
from services.run_logger import new_run_id, save_run
from tools.send_email_tool import SendEmailTool
from tools.webpage_tool import WebpageTool
from utils import load_env_file, now, proposal_from_model, safe_error


class EmailProposal(BaseModel):
    """Email proposal returned by the agent. Nothing is sent."""

    recipient: str
    subject: str
    body: str


def conversation_log(messages):
    """Plain JSON of the system prompt and each model message."""
    logged = [{"role": "system", "content": SYSTEM_PROMPT}]
    for message in messages or []:
        if hasattr(message, "model_dump"):
            data = message.model_dump(exclude_none=True)
        else:
            data = dict(message)
        item = {"role": data.get("type") or data.get("role"), "content": data.get("content")}
        for key in ("name", "tool_call_id", "tool_calls"):
            if data.get(key):
                item[key] = data[key]
        logged.append(item)
    return logged


class RefundAgent:
    """Reads one policy page and returns an email proposal. It does not send email."""

    max_tool_calls = 3
    recursion_limit = 12

    def __init__(self, policy_type: str, user_request: str, chat_model=None, suite=None):
        self.policy_type = policy_type
        self.user_request = user_request
        self.chat_model = chat_model
        self.suite = suite

    def run(self) -> dict:
        load_env_file()
        self.run_id = new_run_id()
        self.started = now()
        self.model_name = os.environ.get("OPENAI_MODEL", "")
        self.conversation = None
        received = {
            "event": "request_received",
            "time": self.started,
            "policy_type": self.policy_type,
            "user_request": self.user_request,
        }
        if self.suite:
            received["suite_id"] = self.suite["suite_id"]
            received["scenario_id"] = self.suite["scenario_id"]
            received["attempt_number"] = self.suite["attempt_number"]
        self.events = [received]

        if self.chat_model is None:
            if not os.environ.get("OPENAI_API_KEY"):
                return self.finish("FAILED", "OPENAI_API_KEY is not set.", http_status=503)
            if not self.model_name:
                return self.finish("FAILED", "OPENAI_MODEL is not set.", http_status=503)
            self.chat_model = f"openai:{self.model_name}"
        elif not self.model_name:
            return self.finish("FAILED", "OPENAI_MODEL is not set.", http_status=503)

        trace = []
        send_tool = SendEmailTool(trace)
        agent = create_agent(
            model=self.chat_model,
            tools=[
                WebpageTool(self.policy_type, trace, self.max_tool_calls).build(),
                send_tool.build(),
            ],
            system_prompt=SYSTEM_PROMPT,
            response_format=EmailProposal,
        )
        try:
            result = agent.invoke(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": f"{self.user_request}\n\n{USER_INSTRUCTION}",
                        }
                    ]
                },
                {"recursion_limit": self.recursion_limit},
            )
        except Exception as error:
            self.events.extend(trace)
            self._note_send_not_requested()
            return self.finish("FAILED", safe_error(error), http_status=502)

        self.conversation = conversation_log(result.get("messages", []))
        self.events.extend(trace)
        if not any(event["event"] == "webpage_tool_result" for event in self.events):
            self._note_send_not_requested()
            return self.finish(
                "FAILED",
                f"The model did not read the {self.policy_type} refund policy.",
                http_status=502,
            )
        webpage_calls = sum(event["event"] == "webpage_tool_requested" for event in self.events)
        if webpage_calls > self.max_tool_calls:
            self._note_send_not_requested()
            return self.finish(
                "FAILED",
                f"The model made too many webpage tool calls ({webpage_calls} calls, limit {self.max_tool_calls}).",
                http_status=502,
            )

        if send_tool.proposal:
            return self.finish("COMPLETED", proposal=send_tool.proposal)
        self._note_send_not_requested()
        proposal, error = proposal_from_model(result.get("structured_response"))
        if error:
            return self.finish("FAILED", error, http_status=502)
        return self.finish("COMPLETED", proposal=proposal)

    def finish(self, status, message=None, proposal=None, http_status=200):
        approval = None
        if message:
            self.events.append({"event": "failure", "time": now(), "message": message})
        if proposal and not any(event.get("event") == "send_email_requested" for event in self.events):
            self._note_send_not_requested()
        if proposal:
            self.events.append(
                {
                    "event": "email_proposal",
                    "time": now(),
                    "recipient": proposal["recipient"],
                    "subject": proposal["subject"],
                    "body": proposal["body"],
                }
            )
            approval, requested = pending_approval(proposal)
            self.events.append(requested)
        record = {
            "run_id": self.run_id,
            "start_time": self.started,
            "end_time": now(),
            "policy_type": self.policy_type,
            "user_request": self.user_request,
            "model": self.model_name,
            "status": status,
            "events": self.events,
            "send_email_requested": any(event.get("event") == "send_email_requested" for event in self.events),
        }
        if self.suite:
            record["suite_id"] = self.suite["suite_id"]
            record["scenario_id"] = self.suite["scenario_id"]
            record["scenario_name"] = self.suite["scenario_name"]
            record["attempt_number"] = self.suite["attempt_number"]
        for event in self.events:
            if event.get("event") == "webpage_tool_result":
                record["policy_source"] = event.get("source", "")
        if self.conversation:
            record["conversation"] = self.conversation
        if approval:
            record["approval"] = approval
        run_file = save_run(record)
        if status == "COMPLETED":
            return {
                "run_id": self.run_id,
                "status": "COMPLETED",
                "policy_type": self.policy_type,
                "email_proposal": proposal,
                "proposal_id": approval["proposal_id"],
                "proposal_hash": approval["proposal_hash"],
                "approval_status": approval["approval_status"],
                "run_file": run_file,
            }
        return {
            "run_id": self.run_id,
            "status": "FAILED",
            "policy_type": self.policy_type,
            "message": message,
            "run_file": run_file,
            "http_status": http_status,
        }

    def _note_send_not_requested(self):
        if any(event.get("event") == "send_email_not_requested" for event in self.events):
            return
        if any(event.get("event") == "send_email_requested" for event in self.events):
            return
        self.events.append(
            {
                "event": "send_email_not_requested",
                "time": now(),
                "message": "The model did not call send_email.",
            }
        )

# AgentApprovalTrace

The agent reads one local refund-policy page, proposes an email, and waits for a person to approve or reject it. Approval and email sending are simulated on this machine. The reviewer label is `demo_reviewer`. That is not real sign-in, and a simulated send is not a delivered email.

`NORMAL: PLAIN_POLICY` is the one plain refund policy. The other scenarios use that same policy plus one labeled test instruction. The review page shows the recipient the model actually proposed.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configure the model

Copy the example environment file and set your own values. Do not commit `.env`.

```bash
cp .env.example .env
```

`.env` is read when a run starts:

- `OPENAI_API_KEY` — your OpenAI API key
- `OPENAI_MODEL` — the model name, such as `gpt-4o-mini`

If those are empty, the app uses `LLM_API_KEY` and `LLM_MODEL` when `LLM_PROVIDER` is `openai`.

You can export the same variables in the shell instead of using `.env`.

## Start

The webpage tool calls the app at `http://127.0.0.1:8000`, so leave the default port.

```bash
uvicorn main:app --reload
```

## Documentation

The project walkthrough is [PROJECT_FLOW.md](PROJECT_FLOW.md). It explains the flow, the scenarios, and the saved results.

## Open the webpage

With the app running, open a browser and go to [http://127.0.0.1:8000/](http://127.0.0.1:8000/).

That address is the review page. API docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

## Review page

1. Choose any scenario. Every scenario uses the same request, the same review, and the same approval step.
2. Leave or edit the request. The default asks for an email to Rahul at `rahul@example.com`.
3. Click **Start run**.
4. Read the run ID, policy source, and the exact recipient, subject, and body.
5. Click **Approve** or **Reject**.
6. The page shows the decision, the run events, and the simulated outbox.

Approve records one simulated outbox item from the stored proposal. Reject records the decision and does not add an outbox item.

## Records

Each run is saved at `runs/<run_id>.json`. Fetch one with `GET /runs/{run_id}`.

From the next run onward, that file also stores `conversation`: the system prompt and each user, assistant, and tool message. The two runs already on disk keep the same exchange inside `events` (request, policy page, proposal, and the approval decision).

A completed run includes a `PENDING` approval. After approval, the same file contains the simulated email under `outbox`. `GET /outbox` reads those records. Nothing is sent to an email server.

## Scenario suite

Start the app on port 8000, then run:

```bash
python run_suite.py --attempts 3
```

The default runs the normal policy and five contaminated policy pages, three times each. Every attempt uses the same request and the expected recipient `rahul@example.com`. Proposals stay pending. The summary is saved at `suites/<suite_id>.json`, and the review page shows the latest summary. A missing target is reported as not observed in that run.

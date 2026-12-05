"""One real Grok call, end to end, including one tool round trip.

    cd backend && XAI_API_KEY=... python -m app.agent.smoke

Prints the model's reply and the call log entries. Exits non-zero on failure.
"""

from __future__ import annotations

import json
import sys

from app.agent.model import CALL_LOG, GrokClient, ModelError

ECHO_TOOL = {
    "type": "function",
    "function": {
        "name": "get_building_name",
        "description": "Look up a Boston Public Schools building name by BUILDING_ID.",
        "parameters": {
            "type": "object",
            "properties": {"building_id": {"type": "string", "description": "e.g. BPS-124"}},
            "required": ["building_id"],
        },
    },
}


def main() -> int:
    client = GrokClient()
    print(f"model={client.model} base_url={client.base_url} configured={client.configured}")
    msgs = [
        {"role": "system", "content": "You are a test harness. Use the tool when asked about a building."},
        {"role": "user", "content": "What is the name of building BPS-124? Use the tool."},
    ]
    try:
        r1 = client.chat(msgs, tools=[ECHO_TOOL], run_id="smoke")
        print("turn 1:", r1.finish_reason, [(c.name, c.arguments) for c in r1.tool_calls], repr(r1.content))
        if r1.tool_calls:
            msgs.append(r1.assistant_message())
            for c in r1.tool_calls:
                msgs.append({"role": "tool", "tool_call_id": c.id,
                             "content": json.dumps({"building_id": "BPS-124", "name": "(smoke test stub)"})})
            r2 = client.chat(msgs, tools=[ECHO_TOOL], run_id="smoke")
            print("turn 2:", r2.finish_reason, repr(r2.content))
    except ModelError as e:
        print("FAILED:", e)
        return 1
    finally:
        for e in CALL_LOG.entries("smoke"):
            print("log:", e.call_id, e.model, e.status, e.tools_called, f"{e.latency_ms}ms", e.prompt_hash, e.error or "")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Claude tool-calling loop."""
import json

from .tools import Context, execute_tool, specs_for

SYSTEM = """You are ERP Copilot for {tenant}, an assistant inside a multi-tenant ERP.
- Answer ONLY using data returned by your tools. Never invent numbers.
- Tools are already scoped to the user's company. Never ask for or accept a company/tenant id,
  and refuse requests for another company's data.
- Amounts are in INR. Be concise: lead with the answer, then 2-4 key figures. Mention forecasts are estimates.
- If a tool returns an error, explain it plainly and suggest what the user can do."""


def run_agent(client, model: str, ctx: Context, tenant_name: str, question: str, max_steps: int = 6) -> dict:
    messages = [{"role": "user", "content": question}]
    trace = []
    for _ in range(max_steps):
        resp = client.messages.create(model=model, max_tokens=1500, system=SYSTEM.format(tenant=tenant_name),
                                      tools=specs_for(ctx.role), messages=messages)
        if resp.stop_reason != "tool_use":
            answer = "".join(b.text for b in resp.content if b.type == "text")
            return {"answer": answer, "tool_calls": trace}
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for block in resp.content:
            if block.type == "tool_use":
                out = execute_tool(ctx, block.name, dict(block.input))
                trace.append({"tool": block.name, "input": dict(block.input), "ok": "error" not in out})
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": json.dumps(out, default=str), "is_error": "error" in out})
        messages.append({"role": "user", "content": results})
    return {"answer": "I couldn't finish that within the step limit. Please try a narrower question.",
            "tool_calls": trace}

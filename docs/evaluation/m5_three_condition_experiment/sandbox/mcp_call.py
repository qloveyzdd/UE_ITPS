#!/workspace/ue_itps_m0/venv311/bin/python
"""One MCP tool call per invocation, for experiment conditions B, C and D.

Usage:
  mcp_call.py list
  mcp_call.py call <tool_name> '<json arguments>'
  mcp_call.py call <tool_name> @/path/to/args.json

Environment:
  UE_EXP_CONDITION   B, C or D (D hides ue_symbol)
  UE_EXP_LOG         path of the call log (jsonl), optional
"""
import asyncio, json, os, sys, time

REPO = "/workspace/ue_itps_m0/UE_ITPS"
PROJECT = "/workspace/ue_itps_experiment/lyra58/LyraStarterGame.uproject"
CACHE = "/workspace/ue_itps_experiment/mcp_cache"

async def main():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    cond = os.environ.get("UE_EXP_CONDITION", "B")
    log_path = os.environ.get("UE_EXP_LOG")
    params = StdioServerParameters(
        command="/workspace/ue_itps_m0/venv311/bin/python",
        args=["-m", "mcp_server", "--project", PROJECT, "--cache-dir", CACHE],
        cwd=REPO,
        env={"PYTHONDONTWRITEBYTECODE": "1", "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
    )
    mode = sys.argv[1] if len(sys.argv) > 1 else "list"
    started = time.time()
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            names = [t.name for t in tools.tools]
            if cond == "D":
                names = [n for n in names if n != "ue_symbol"]
            if mode == "list":
                out = []
                for t in tools.tools:
                    if t.name not in names:
                        continue
                    sch = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None)
                    out.append({"name": t.name, "description": t.description, "input_schema": sch})
                print(json.dumps(out, ensure_ascii=False))
                return
            if mode != "call" or len(sys.argv) < 3:
                print("usage: mcp_call.py list | call <tool> '<json>'", file=sys.stderr)
                sys.exit(2)
            tool = sys.argv[2]
            raw = sys.argv[3] if len(sys.argv) > 3 else "{}"
            if raw.startswith("@"):
                raw = open(raw[1:], encoding="utf-8").read()
            args = json.loads(raw) if raw.strip() else {}
            entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "condition": cond, "tool": tool, "arguments": args}
            if tool not in names:
                entry.update({"error": "tool-not-available", "returned_bytes": 0})
                if log_path:
                    open(log_path, "a", encoding="utf-8").write(json.dumps(entry, ensure_ascii=False) + "\n")
                print(json.dumps({"error": "tool-not-available", "tool": tool, "available": names}, ensure_ascii=False))
                sys.exit(3)
            res = await s.call_tool(tool, args)
            txt = "".join(getattr(c, "text", "") for c in res.content)
            err = bool(getattr(res, "is_error", getattr(res, "isError", False)))
            entry.update({"is_error": err, "returned_bytes": len(txt.encode("utf-8")), "seconds": round(time.time() - started, 2)})
            if log_path:
                open(log_path, "a", encoding="utf-8").write(json.dumps(entry, ensure_ascii=False) + "\n")
            print(txt)

asyncio.run(main())

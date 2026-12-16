"""Exercise the installed Codex app server without a model turn or global config."""
import asyncio
import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


async def check(home):
    # Trust only this checkout for the duration of the test.
    (home / "config.toml").write_text(
        f'[projects.{json.dumps(str(ROOT))}]\ntrust_level = "trusted"\n'
    )
    process = await asyncio.create_subprocess_exec(
        "codex", "app-server", "--stdio", cwd=ROOT,
        env={"PATH": os.environ["PATH"], "HOME": str(home), "CODEX_HOME": str(home),
             "UV_CACHE_DIR": str(home / "uv-cache")},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=2**22,
    )

    async def send(method, params, number=None):
        request = {"method": method, "params": params}
        if number is not None:
            request["id"] = number
        process.stdin.write((json.dumps(request) + "\n").encode())
        await process.stdin.drain()
        if number is None:
            return
        while line := await process.stdout.readline():
            reply = json.loads(line)
            if reply.get("id") == number:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error']['message']}")
                return reply["result"]
        raise RuntimeError("Codex exited before replying")

    try:
        async with asyncio.timeout(45):
            await send("initialize", {"clientInfo": {"name": "workplace_check", "version": "0.4.0"},
                                      "capabilities": {"experimentalApi": True}}, 1)
            await send("initialized", {})
            info = await send("thread/start", {"cwd": str(ROOT), "ephemeral": True,
                                                "approvalPolicy": "on-request", "sandbox": "read-only"}, 2)
            thread = info["thread"]["id"]
            result = await send("mcpServerStatus/list", {"threadId": thread, "serverName": "workplaceops"}, 3)
            tools = next((s["tools"] for s in result["data"] if s["name"] == "workplaceops"), {})
            print("Codex discovered", sorted(tools))
            if set(tools) != {"list_offices", "get_office_layout", "search_available_desks", "get_allocation_status"}:
                raise RuntimeError("Unexpected Codex tool set")
            result = await send("mcpServer/tool/call", {"threadId": thread, "server": "workplaceops",
                "tool": "get_office_layout", "arguments": {"office": "Fremont", "floor": 1}}, 4)
            if result.get("isError"):
                raise RuntimeError("Codex tool invocation failed")
            rows = result["structuredContent"]["result"]
            capacity = sum(row["capacity"] for row in rows)
            if capacity != 20 or any(row["office"] != "Fremont" or row["floor"] != 1 for row in rows):
                raise RuntimeError("Unexpected inventory")
            print("Codex get_office_layout returned Fremont floor 1 capacity", capacity)
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 4)
        except TimeoutError:
            process.kill()
            await process.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as path:
        asyncio.run(check(Path(path)))

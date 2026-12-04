#!/usr/bin/env python3
"""fleet plane: call the plane MCP server's tools from a shell, for lanes that cannot see them.

  fleet plane <tool> '<json arguments>'     e.g. fleet plane workitem '{"action":"body","workitem_identifier":"PROJ-1"}'
  fleet plane tools                          the tool names
  fleet plane selftest

Why (2026-12-04): Codex's model catalog moved every model to tool_mode "code_mode_only", and
lanes stopped seeing any MCP server from the user's config; the plane server itself started in
two seconds. A shell command works on every executor. It starts the same server the lanes use
(the "plane" entry in ~/.claude.json, or $FLEET_PLANE_MCP_JSON) over stdio and speaks MCP to it.
Same tools, same arguments, same access as the MCP. Standard library only.
"""
import json
import os
import subprocess
import sys


def server_entry():
    path = os.environ.get("FLEET_PLANE_MCP_JSON") or os.path.expanduser("~/.claude.json")
    with open(path) as f:
        d = json.load(f)
    s = (d.get("mcpServers") or {}).get("plane")
    if not s or not s.get("command"):
        raise SystemExit(f"fleet plane: no 'plane' server with a command in {path}")
    return s


class Client:
    def __init__(self, entry, runner=subprocess.Popen):
        env = dict(os.environ, **{k: str(v) for k, v in (entry.get("env") or {}).items()})
        self.p = runner([entry["command"], *(entry.get("args") or [])], stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        self.n = 0

    def send(self, msg):
        self.p.stdin.write((json.dumps(msg) + "\n").encode())
        self.p.stdin.flush()

    def request(self, method, params):
        self.n += 1
        rid = self.n
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise SystemExit(f"fleet plane: the server closed before answering {method}")
            try:
                msg = json.loads(line)
            except ValueError:
                continue  # a log line on stdout
            if msg.get("id") == rid:
                if "error" in msg:
                    raise SystemExit(f"fleet plane: {method} failed: {json.dumps(msg['error'])}")
                return msg.get("result") or {}

    def start(self):
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "fleet-plane", "version": "1"}})
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def close(self):
        try:
            self.p.kill()
        except Exception:
            pass


def render(result):
    parts = [c.get("text", "") for c in (result.get("content") or []) if c.get("type") == "text"]
    out = "\n".join(parts) if parts else json.dumps(result.get("structuredContent", result))
    return out, bool(result.get("isError"))


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    if argv[0] == "selftest":
        return selftest()
    c = Client(server_entry()).start()
    try:
        if argv[0] == "tools":
            print("\n".join(t["name"] for t in c.request("tools/list", {}).get("tools", [])))
            return 0
        args = json.loads(argv[1]) if len(argv) > 1 else {}
        out, err = render(c.request("tools/call", {"name": argv[0], "arguments": args}))
        print(out)
        return 1 if err else 0
    finally:
        c.close()


def selftest():
    import io
    ok = [True]

    def check(name, got, want):
        ok[0] &= got == want
        print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))

    class Fake:
        def __init__(self, argv, **kw):
            self.argv, self.env, self.stdin, self.out = argv, kw.get("env"), io.BytesIO(), []
            self.stdout = self

        def readline(self):
            sent = [json.loads(l) for l in self.stdin.getvalue().decode().splitlines() if l.strip()]
            last = [m for m in sent if "id" in m][-1]
            if last["method"] == "initialize":
                return (b"not json\n" if not self.out and self.out.append(1) is None and False else
                        (json.dumps({"jsonrpc": "2.0", "id": last["id"], "result": {}}) + "\n").encode())
            if last["method"] == "tools/call":
                a = last["params"]
                return (json.dumps({"jsonrpc": "2.0", "id": last["id"], "result": {
                    "content": [{"type": "text", "text": f"{a['name']} {a['arguments'].get('workitem_identifier')}"}]}}) + "\n").encode()
            return (json.dumps({"jsonrpc": "2.0", "id": last["id"], "result": {"tools": [{"name": "workitem"}]}}) + "\n").encode()

        def kill(self):
            pass

    c = Client({"command": "x", "args": ["stdio"], "env": {"K": "v"}}, runner=Fake).start()
    check("plane: env passed to the server", c.p.env.get("K"), "v")
    check("plane: tool call returns the text", render(c.request("tools/call", {"name": "workitem", "arguments": {"workitem_identifier": "P-1"}})), ("workitem P-1", False))
    check("plane: tools list", [t["name"] for t in c.request("tools/list", {})["tools"]], ["workitem"])
    check("plane: an error result is an error", render({"content": [{"type": "text", "text": "no"}], "isError": True}), ("no", True))
    print("selftest passed" if ok[0] else "selftest FAILED")
    return 0 if ok[0] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

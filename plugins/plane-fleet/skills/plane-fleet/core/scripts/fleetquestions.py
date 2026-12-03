#!/usr/bin/env python3
"""Owner rulings in ticket comments, for `fleet questions` (fleetctl.py).

2026-12-03, one project: the PM raised an owner question on a ticket the owner had already
answered in that ticket's comments. Plane is MCP only, so a script cannot read the comments:
the PM reads them (`workitem_comment list`) and passes the result with --comments, and this
module finds the rulings in it.

  fleet questions add --ticket T --text "..." --comments FILE|-   refuses (exit 3) when a comment
      already carries a ruling, or a closed question on T has an answer; --force adds it anyway
  fleet questions check --ticket T --comments FILE|-   closes T's open questions with the ruling
      found in the comments, in the same step
  fleet questions close <id> --answer "..." [--source <comment id or url>]   records the ruling
      and prints the line to post on the ticket, so the next check finds it

A ruling is a comment that says "Owner answer", "Owner ruling", "Owner decision" or "Owner
decided" (any case, also "owner's ..."). Standard library only. Python 3.9.
"""
import html, json, re

MARKER = re.compile(r"\bowner(?:'s)?\s+(answer(?:ed)?|ruling|ruled|decision|decided)\b", re.I)
TEXT_KEYS = ("comment_stripped", "comment_text", "text", "body", "comment_html", "comment")


def _strip(s):
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def comments_of(raw):
    """[{"text", "at", "id"}] from a `workitem_comment list` JSON (any nesting), or from plain
    text, one comment per blank-line-separated block."""
    try:
        d = json.loads(raw)
    except ValueError:
        return [{"text": b.strip(), "at": None, "id": None} for b in re.split(r"\n\s*\n", raw) if b.strip()]
    out = []

    def walk(x):
        if isinstance(x, dict):
            t = next((x[k] for k in TEXT_KEYS if isinstance(x.get(k), str) and x[k].strip()), None)
            if t is not None:
                out.append({"text": _strip(t), "at": x.get("created_at") or x.get("updated_at"), "id": x.get("id")})
                return
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and x.strip():
            out.append({"text": _strip(x), "at": None, "id": None})
    walk(d)
    return out


def rulings(comments):
    """The comments that carry an owner ruling, newest first when they have dates."""
    found = [c for c in comments if MARKER.search(c["text"])]
    return sorted(found, key=lambda c: str(c.get("at") or ""), reverse=True)


def ruling_text(c, n=300):
    t = re.sub(r"\s+", " ", c["text"]).strip()
    return t if len(t) <= n else t[:n - 1] + "…"


def post_line(qid, answer):
    """What the PM posts on the ticket when it closes a question, so a later check finds it."""
    return f"Owner ruling ({qid}): {answer}"


def selftest(check, run):
    """run(argv) -> (exit code, stdout): fleetctl.main with output captured, in a temp state home."""
    import os, tempfile
    d = tempfile.mkdtemp(prefix="fleetq-")
    mcp = json.dumps({"result": {"results": [
        {"id": "c1", "created_at": "2026-12-01T10:00:00Z", "comment_html": "<p>Engineer: blocked on the size limit</p>"},
        {"id": "c2", "created_at": "2026-12-02T09:00:00Z", "comment_html": "<p><b>Owner ruling</b>: keep both causes, no merge.</p>"}]}})
    plain = "Build notes here.\n\nNothing decided yet."
    fm, fp = os.path.join(d, "mcp.json"), os.path.join(d, "plain.txt")
    open(fm, "w").write(mcp); open(fp, "w").write(plain)
    cs = comments_of(mcp)
    check("questions: comments read from MCP JSON, tags stripped", [c["text"] for c in cs],
          ["Engineer: blocked on the size limit", "Owner ruling: keep both causes, no merge."])
    check("questions: a ruling is found by its marker", [c["id"] for c in rulings(cs)], ["c2"])
    check("questions: plain text splits on blank lines, no ruling", (len(comments_of(plain)), rulings(comments_of(plain))), (2, []))
    check("questions: the markers", [bool(MARKER.search(t)) for t in
                                      ("Owner answer: yes", "owner's decision: no", "OWNER DECIDED today", "the owner said maybe")],
          [True, True, True, False])
    code, out = run(["questions", "add", "--project", "qz", "--ticket", "QZ-1", "--text", "merge the causes?", "--comments", fm])
    check("questions add: refused when a comment already rules", (code, "already" in out, "keep both causes" in out), (3, True, True))
    code, out = run(["questions", "add", "--project", "qz", "--ticket", "QZ-1", "--text", "merge the causes?", "--comments", fm, "--force"])
    check("questions add: --force adds it anyway", (code, "question q1 open" in out), (0, True))
    code, out = run(["questions", "check", "--project", "qz", "--ticket", "QZ-1", "--comments", fm])
    check("questions check: closes the open one with the ruling, same step", (code, "closed q1" in out), (0, True))
    code, out = run(["questions", "list", "--project", "qz", "--all", "--json"])
    rows = json.loads(out)
    check("questions check: the ruling text is recorded", (rows[0]["closed"], rows[0]["answer"], rows[0].get("source")),
          (True, "Owner ruling: keep both causes, no merge.", "c2"))
    code, out = run(["questions", "add", "--project", "qz", "--ticket", "QZ-1", "--text", "merge the causes again?", "--comments", fp])
    check("questions add: a closed question on the ticket also refuses", (code, "q1" in out), (3, True))
    code, out = run(["questions", "add", "--project", "qz", "--ticket", "QZ-2", "--text", "which rounding?"])
    check("questions add: with no --comments it adds and says to read them", (code, "--comments" in out), (0, True))
    code, out = run(["questions", "check", "--project", "qz", "--ticket", "QZ-2", "--comments", fp])
    check("questions check: no ruling, nothing closed", (code, "no ruling" in out), (0, True))
    code, out = run(["questions", "close", "q2", "--project", "qz", "--answer", "half up", "--source", "c9"])
    check("questions close: records the ruling and prints the line to post",
          (code, "Owner ruling (q2): half up" in out), (0, True))

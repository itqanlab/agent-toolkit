#!/usr/bin/env python3
"""fleet lint-report: bare ticket and PR numbers in a report or an owner message.

2026-12-03, one project: the PM mixed ticket HLMNA-1711 with PR #1711 three times in one day,
and a scan found 10 ticket numbers that were also PR numbers. Fleet output names a ticket as
PROJ-N and a PR as #N, never a bare number.

  fleet lint-report <file | -> [--ident PROJ] [--cwd DIR] [--json]

Flags every 3 to 5 digit number not written as PROJ-N or #N. Not flagged: years (1900-2099),
times (14:30), dates (2026-12-03), numbers with a thousands separator or a decimal point
(1,374 · 2.5), money with a currency (157k EGP, $1374, 1374 USD), a number followed by a unit
(300 ms, 47 minutes, 512 MB, 20k tokens, 1200 lines, 90%), line numbers (file.ts:123,
line 123, L123), ports and pids (port 5533, pid 4012), versions (v3.4.0), hex hashes, URLs,
and anything inside `code` or a fenced code block. Exit 0 clean, 1 with findings.
Standard library only. Python 3.9.
"""
import json, os, re, sys

CURRENCY = r"(?:EGP|USD|EUR|GBP|SAR|AED|LE|L\.E\.|ج\.م|جنيه|\$|€|£)"
UNITS = (r"(?:ms|s|sec|secs|seconds?|m|mins?|minutes?|h|hrs?|hours?|d|days?|weeks?|months?|years?|"
         r"[KMGT]i?B|[kmgt]b|bytes?|[kKmM]|tokens?|lines?|files?|calls?|rows?|runs?|tests?|specs?|"
         r"px|pt|cores?|points?|pts|%|x|×|items?|tickets?|PRs|commits?|words?|chars?|characters?|"
         r"users?|orders?|steps?|times|records?|entries|requests?|errors?|jobs?|workers?|sessions?|"
         r"runner|EGP|USD)")
SAFE_BEFORE = re.compile(r"(?:\bline|\blines|\bport|\bpid|\bpids|\bL|\bexit|\bcode|\bstatus|\bHTTP|\bv|\bversion|"
                         r"\bnode|\bpython|\bstep|\bround|\bgroup|\bslot|\bpage|\bchapter|§)\s?$", re.I)


def masked(text):
    """The text with code spans, fenced blocks and URLs blanked (same length, so columns hold)."""
    blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))
    text = re.sub(r"```.*?(```|$)", blank, text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", blank, text)
    text = re.sub(r"\bhttps?://\S+", blank, text)
    return text


def findings(text, ident=None):
    """[{line, col, number, context, hint}] for every bare 3-5 digit number."""
    prefix = re.escape(ident) if ident else r"[A-Z][A-Z0-9]{1,9}"
    m_text = masked(text)
    out = []
    for i, (raw, line) in enumerate(zip(text.splitlines(), m_text.splitlines()), start=1):
        for m in re.finditer(r"(?<![\w.,:#/-])(\d{3,5})(?![\w]|[.,]\d|:\d)", line):
            n, a, b = m.group(1), m.start(1), m.end(1)
            before, after = line[:a], line[b:]
            if re.search(prefix + r"-$", before) or re.search(r"\b[A-Z][A-Z0-9]{1,9}-$", before):
                continue                                    # PROJ-N
            if len(n) == 4 and 1900 <= int(n) <= 2099:
                continue                                    # a year
            if re.match(r"\s?[-–]\s?\d+\b", after) or re.match(r"\s?/\d", after):
                continue                                    # a range or a date part (1200-1300, 2026-12)
            if re.search(CURRENCY + r"\s?$", before) or re.match(r"\s?(?:[kKmM]\s?)?" + CURRENCY, after):
                continue                                    # money
            if re.match(r"\s?" + UNITS + r"(?![A-Za-z])", after):
                continue                                    # a count with its unit
            if SAFE_BEFORE.search(before):
                continue                                    # line 123, port 5533, pid 4012
            if re.match(r"[a-f]", after):
                continue                                    # part of a hex hash
            word = re.search(r"(\w+)\s*$", before)
            w = (word.group(1).lower() if word else "")
            hint = (f"a PR? write #{n}" if w in ("pr", "prs", "pull") else
                    f"a ticket? write {ident or 'PROJ'}-{n}" if w in ("ticket", "tickets", "issue", "task") else
                    f"write {ident or 'PROJ'}-{n} for a ticket or #{n} for a PR")
            out.append({"line": i, "col": a + 1, "number": n, "context": raw.strip()[:120], "hint": hint})
    return out


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fleet lint-report", description="Flag bare ticket and PR numbers.")
    ap.add_argument("file", nargs="?"); ap.add_argument("--ident"); ap.add_argument("--cwd")
    ap.add_argument("--json", action="store_true"); ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        bad = []

        def check(name, got, want):
            ok = got == want
            print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": got {got!r}, want {want!r}"))
            if not ok:
                bad.append(name)
        selftest(check)
        return 1 if bad else 0
    if not a.file:
        ap.error("give a file, or - for stdin")
    ident = a.ident
    if not ident:
        try:
            sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
            import fleetctl
            ident = ((fleetctl.project_config(os.path.abspath(a.cwd or os.getcwd())) or {}).get("plane") or {}).get("identifier")
        except Exception:
            ident = None
    text = sys.stdin.read() if a.file == "-" else open(a.file, encoding="utf-8", errors="replace").read()
    f = findings(text, ident)
    if a.json:
        print(json.dumps(f, indent=2, ensure_ascii=False))
    elif not f:
        print("lint-report: clean (every ticket is PROJ-N, every PR #N)")
    else:
        print(f"lint-report: {len(f)} bare number(s). A ticket is {ident or 'PROJ'}-N, a PR is #N:")
        for x in f:
            print(f"  {x['line']}:{x['col']} {x['number']}: {x['hint']} · {x['context']}")
    return 1 if f else 0


def selftest(check):
    nums = lambda t: [x["number"] for x in findings(t, "HLMNA")]
    check("lint: a bare number is flagged", nums("Merged 1711 and moved on."), ["1711"])
    check("lint: PROJ-N and #N are fine", nums("HLMNA-1711 is in PR #1711; ATK-64 too."), [])
    check("lint: 'PR 1711' suggests #1711", findings("see PR 1711", "HLMNA")[0]["hint"], "a PR? write #1711")
    check("lint: 'ticket 1711' suggests PROJ-N", findings("ticket 1711 waits", "HLMNA")[0]["hint"], "a ticket? write HLMNA-1711")
    check("lint: years, times and dates pass", nums("On 2026-12-03 at 14:30, in 2025, and 03/12/2026."), [])
    check("lint: money with a currency passes", nums("157k EGP, $1374, 1374 USD, 2500 جنيه, EGP 900"), [])
    check("lint: thousands separators and decimals pass", nums("1,374 orders and 12.345 seconds; 157,000"), [])
    check("lint: units pass", nums("300 ms, 47 minutes, 512 MB, 2000 lines, 120 tokens, 900%, 4096 bytes"), [])
    check("lint: line numbers pass", nums("fleetres.py:123, src/a.ts:1201:4, line 456, L789"), [])
    check("lint: ports, pids and exit codes pass", nums("port 5533, pid 4012, exit 127"), [])
    check("lint: code and URLs pass", nums("run `kill 101 102` and see https://github.com/o/r/pull/1711\n```\n1234\n```"), [])
    check("lint: versions and hashes pass", nums("v3.4.0 at abc1234 and 1234abc"), [])
    check("lint: two and six digit numbers are not ticket-sized", nums("12 of 123456"), [])
    check("lint: every bare one in a line, with its column", [(x["number"], x["col"]) for x in findings("1805 split into 1813 and 1814", "HLMNA")],
          [("1805", 1), ("1813", 17), ("1814", 26)])
    check("lint: another project's ids pass too", nums("ATK-60 and PMCP-25"), [])
    check("lint: a range is not two tickets", nums("pages 1200-1300"), [])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""fleet models: which models can run right now, and what they cost. Nothing here is a written list.

  fleet models [<executor>] [--refresh] [--json]   the live models per executor: level, price, release, state
  fleet models resolve <executor> <level>          the model a level means now (what a lane is started with)
  fleet models bad <executor> <model> "<error>"    leave a model out for a day; run-lane calls this by itself

A config names an executor and a LEVEL, never a model version:

    {"executor": "codex", "level": "strong"}

The level becomes a model at the moment it is needed:
  1. the executor's own CLI says what it offers this account (executors.<exe>.list_models)
  2. public list prices and release dates come from models.dev, and the output price gives the level
     (registry `model_levels`: top, strong, light, cheap)
  3. the first one in the vendor's own order wins (`list_models.ranked`), else the newest. None at that level: the
     next level up, then the next down
A CLI that also serves other vendors' models is used for its own (`level_vendor`); an entry can ask for another
one's, to spend that quota too: {"executor": "antigravity", "level": "strong", "vendor": "anthropic"}
Claude needs no list: its aliases always mean the newest model (executors.claude.level_aliases).

A config that still names a model keeps working while the CLI offers it. Once it does not, the entry is resolved
by its level, and `fleet models` and `fleet pick` say so. A model whose lane failed because the model is not
there is left out for 24 h.

Why (2026-12-23): lists written by hand were wrong three times in a month. Pipelines were started on models that
were retired or belonged to a cancelled plan, and prices missing from the list hid more than half of the spend.

The list is kept for `model_levels.max_age_hours` (6), in {state_home}/models.json. No network: the last list is used.
Standard library only.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PRICES_URL = "https://models.dev/api.json"
EFFORT = re.compile(r"-(minimal|low|medium|high|xhigh|max)$")
LEVELS = ("top", "strong", "light", "cheap")
DEFAULT_LEVELS = {"top": 25, "strong": 8, "light": 1.5, "cheap": 0}     # lowest output price, USD per 1M tokens
GONE = re.compile(r"model[^\n]{0,60}(not (?:found|exist|supported|available|offered)|does ?n.t exist|no longer|unknown|invalid|retired|deprecated)"
                  r"|(?:unknown|unsupported|invalid|no such|unavailable) model|model_not_found|issue with the selected model", re.I)


def fleetctl():
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


def path(home):
    return os.path.join(home, "models.json")


def load(home):
    try:
        with open(path(home)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(home, st):
    os.makedirs(home, exist_ok=True)
    tmp = f"{path(home)}.{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, path(home))


# ---------------------------------------------------------------- reading the world
def parse(fmt, text):
    """[{id, efforts, order}] from one CLI's listing. Hidden models are left out: the vendor does not offer them."""
    out = {}
    if fmt == "codex":
        d = json.loads(text)
        for i, m in enumerate(d.get("models") or []):
            if m.get("visibility") in (None, "list") and m.get("slug"):
                out[m["slug"]] = {"id": m["slug"], "order": m.get("priority", i), "efforts": [
                    e.get("effort") if isinstance(e, dict) else e for e in m.get("supported_reasoning_levels") or []]}
        return list(out.values())
    for line in text.splitlines():
        s = line.split("\t")[0].strip()
        if not re.fullmatch(r"[\w./:@-]+", s) or not re.search(r"[a-z].*[-/.:]|\d", s):
            continue
        e = EFFORT.search(s) if fmt == "effort-suffix" else None
        base = s[:e.start()] if e else s
        m = out.setdefault(base, {"id": base, "order": len(out), "efforts": []})
        if e:
            m["efforts"].append(e.group(1))
    return list(out.values())


def list_live(exe, spec):
    r = subprocess.run([exe.get("binary") or spec["args"][0], *spec["args"]], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-200:] or f"exit {r.returncode}")
    got = parse(spec.get("format"), r.stdout)
    if not got:
        raise RuntimeError("the CLI listed no model")
    return got


def fetch_prices(providers):
    req = urllib.request.Request(PRICES_URL, headers={"User-Agent": "plane-fleet"})
    with urllib.request.urlopen(req, timeout=25) as r:
        d = json.load(r)
    out = {}
    for p in providers:
        for m in ((d.get(p) or {}).get("models") or {}).values():
            c = m.get("cost") or {}
            if "input" not in c or "output" not in c or m["id"] in out:
                continue
            out[m["id"]] = {"input": c["input"], "output": c["output"], "vendor": p, "release": m.get("release_date") or "",
                            **({"cache_read": c["cache_read"]} if "cache_read" in c else {})}
    return out


def refresh(reg, home, lister=list_live, pricer=fetch_prices):
    """Ask every enabled executor and the price list at the same time. What fails keeps its last answer."""
    from concurrent.futures import ThreadPoolExecutor
    st = load(home)
    exes = {n: e for n, e in (reg.get("executors") or {}).items()
            if isinstance(e, dict) and e.get("list_models") and not e.get("disabled")}
    lv = reg.get("model_levels") or {}
    errors = {}
    with ThreadPoolExecutor(8) as pool:
        jobs = {n: pool.submit(lister, e, e["list_models"]) for n, e in exes.items()}
        prices = pool.submit(pricer, lv.get("price_providers") or ["anthropic", "openai", "google"])
        for n, j in jobs.items():
            try:
                st.setdefault("live", {})[n] = {"at": time.time(), "models": j.result()}
            except Exception as e:
                errors[n] = str(e)[:200]
        try:
            st["prices"] = {**(st.get("prices") or {}), **prices.result()}      # a retired model keeps its last price
        except Exception as e:
            errors["prices"] = str(e)[:200]
    st.update(at=time.time(), errors=errors)
    save(home, st)
    return st


def needed(reg):
    """True when some enabled executor other than Claude can list its models."""
    return any(isinstance(e, dict) and e.get("list_models") and not e.get("disabled") for e in (reg.get("executors") or {}).values())


def ensure(reg, home):
    """Refresh when the list is missing or old. Called by the commands that are about to pick or price."""
    if os.environ.get("FLEET_MODELS_OFFLINE") == "1" or not needed(reg):
        return False
    age = time.time() - (load(home).get("at") or 0)
    if age < 3600 * float((reg.get("model_levels") or {}).get("max_age_hours") or 6):
        return False
    refresh(reg, home)
    return True


# ---------------------------------------------------------------- deciding
def bare(model):
    return EFFORT.sub("", str(model or "")).split("/")[-1]


def price_of(st, model):
    t = st.get("prices") or {}
    return t.get(model) or t.get(bare(model))


def level_of(reg, price):
    if not price:
        return None
    lv = {**DEFAULT_LEVELS, **{k: v for k, v in (reg.get("model_levels") or {}).items() if k in LEVELS}}
    return next((n for n in LEVELS if price["output"] >= lv[n]), "cheap")


def is_bad(st, exe, model, now=None):
    b = (st.get("bad") or {}).get(f"{exe}:{bare(model)}")
    return bool(b) and (now or time.time()) - b.get("at", 0) < 86400


def ranked(reg, st, exe, level, vendor=None):
    """Every model this executor offers at a level, best first; the nearest level when it has none there."""
    e = (reg.get("executors") or {}).get(exe) or {}
    al = e.get("level_aliases")
    if al:
        order = [level] + [x for x in reversed(LEVELS[:LEVELS.index(level)])] + list(LEVELS[LEVELS.index(level) + 1:])
        return [al[x] for x in order if x in al and not is_bad(st, exe, al[x])][:1]
    rows, by_vendor = [], bool((e.get("list_models") or {}).get("ranked"))
    vendor = vendor or e.get("level_vendor")
    for m in ((st.get("live") or {}).get(exe) or {}).get("models") or []:
        p = price_of(st, m["id"])
        if not p or is_bad(st, exe, m["id"]) or (vendor and p.get("vendor") != vendor):
            continue
        rows.append((level_of(reg, p), -(m.get("order") or 0) if by_vendor else 0, p.get("release") or "", p["output"], m["id"]))
    i = LEVELS.index(level)
    for want in [level, *reversed(LEVELS[:i]), *LEVELS[i + 1:]]:
        hit = sorted((r for r in rows if r[0] == want), key=lambda r: r[1:4], reverse=True)
        if hit:
            return [r[-1] for r in hit]
    return []


def settle(reg, st, entry, notes, where=""):
    """One {executor, model|level} entry with a model that can run now, or None."""
    exe, level, model = entry.get("executor") or entry.get("exe"), entry.get("level"), entry.get("model")
    e = (reg.get("executors") or {}).get(exe) or {}
    if not level and model in LEVELS:
        level, model = model, None
    if model and not level:
        live = ((st.get("live") or {}).get(exe) or {}).get("models")
        if e.get("level_aliases") or not e.get("list_models"):
            return entry
        offered = live is None or bare(model) in {bare(m["id"]) for m in live} or model in {m["id"] for m in live}
        if offered and not is_bad(st, exe, model):
            return entry
        p = price_of(st, model)
        level = level_of(reg, p) or "strong"
        got = ranked(reg, st, exe, level, entry.get("vendor") or (p or {}).get("vendor"))
        notes.append(f"{where}{exe}:{model} is not offered now" + (f", using {got[0]}" if got else ", left out"))
        return {**entry, "model": got[0], "level": level, "instead_of": model} if got else None
    if level not in LEVELS:
        return entry
    got = ranked(reg, st, exe, level, entry.get("vendor"))
    if not got:
        notes.append(f"{where}{exe}: no {level} model is known; run `fleet models --refresh`")
        return None
    return {**entry, "model": got[0], "level": level}


def resolve_registry(reg, home):
    """Turn every level in the registry into a model that is offered now, and lay the live prices under the owner's own."""
    st, notes = load(home), []
    off = {n for n, e in (reg.get("executors") or {}).items() if isinstance(e, dict) and e.get("disabled")}
    for role, kinds in (reg.get("candidates") or {}).items():
        if not isinstance(kinds, dict):
            continue
        for kind, lst in kinds.items():
            if isinstance(lst, list):
                done, seen = [], set()
                for c in lst:
                    if not isinstance(c, dict):
                        continue
                    c = c if c.get("executor") in off else settle(reg, st, c, notes, f"{role}/{kind} ")
                    if not c:
                        continue
                    key = (c.get("executor"), c.get("model"), c.get("effort"))
                    if key not in seen:
                        seen.add(key)
                        done.append(c)
                kinds[kind] = done
    for table in (reg.get("fallback") or {}, *[t for t in (reg.get("pins") or {}).values() if isinstance(t, dict)]):
        for k, c in list(table.items()):
            if isinstance(c, dict) and c.get("executor") and c["executor"] not in off:
                got = settle(reg, st, c, notes, f"{k} ")
                if got:
                    table[k] = got
                else:
                    table.pop(k)
    for role, esc in (reg.get("escalation") or {}).items():
        if isinstance(esc, dict) and isinstance(esc.get("to"), dict):
            esc["to"] = settle(reg, st, esc["to"], notes, f"escalation {role} ") or esc["to"]
    for n, d in (st.get("live") or {}).items():
        if n in (reg.get("executors") or {}):
            reg["executors"][n]["models"] = [m["id"] for m in d["models"]]
    if st.get("prices"):
        pr = reg.setdefault("prices", {})
        pr["models"] = {**st["prices"], **(pr.get("models") or {})}
        pr["source"] = "public list prices from models.dev" + (", with the owner's own on top" if len(pr["models"]) > len(st["prices"]) else "")
    reg["_model_notes"] = list(dict.fromkeys(notes))
    return reg


def mark_bad(home, exe, model, why):
    st = load(home)
    st.setdefault("bad", {})[f"{exe}:{bare(model)}"] = {"at": time.time(), "why": str(why)[:300]}
    st["at"] = 0        # ask the CLI again before the next pick
    save(home, st)


def table(reg, st, only=None):
    out = []
    for n, e in (reg.get("executors") or {}).items():
        if not isinstance(e, dict) or (only and n != only):
            continue
        if e.get("disabled"):
            out.append(f"{n}: off in the config")
            continue
        if e.get("level_aliases"):
            out.append(f"{n}: " + " · ".join(f"{k} = {v}" for k, v in e["level_aliases"].items()) + "  (aliases, always the newest)")
            continue
        d = (st.get("live") or {}).get(n)
        if not d:
            out.append(f"{n}: not asked yet" + (f" ({st['errors'][n]})" if n in (st.get("errors") or {}) else ""))
            continue
        out.append(f"{n}: {len(d['models'])} offered, asked {round((time.time() - d['at']) / 3600, 1)} h ago" +
                   (f"; the last try failed: {st['errors'][n]}" if n in (st.get("errors") or {}) else ""))
        best = {ranked(reg, st, n, lv)[0]: lv for lv in reversed(LEVELS) if ranked(reg, st, n, lv)}
        for m in d["models"]:
            p = price_of(st, m["id"])
            state = "FAILED, left out for a day" if is_bad(st, n, m["id"]) else "used for " + best[m["id"]] if m["id"] in best else ""
            out.append(f"  {m['id']:<30} {level_of(reg, p) or 'no price':<9} " + (f"${p['input']:g} in, ${p['output']:g} out, {p['release']}" if p else "never picked by itself") + (f"  <- {state}" if state else ""))
    for x in reg.get("_model_notes") or []:
        out.append("note: " + x)
    return "\n".join(out)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] == ["selftest"]:
        return run_selftest()
    fc = fleetctl()
    as_json, force = "--json" in a, "--refresh" in a
    a = [x for x in a if x not in ("--json", "--refresh")]
    if a[:1] == ["failed"] and len(a) == 3:      # run-lane, with the CLI's error on stdin
        why = sys.stdin.read()
        if GONE.search(why):
            mark_bad(fc.STATE_HOME, a[1], a[2], why)
            print(f"{a[1]}:{a[2]} is not offered now; left out for 24 h")
        return 0
    if a[:1] == ["offered"] and len(a) == 3:     # run-lane, before it starts: from the kept list, no network
        reg, st = fc.load_registry(os.getcwd()), load(fc.STATE_HOME)
        got = settle(reg, st, {"executor": a[1], "model": a[2]}, [])
        print((got or {}).get("model") or "")
        return 0
    if a[:1] == ["bad"] and len(a) >= 4:
        mark_bad(fc.STATE_HOME, a[1], a[2], " ".join(a[3:]))
        print(f"{a[1]}:{a[2]} is left out for 24 h")
        return 0
    reg = fc.load_registry(os.getcwd())
    if force:
        refresh(reg, fc.STATE_HOME)
    else:
        ensure(reg, fc.STATE_HOME)
    reg, st = fc.load_registry(os.getcwd()), load(fc.STATE_HOME)
    if a[:1] == ["resolve"] and len(a) == 3:
        got = ranked(reg, st, a[1], a[2]) if a[2] in LEVELS else []
        if not got:
            print(f"no {a[2]} model is known for {a[1]}", file=sys.stderr)
            return 3
        print(got[0])
        return 0
    if as_json:
        print(json.dumps({k: st.get(k) for k in ("at", "live", "errors", "bad")} | {"notes": reg.get("_model_notes")}, indent=2))
    else:
        print(table(reg, st, a[0] if a else None))
    return 0


def run_selftest():
    ok = [True]

    def check(name, got, want):
        ok[0] &= got == want
        print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
    selftest(check)
    print("selftest passed" if ok[0] else "selftest FAILED")
    return 0 if ok[0] else 1


def selftest(check):
    import copy
    import shutil
    import tempfile
    cx = json.dumps({"models": [{"slug": "a-2-big", "visibility": "list", "priority": 1, "supported_reasoning_levels": [{"effort": "high"}]},
                                {"slug": "a-1-big", "visibility": "list", "priority": 2}, {"slug": "a-old", "visibility": "hide"}]})
    check("models: a hidden model is not offered", [m["id"] for m in parse("codex", cx)], ["a-2-big", "a-1-big"])
    lines = "Fetching available models...\ng-2-high\tG 2 (High)\ng-2-low\tG 2 (Low)\nc-9-high\tOther\n"
    check("models: one row per model, with its efforts", [(m["id"], m["efforts"]) for m in parse("effort-suffix", lines)],
          [("g-2", ["high", "low"]), ("c-9", ["high"])])
    check("models: provider/model lines", [m["id"] for m in parse("lines", "zen/x-1-free\nzen/y-2\n")], ["zen/x-1-free", "zen/y-2"])
    check("models: errors that mean the model is not there", [bool(GONE.search(t)) for t in (
        "The model `a-1` does not exist", "unknown model: x", "There's an issue with the selected model", "429 rate limit", "tests failed: model spec")],
        [True, True, True, False, False])
    d = tempfile.mkdtemp(prefix="fleetmodels-")
    try:
        base = {"executors": {"cx": {"list_models": {"args": ["m"], "format": "codex"}}, "ag": {"list_models": {"args": ["m"]}, "level_vendor": "g"},
                              "claude": {"level_aliases": {"strong": "opus", "cheap": "haiku"}}, "off": {"list_models": {"args": ["m"]}, "disabled": True}},
                "candidates": {"engineer": {"*": [{"executor": "cx", "level": "strong"}, {"executor": "cx", "model": "a-0-big"}, {"executor": "ag", "level": "strong"},
                                                  {"executor": "claude", "level": "light"}, {"executor": "off", "level": "strong"}]}},
                "fallback": {"engineer": {"executor": "cx", "level": "top"}}, "prices": {"models": {"mine": {"input": 1, "output": 1}}}}
        asked = []

        def lister(e, spec):
            asked.append(1)
            return parse("codex", cx) if spec.get("format") else parse("effort-suffix", lines)
        prices = {"a-2-big": {"input": 2, "output": 10, "release": "2026-02", "vendor": "o"}, "a-1-big": {"input": 2, "output": 10, "release": "2026-01", "vendor": "o"},
                  "g-2": {"input": 1, "output": 9, "release": "2026-01", "vendor": "g"}, "c-9": {"input": 1, "output": 20, "release": "2026-03", "vendor": "c"}}
        refresh(base, d, lister, lambda p: prices)
        check("models: an executor that is off is not asked", len(asked), 2)
        reg = resolve_registry(copy.deepcopy(base), d)
        got = [(c["executor"], c.get("model")) for c in reg["candidates"]["engineer"]["*"]]
        check("models: a level becomes the newest model, and a retired name falls into the same place",
              got, [("cx", "a-2-big"), ("ag", "g-2"), ("claude", "opus"), ("off", None)])
        check("models: the retired name is reported", "cx:a-0-big is not offered now, using a-2-big" in reg["_model_notes"][0], True)
        check("models: no model at the level takes the nearest one", reg["fallback"]["engineer"]["model"], "a-2-big")
        check("models: live prices, with the owner's on top", (reg["prices"]["models"]["a-2-big"]["output"], reg["prices"]["models"]["mine"]["output"]), (10, 1))
        mark_bad(d, "cx", "a-2-big", "model does not exist")
        check("models: a model that failed is left out", ranked(base, load(d), "cx", "strong"), ["a-1-big"])
        check("models: for a day", is_bad(load(d), "cx", "a-2-big", time.time() + 90000), False)

        def down(*a):
            raise RuntimeError("no network")
        st = refresh(base, d, down, down)
        check("models: when nothing answers, the last list stays", (len(st["live"]["cx"]["models"]), sorted(st["errors"])), (2, ["ag", "cx", "prices"]))
        plain = resolve_registry({"executors": {"cx": base["executors"]["cx"]}, "candidates": {"r": {"*": [{"executor": "cx", "model": "x"}]}}}, os.path.join(d, "none"))
        check("models: with no list yet, a named model is left alone", plain["candidates"]["r"]["*"], [{"executor": "cx", "model": "x"}])
        two = {"live": {"ag": {"models": [{"id": "c-9", "order": 0}, {"id": "c-10", "order": 1}, {"id": "g-2", "order": 2}]}},
               "prices": {**prices, "c-10": {"input": 1, "output": 10, "release": "2026-09", "vendor": "c"}}}
        ag = {"executors": {"ag": {"list_models": {"ranked": True}, "level_vendor": "g"}}}
        rx = re.compile(r"\b(?:gpt|gemini|kimi|glm|deepseek|mistral|qwen|minimax)-[a-z-]*\d(?!h)|\bclaude-[a-z]+-\d", re.I)
        root, named = os.path.normpath(os.path.join(HERE, "..", "..")), []
        for d0, _, files in os.walk(root):
            for f in files:
                if f.endswith((".md", ".json")) and f != "CHANGELOG.md" and rx.search(open(os.path.join(d0, f), errors="replace").read()):
                    named.append(os.path.relpath(os.path.join(d0, f), root))
        check("models: no shipped config, brief or doc names a model version", named, [])
        check("models: the vendor's order beats a newer, smaller model", ranked(ag, two, "ag", "strong", "c"), ["c-9", "c-10"])
        check("models: by default a CLI is used for its own models", ranked(ag, two, "ag", "strong"), ["g-2"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())

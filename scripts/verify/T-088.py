"""T-088 code-impact evidence for the Analysis Agent, checked on real pull requests of the FoodLife test repository.

FoodLife (bscsFarheenImam/FoodLife) is a small food-ordering page whose pull requests break it on purpose. Before T-088
every one of them scored Low (FoodLife #9: 9 lines of HTML that app.js needs, deleted). Read-only GitHub calls.

Asserts:
  1. tests/test_code_impact.py: removed ids, functions and deleted files that other code still uses, files that stop
     parsing (not ones already broken), names inside strings ignored, an incomplete check said and never treated as clean,
     the review's middle answer counts, it never lowers, low confidence raises at most to Medium, strict schema.
  2. Real pull requests, rules only: #9 (deleted HTML that app.js uses), #8, #7 (removed functions still called),
     #5 (a quote deleted, app.js no longer parses) and #2 are High, each with a "code impact:" factor naming the file and line.
  3. Negative: #3 (README only) gets no code-impact factor and stays Low; with AGENT_IMPACT_CHECK=0 #9 is Low again
     (the evidence is what raised it); a commit that cannot be read is reported "incomplete", never as clean.
  4. The model impact review sees #9's evidence and rates it major or severe; #3 none or minor. When no model answers
     (no keys) this step is reported and the label rests on the rules, never on a guess; with a key set it must answer.
     Also negative: a harmless refactor (local rename, comment, same name in another language) gets no finding.
  5. ruff and mypy are clean.
"""
import asyncio, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.update({"AGENT_TRACE_CONSOLE": "0", "AGENT_CI_CHECK": "0", "AGENT_IMPACT_CHECK": "1"})
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
try:  # a token keeps the run under GitHub's anonymous limit of 60 calls an hour; the repository is public either way
    TOKEN = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20).stdout.strip() or None
except OSError:
    TOKEN = None

from agents import analysis  # noqa: E402
from agents.analysis import _as_data, read_impact, score_pr  # noqa: E402
from agents.code_impact import analyse  # noqa: E402
from agents.impact_review import LEVELS, review  # noqa: E402
from agents.llm import _has_key, chain  # noqa: E402

REPO = "bscsFarheenImam/FoodLife"
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


# 1. unit tests
r = subprocess.run([py, "-m", "unittest", "tests.test_code_impact", "-v"], cwd=ROOT, capture_output=True, text=True, timeout=300)
print(r.stderr[-1500:])
check("tests/test_code_impact.py passes", r.returncode == 0, r.stderr[-400:])

# 2. real pull requests
scored = {}
for n, cites in ((9, "app.js:"), (8, "app.js:"), (7, "app.js:"), (5, "no longer parses"), (2, "app.js")):
    res = score_pr(f"{REPO}#{n}", refresh=True, token=TOKEN)
    scored[n] = res
    impact = [x for x in res.get("risk_factors", []) if x.startswith("code impact:")]
    print(f"  #{n} {res.get('risk_label')}: " + " | ".join(impact[:3]))
    check(f"#{n} is High from code-impact evidence", res.get("risk_label") == "High" and bool(impact), str(res)[:300])
    check(f"#{n} cites the evidence ({cites})", any(cites in x for x in impact), str(impact)[:300])
check("#9 names the removed ids that app.js still uses",
      all(any(f'id "{i}"' in x for x in scored[9]["risk_factors"]) for i in ("search", "menu", "no-results")))
check("#9 hands the dependent lines of app.js to the model", any(x.startswith("app.js:") for x in scored[9]["impact_related"]))

# 3. negative cases
readme = score_pr(f"{REPO}#3", refresh=True, token=TOKEN)
check("#3 (README only) has no code-impact finding and stays Low",
      readme.get("risk_label") == "Low" and not any(x.startswith("code impact") for x in readme["risk_factors"]),
      str(readme.get("risk_factors")))
os.environ["AGENT_IMPACT_CHECK"] = "0"
off = score_pr(f"{REPO}#9", refresh=True, token=TOKEN)
os.environ["AGENT_IMPACT_CHECK"] = "1"
check("with the check off, #9 falls back to Low (the evidence raised it)", off.get("risk_label") == "Low", str(off)[:200])
# an everyday refactor: a local variable renamed, a comment and another language mention a removed name -> nothing
BEFORE = {"a.js": "function load() {\n  const data = get();\n  return data;\n}\n// see init\n",
          "x.py": "def validate(f):\n    return True\n"}
AFTER = {"a.js": "function load() {\n  const rows = get();\n  return rows;\n}\n// see init\n", "x.py": "",
         "b.js": "function show(data) { return validate(data); } // init\n"}
calm = analyse([{"filename": "a.js", "status": "modified"}, {"filename": "x.py", "status": "modified"}], BEFORE, AFTER, [])
check("a harmless refactor gets no code-impact finding", calm["findings"] == [], str(calm["findings"]))
gone = read_impact("check#0", REPO, {"base": {"sha": "0" * 40}, "head": {"sha": "f" * 40}}, [], TOKEN)
check("an unreadable commit is reported incomplete, not clean",
      gone is not None and gone["findings"] == [] and bool(gone["incomplete"]), str(gone))

# 4. model impact review, with the same inputs the agent gives it
analysis._CACHE.clear()


def ask_review(res: dict) -> list:
    return asyncio.run(review(_as_data(res["title"]), _as_data(res["diff_summary"]), res["impact_findings"],
                              [_as_data(x) for x in res["impact_related"]]))


broken, plain = ask_review(scored[9]), ask_review(readme)
keys = any(_has_key(n) for n in chain("classify"))
if not broken and not plain:
    print("  no model answered: the labels above rest on the rules and evidence only")
    check("no model answered, and no model key is set (with a key the review must run)", not keys)
else:
    mid = lambda answers: sorted((a.impact for a in answers), key=LEVELS.index)[len(answers) // 2]  # noqa: E731
    print(f"  #9 review: {[(a.impact, a.confidence) for a in broken]} {broken[0].reason if broken else ''}")
    print(f"  #3 review: {[(a.impact, a.confidence) for a in plain]}")
    check("#9 review rates the impact major or severe", len(broken) == 3 and mid(broken) in ("major", "severe"))
    check("#3 review rates the impact none or minor", len(plain) == 3 and mid(plain) in ("none", "minor"))

# 5. lint and types
files = ["agents/code_impact.py", "agents/impact_review.py", "agents/analysis.py", "agents/risk_rules.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files, "tests/test_code_impact.py", "scripts/verify/T-088.py"],
                   cwd=ROOT, capture_output=True, text=True, timeout=120)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", *files], cwd=ROOT, capture_output=True, text=True, timeout=900)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print("\nRESULT:", "PASS" if not fails else f"FAIL ({len(fails)}): {fails}")
sys.exit(1 if fails else 0)

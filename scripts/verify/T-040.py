"""T-040 Test selection from the risk output (backend/test_selection.py), used by Run Now (backend/test_service.py).

Asserts:
  1. tests/test_test_selection.py on the real Fernway test content: High risk, no analysis and an unscored analysis run
     the whole library; Medium and Low run only the spec files (and the collection) that share a word with the
     changed modules, test areas or title, each with its reason; plurals and case meet. Run Now's execute() hands the
     runners only the selected spec files and says why in its steps (Medium: checkout only; High: all).
     Negatives: a spec that shares nothing is not run; common words ("test", "page", "update") select nothing; a change
     that matches nothing never silently skips tests (falls back to the whole library).
  2. The Run Now (T-046) unit tests still pass with selection in place.
  3. A worked example is printed for the log: which Fernway files a checkout change, a docs typo and a High-risk
     change run.
  4. ruff and mypy are clean on the new and changed files.
"""
import pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def unit(module: str, at_least: int) -> None:
    r = subprocess.run([py, "-m", "unittest", "-v", module], cwd=ROOT, capture_output=True, text=True, timeout=900)
    ran = re.search(r"Ran (\d+) tests", r.stderr or "")
    check(f"{module}: {ran.group(1) if ran else '?'} tests pass", r.returncode == 0 and ran is not None and int(ran.group(1)) >= at_least,
          (r.stderr or "")[-700:])


unit("tests.test_test_selection", 10)
unit("tests.test_run_now", 7)

from backend.test_selection import RiskInput, select  # noqa: E402

specs = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "staging/startup/tests/playwright").glob("*.spec.ts"))}
col = ("fernway.postman_collection.json", (ROOT / "staging/startup/tests/postman/fernway.postman_collection.json").read_text(encoding="utf-8"))
examples = {
    "Medium, src/checkout, 'Charge express shipping'": RiskInput(risk_label="Medium", modules_touched=["src/checkout"],
                                                                  test_areas=["shipping and tax at checkout"], title="Charge express shipping"),
    "Low, docs, 'Fix typo'": RiskInput(risk_label="Low", modules_touched=["docs"], title="Fix typo"),
    "High, src/auth": RiskInput(risk_label="High", modules_touched=["src/auth"], title="New login"),
}
modes = {}
for name, risk in examples.items():
    s = select(risk, specs, col)
    modes[name] = (s.mode.value, [c.name for c in s.choices if c.run])
    print(f"     {name}: {s.summary()}")
check("worked example: a checkout change runs checkout, not auth or catalog",
      modes["Medium, src/checkout, 'Charge express shipping'"][0] == "matched"
      and "checkout.spec.ts" in modes["Medium, src/checkout, 'Charge express shipping'"][1]
      and not {"auth.spec.ts", "catalog.spec.ts"} & set(modes["Medium, src/checkout, 'Charge express shipping'"][1]))
check("negative: a docs typo matches nothing, so everything runs (never silently skipped)",
      modes["Low, docs, 'Fix typo'"] == ("fallback", sorted(specs) + [col[0]]))
check("High risk runs the whole library", modes["High, src/auth"] == ("all", sorted(specs) + [col[0]]))

files = ["backend/test_selection.py", "backend/test_service.py", "tests/test_test_selection.py", "scripts/verify/T-040.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, r.stdout[-400:])
r = subprocess.run([py, "-m", "mypy", "backend/test_selection.py", "backend/test_service.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean", r.returncode == 0, r.stdout[-400:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)

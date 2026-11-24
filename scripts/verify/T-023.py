"""T-023 Parser for TypeScript Playwright specs and Postman collections (backend/validators.py).

Asserts:
  1. tests/test_validators.py: a good spec lists each test with its line and mode (skip/only); a missing
     '@playwright/test' import, a truncated file, child_process, no tests are errors; a collection v2.0/v2.1 lists its
     folders and requests, a bad schema, no name, no items, not JSON and an environment file are refused.
  2. The real test repo parses: every Playwright spec and the Postman collection of the Demo Shop (staging/tests, T-018)
     gives no errors and the tests and requests they really hold.
  3. Negatives: a .js spec name (TypeScript only), a spec with no import and an environment export are refused.
  4. tests/test_library.py: the parser guards the Test Library API, one bad file blocks the whole import.
"""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


r = subprocess.run([py, "-m", "unittest", "tests.test_validators", "tests.test_library"], cwd=ROOT, capture_output=True, text=True, timeout=600)
ran = re.search(r"Ran (\d+) tests", r.stderr or "")
check(f"parser and Test Library unit tests ({ran.group(1) if ran else 0} tests)", r.returncode == 0 and ran is not None and int(ran.group(1)) >= 45, (r.stderr or "")[-600:])

from backend.validators import invalid_name_reason, validate_collection, validate_spec  # noqa: E402

specs = sorted((ROOT / "staging/tests/playwright").glob("*.spec.ts"))
check("the Demo Shop has Playwright specs to parse", len(specs) >= 2, str(len(specs)))
total = 0
for spec in specs:
    res = validate_spec(spec.name, spec.read_text(encoding="utf-8"))
    total += len(res.get("tests", []))
    titles = re.findall(r"^\s*test(?:\.\w+)?\(\s*['\"`]", spec.read_text(encoding="utf-8"), re.M)
    check(f"{spec.name}: no errors, {len(res.get('tests', []))} test(s) found as written",
          not res.get("errors") and len(res.get("tests", [])) == len(titles) > 0, str(res.get("errors")))
print(f"     {total} tests in {len(specs)} specs")

col = ROOT / "staging/tests/postman/demo-shop.postman_collection.json"
res = validate_collection(col.name, col.read_text(encoding="utf-8"))
count = len(re.findall(r'"request"\s*:', col.read_text(encoding="utf-8")))
check(f"the Demo Shop collection: no errors, {len(res.get('requests', []))} request(s) as written",
      not res.get("errors") and len(res.get("requests", [])) == count > 0, str(res.get("errors")))

js = validate_spec("checkout.spec.js", (ROOT / "staging/tests/playwright" / specs[0].name).read_text(encoding="utf-8"))
check("negative: a .js spec is refused even with good content (TypeScript only)", "Only .spec.ts files are accepted" in js["errors"], str(js))
check("negative: an unsafe file name is refused", invalid_name_reason("../etc.spec.ts") is not None)
bad = validate_spec("bad.spec.ts", "test('a', () => { expect(1) })")
check("negative: a spec without the Playwright import is refused", any("Missing import" in e for e in bad.get("errors", [])), str(bad))
env = json.dumps({"id": "x", "name": "staging", "values": [{"key": "baseUrl", "value": "http://localhost"}], "_postman_variable_scope": "environment"})
check("negative: a Postman environment is refused as a collection", bool(validate_collection("env.json", env).get("errors")))

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)

"""Verification for T-002: Kiro project setup is intact."""
import json, os, re, subprocess, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, ".Kiro", "hooks"))
os.environ["KIRO_PROJECT_DIR"] = ROOT
import common as c  # noqa: E402  (needs the sys.path line above)

errors = []
def need(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: errors.append(msg)

for f in ["KIRO.md", "README.md", "CONTRIBUTING.md", ".kiro/settings.json", ".mcp.json",
          ".kiro/hooks/dependency_gate.py", ".kiro/hooks/tracking_guard.py", ".kiro/hooks/common.py",
          "scripts/verify/run.py", ".kiro/hooks/version_status.py", "docs/VERSIONS.md", ".kiro/commands/version.md", "docs/BACKLOG.md", "docs/STATUS.md", "docs/VERIFICATION.md",
          "docs/TESTING.md", "docs/CONTRIBUTIONS.md", "docs/DECISIONS.md", "docs/RISKS.md"]:
    need(os.path.exists(os.path.join(ROOT, f)), f"exists: {f}")
for f in os.listdir(os.path.join(ROOT, ".Kiro", "commands")):
    need(open(os.path.join(ROOT, ".Kiro", "commands", f)).read().startswith("---"), f"command has frontmatter: {f}")
for f in ["settings.json"]:
    json.load(open(os.path.join(ROOT, ".Kiro", f)))
json.load(open(os.path.join(ROOT, ".mcp.json")))
for m in re.findall(r"@(docs/[A-Za-z_]+\.md)", open(os.path.join(ROOT, "KIRO.md")).read()):
    need(os.path.exists(os.path.join(ROOT, m)), f"KIRO.md import resolves: {m}")
rows = c.load_backlog()
need(len(rows) > 50, f"backlog parsed ({len(rows)} tasks)")
missing = [(t, d) for t in rows for d in c.deps_of(t, rows) if d not in rows]
need(not missing, f"all dependencies exist {missing}")
r = subprocess.run([sys.executable, os.path.join(ROOT, ".Kiro", "hooks", "dependency_gate.py"), "--selftest"],
                   capture_output=True, text=True)
print(r.stdout)
need(r.returncode == 0, "dependency gate selftest passes")
r = subprocess.run([sys.executable, os.path.join(ROOT, ".Kiro", "hooks", "version_status.py"), "--selftest"],
                   capture_output=True, text=True)
print(r.stdout)
need(r.returncode == 0, "version tracking selftest passes (v1.0 banner, FYP-2 lock)")
need("FYP-1 IS COMPLETED" in open(os.path.join(ROOT, "KIRO.md")).read(), "KIRO.md contains the v1.0 announcement rule")
sys.exit(1 if errors else 0)

"""Code-impact evidence (T-088). Keyword rules judge words; this judges what the change does to the repository.

Each changed file is read before (base) and after (head) the change and compared, so only what this change caused counts:
- a file that parsed before and no longer does (Python, JSON, JavaScript through `node --check`, HTML tag balance)
- HTML ids and top-level functions, classes and variables the file defined before and not after, that code still uses
- a deleted file that other files still import or load (paths resolved, not matched by name)

Every finding cites the file and line that shows it, with secrets hidden. The lines that still use a removed name are
also handed to the model's impact review (agents/impact_review.py), so it judges the change with the code that depends
on it. When files could not be read, the result says so ("incomplete") instead of passing the change as safe.

How sure each kind is: a removed name still used in the same file, an id still looked up by script, a file that stops
parsing and a deleted file still imported are High. A removed name used only in another file is Medium, because two
files can use the same name for different things."""
import ast
import json
import os
import posixpath
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from urllib.parse import quote

import httpx

from .github_client import API, _headers
from .redact import hide_secrets

JS = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte")
CODE = (".py",) + JS
MARKUP = (".html", ".htm")
STYLE = (".css", ".scss")
TEXT = CODE + MARKUP + STYLE + (".json",)
MAX_READ = 60          # other repository files read to look for uses, nearest folders first
MAX_CHANGED = 30       # changed files compared before and after
MAX_NODE = 20          # JavaScript files parsed with node per pull request
MAX_BYTES = 200_000
DATA_TAG = "pull_request_data"  # same tag as agents.analysis; repo text must not be able to close it
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr", "!doctype"}
# Elements whose end tag HTML lets you leave out, so a missing one is not a break
OPTIONAL_END = {"p", "li", "dt", "dd", "tr", "td", "th", "thead", "tbody", "tfoot", "option", "optgroup", "colgroup",
                "caption", "rt", "rp", "html", "head", "body"}


def enabled() -> bool:
    """AGENT_IMPACT_CHECK=0 turns the extra GitHub reads off. Unset, it follows AGENT_CI_CHECK, which tests and older
    verify scripts already set to 0 so they never call GitHub."""
    return (os.getenv("AGENT_IMPACT_CHECK") or os.getenv("AGENT_CI_CHECK") or "1") != "0"


def cite(path: str, line_no: int, line: str) -> str:
    """path:line: text, with secrets hidden and the prompt's data tag removed, because it goes to an outside model."""
    text = hide_secrets(line.strip()[:120])[0].replace(f"<{DATA_TAG}>", "").replace(f"</{DATA_TAG}>", "")
    return f"{path}:{line_no}: {text}"


# ---------- does it parse ----------

class _Balance(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.stray: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if tag in self.stack:
            while self.stack and self.stack[-1] != tag:   # elements left open inside this one
                left = self.stack.pop()
                if left not in OPTIONAL_END:
                    self.stray.append(left)
            self.stack.pop()
        elif tag not in OPTIONAL_END:
            self.stray.append(f"/{tag}")


def html_problems(text: str) -> list[str]:
    """Elements never closed, and end tags with no start tag (shown as /tag)."""
    p = _Balance()
    p.feed(text)
    p.close()
    return p.stray + [t for t in p.stack if t not in OPTIONAL_END]


def _node_check(path: str, text: str) -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    # A bare environment, as for the Playwright runner (D-018): the file is untrusted and needs none of the server's settings
    env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP")}
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "check" + os.path.splitext(path)[1])
        with open(f, "w", encoding="utf-8") as out:
            out.write(text)
        try:  # --check only parses the file, it never runs it
            r = subprocess.run([node, "--check", f], capture_output=True, encoding="utf-8", errors="replace",
                               timeout=20, env=env, cwd=d)
        except (OSError, subprocess.TimeoutExpired):
            return None
    if r.returncode == 0:
        return ""
    lines = (r.stderr or "").splitlines()
    err = next((ln for ln in lines if "Error" in ln), "syntax error")
    line = re.search(r":(\d+)\s*$", lines[0]) if lines else None
    return f"{err.strip()}" + (f" (line {line.group(1)})" if line else "")


def parse_error(path: str, text: str, node: bool = True) -> str | None:
    """'' when the file parses, the error when it does not, None when this file type cannot be checked."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".py":
            ast.parse(text)
            return ""
        if ext == ".json":
            json.loads(text)
            return ""
    except SyntaxError as e:
        return f"SyntaxError: {e.msg} (line {e.lineno})"
    except ValueError as e:
        return f"invalid JSON: {e}"
    if ext in (".js", ".mjs", ".cjs"):
        return _node_check(path, text) if node else None
    if ext in MARKUP:
        bad = html_problems(text)
        return "" if not bad else "not closed or not opened: " + ", ".join(f"<{t}>" for t in bad[:6])
    return None


# ---------- names a file defines, and who still uses them ----------

_ID = re.compile(r"""\bid\s*=\s*["']([A-Za-z][\w-]{2,})["']""")
# Top-level only (no indentation): a variable inside a function cannot be used from anywhere else
_JS_DEF = re.compile(r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function\*?\s+|class\s+|(?:const|let|var)\s+)"
                     r"([A-Za-z_$][\w$]{2,})", re.M)
_PY_DEF = re.compile(r"^(?:async\s+def|def|class)\s+([A-Za-z_]\w{2,})", re.M)
_STRING = re.compile(r"""'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*\"""")
_JS_COMMENT = re.compile(r"//.*$|/\*.*?\*/")
_PY_COMMENT = re.compile(r"#.*$")


def family(path: str) -> str:
    """Which code can see which names: Python with Python, JavaScript-like files and HTML with each other."""
    p = path.lower()
    return "py" if p.endswith(".py") else "js" if p.endswith(JS + MARKUP) else "other"


def defined(path: str, text: str) -> dict[str, str]:
    """name -> kind ("id" or "code")."""
    ext = os.path.splitext(path)[1].lower()
    out: dict[str, str] = {}
    if ext in MARKUP:
        out.update({n: "id" for n in _ID.findall(text)})
        for script in re.findall(r"<script[^>]*>(.*?)</script>", text, re.S | re.I):
            out.update({n: "code" for n in _JS_DEF.findall(script)})
    elif ext == ".py":
        out.update({n: "code" for n in _PY_DEF.findall(text)})
    elif ext in JS:
        out.update({n: "code" for n in _JS_DEF.findall(text)})
    return out


def _code_only(path: str, line: str) -> str:
    """The line without strings and comments: a name there is text, not a use."""
    line = _STRING.sub("''", line)
    return _PY_COMMENT.sub("", line) if path.lower().endswith(".py") else _JS_COMMENT.sub("", line)


def uses(name: str, kind: str, path: str, text: str) -> list[tuple[int, str]]:
    """(line number, line) of each use of a removed name in a file at head.
    An id counts when it is looked up as an id: '#name' in a selector, style or link, or name passed to a function
    whose name ends in Id (getElementById, byId). A code name counts outside strings and comments, in the same family."""
    n = re.escape(name)
    if kind == "id":
        pat = re.compile(rf"""#{n}(?![\w-])|[\w$]*Id\s*\(\s*(["'`]){n}\1""")
        return [(i, ln) for i, ln in enumerate(text.splitlines(), 1) if pat.search(ln)]
    pat = re.compile(rf"(?<![\w$.]){n}(?![\w$])")
    if path.lower().endswith(MARKUP):  # only the script parts of a page can call code
        return [(i, ln) for i, ln in enumerate(text.splitlines(), 1)
                if "<" not in ln and pat.search(_code_only(path, ln))] if "<script" in text else []
    return [(i, ln) for i, ln in enumerate(text.splitlines(), 1) if pat.search(_code_only(path, ln))]


# ---------- what a file imports or loads ----------

_JS_SPEC = re.compile(r"""(?:\bfrom\s+|\bimport\s*\(?\s*|\brequire\s*\(\s*)["']([^"']+)["']""")
_HTML_SPEC = re.compile(r"""\b(?:src|href)\s*=\s*["']([^"'#?]+)""", re.I)
_PY_SPEC = re.compile(r"^\s*(?:from\s+(\.*[\w.]*)\s+import|import\s+([\w.]+))", re.M)


def _strip_ext(p: str) -> str:
    root, ext = posixpath.splitext(p)
    return root if ext else p


def points_to(path: str, text: str, deleted: str) -> list[tuple[int, str]]:
    """Lines of `path` that import or load the deleted file, resolved from where `path` is (no package names)."""
    here = posixpath.dirname(path)
    want = {_strip_ext(deleted)}
    if posixpath.basename(_strip_ext(deleted)) in ("index", "__init__"):
        want.add(posixpath.dirname(deleted))
    hits = []
    for i, ln in enumerate(text.splitlines(), 1):
        specs: list[str] = []
        if path.lower().endswith(JS + MARKUP):
            specs += [s for s in _JS_SPEC.findall(ln) if s.startswith(".")]
            if path.lower().endswith(MARKUP):
                specs += [s for s in _HTML_SPEC.findall(ln) if "://" not in s and not s.startswith("//")]
            targets = [posixpath.normpath(s.lstrip("/") if s.startswith("/") else posixpath.join(here, s)) for s in specs]
        elif path.lower().endswith(".py"):
            targets = []
            for rel, absolute in _PY_SPEC.findall(ln):
                mod = rel or absolute
                dots = len(mod) - len(mod.lstrip("."))
                base = here
                for _ in range(max(dots - 1, 0)):
                    base = posixpath.dirname(base)
                parts = mod.lstrip(".").replace(".", "/")
                targets.append(posixpath.normpath(posixpath.join(base, parts)) if dots else parts)
        else:
            continue
        if any(_strip_ext(t) in want for t in targets):
            hits.append((i, ln))
    return hits


# ---------- reading the repository ----------

def _read(c: httpx.Client, repo: str, path: str, ref: str) -> str | None:
    """The file's text, '' when it does not exist at that commit, None when it could not be read or is too big."""
    with c.stream("GET", f"{API}/repos/{repo}/contents/{quote(path, safe='/')}", params={"ref": ref},
                  headers={"Accept": "application/vnd.github.raw"}) as r:
        if r.status_code == 404:
            return ""
        if r.status_code != 200:
            return None
        body = b""
        for chunk in r.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:  # stop downloading, do not read the rest
                return None
        return body.decode("utf-8", errors="replace")


def _nearness(path: str, changed: list[str]) -> int:
    """How many leading folders the file shares with the closest changed file (more = searched first)."""
    parts = path.split("/")[:-1]
    best = 0
    for c in changed:
        other = c.split("/")[:-1]
        n = 0
        while n < min(len(parts), len(other)) and parts[n] == other[n]:
            n += 1
        best = max(best, n)
    return best


def scan(repo: str, base_sha: str, head_sha: str, files: list[dict], token: str | None) -> dict:
    """Reads what it needs from GitHub and returns analyse()'s result."""
    gaps: list[str] = []
    before: dict[str, str] = {}
    after: dict[str, str] = {}
    changed = [f for f in files if f["filename"].lower().endswith(TEXT)]
    if len(changed) > MAX_CHANGED:
        gaps.append(f"only {MAX_CHANGED} of {len(changed)} changed files were compared")
    with httpx.Client(headers=_headers(token), timeout=20) as c:
        tree = c.get(f"{API}/repos/{repo}/git/trees/{head_sha}", params={"recursive": "1"})
        tree.raise_for_status()
        blobs = {t["path"]: t.get("size") or 0 for t in tree.json().get("tree", []) if t.get("type") == "blob"}
        if tree.json().get("truncated"):
            gaps.append("the repository is too big to list in full")
        for f in changed[:MAX_CHANGED]:
            path, old = f["filename"], f.get("previous_filename") or f["filename"]
            if f.get("status") != "added":
                text = _read(c, repo, old, base_sha)
                if text is None:
                    gaps.append(f"{old} could not be read before the change")
                else:
                    before[old] = text
            if f.get("status") != "removed":
                text = _read(c, repo, path, head_sha)
                if text is None:
                    gaps.append(f"{path} could not be read after the change")
                else:
                    after[path] = text
        names = [f["filename"] for f in changed]
        others = [p for p, size in blobs.items() if p.lower().endswith(TEXT) and p not in after and size <= MAX_BYTES]
        others.sort(key=lambda p: -_nearness(p, names))
        if len(others) > MAX_READ:
            gaps.append(f"only the {MAX_READ} nearest of {len(others)} other files were searched for uses of removed names")
        for p in others[:MAX_READ]:
            text = _read(c, repo, p, head_sha)
            if text is None:
                gaps.append(f"{p} could not be read")
            else:
                after[p] = text
    return analyse(files, before, after, gaps)


def analyse(files: list[dict], before: dict[str, str], after: dict[str, str], gaps: list[str]) -> dict:
    """Pure part, testable without GitHub. before: changed files at base. after: changed and other files at head.
    Returns {"findings": [(minimum label, reason)], "related": [lines that use removed names], "incomplete": str|None}."""
    findings: list[tuple[str, str]] = []
    related: list[str] = []
    defined_after: set[tuple[str, str, str]] = set()  # (name, kind, family): a JS variable search is not the id "search"
    for p, t in after.items():
        defined_after |= {(n, k, family(p)) for n, k in defined(p, t).items()}
    node_checks = 0

    for f in files:
        path, old, status = f["filename"], f.get("previous_filename") or f["filename"], f.get("status")
        # 1. a file that parsed before and does not now
        if status != "removed" and path in after:
            is_js = path.lower().endswith((".js", ".mjs", ".cjs"))
            node = node_checks < MAX_NODE
            node_checks += 2 if is_js else 0
            err = parse_error(path, after[path], node)
            was = parse_error(old, before[old], node) if old in before else ""
            if err and was == "":
                findings.append(("High", f"{path} no longer parses: {hide_secrets(err[:120])[0]}"))
        # 2. names removed from this file that code still uses
        if old in before:
            fam = family(old)
            gone = {n: k for n, k in defined(old, before[old]).items() if (n, k, fam) not in defined_after}
            for name, kind in sorted(gone.items()):
                hits = [(p, i, ln) for p, t in after.items()
                        if kind == "id" or family(p) == fam
                        for i, ln in uses(name, kind, p, t)]
                if not hits:
                    continue
                same = [h for h in hits if h[0] == path]
                scripted = [h for h in hits if h[0].lower().endswith(CODE)]  # a dead link (#cart) alone is Medium
                label = "High" if (kind == "code" and same) or (kind == "id" and scripted) else "Medium"
                p, i, ln = (same or scripted or hits)[0]
                what = f'id "{name}"' if kind == "id" else f"`{name}`"
                findings.append((label, f"{what} was removed from {old} but {cite(p, i, ln)} still uses it"))
                related += [cite(p, i, ln) for p, i, ln in hits[:4]]
        # 3. a deleted file that is still imported or loaded
        if status == "removed":
            hits = [(p, i, ln) for p, t in after.items() for i, ln in points_to(p, t, old)]
            if hits:
                p, i, ln = hits[0]
                findings.append(("High", f"{old} was deleted but {cite(p, i, ln)} still points to it"))
                related += [cite(p, i, ln) for p, i, ln in hits[:4]]
    incomplete = "; ".join(gaps[:3]) + (f" (and {len(gaps) - 3} more)" if len(gaps) > 3 else "") if gaps else None
    return {"findings": findings[:8], "related": related[:20], "incomplete": incomplete}

"""T-052 Risk rules: the gaps found in the T-037 label review.

Asserts:
  1. tests/test_risk_words.py: password hashing and cross-site settings score High, container files Medium, keywords
     ending in "s" match (also from HIGH_RISK_KEYWORDS and MEDIUM_RISK_KEYWORDS).
     Negative: look-alikes (a checksum, a hash map, "correlation", docs and tests) stay Low.
  2. The existing rule, code-impact and agent tests still pass, and the T-037 eval has only its one documented miss.
  3. ruff and mypy are clean on the changed files.
"""
import _verify_common as v

v.unit("tests.test_risk_words", at_least=5)
v.unit("tests.test_risk_rules", "tests.test_risk_eval", "tests.test_code_impact", "tests.test_agents_real", at_least=30,
       label="existing rule, eval and agent tests still pass")
v.lint(["agents/risk_rules.py", "tests/test_risk_words.py", "tests/test_risk_eval.py", "scripts/verify/T-052.py"],
       ["agents/risk_rules.py"])
v.done()

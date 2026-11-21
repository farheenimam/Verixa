"""Hides secrets in pull request text before it is sent to a model provider.

Only the text for the model is changed. The rules still read the real diff, so the risk label is not affected.
This finds known key formats and values assigned to names like password or api_key. It cannot recognise a secret
with no known format and no telling name, so it reduces the risk of a leak but does not remove it.
"""
import re

from .trace import SECRET_RE

HIDDEN = "[HIDDEN SECRET]"
HIDDEN_PERSONAL = "[HIDDEN PERSONAL DATA]"
# Patterns are written so they cannot backtrack across a long run (minified code, base64, 1 MB logs): a name or address
# starts only where its run starts (lookbehind) and runs are taken whole (possessive ++). T-070 review: the old forms
# took seconds on 4 KB of "a.a.a.".
_NAME = (r"(?<![\w.-])(?=[\w.-]*?(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
         r"credential|session[_-]?id|sessionid))[\w.-]++[\"']?")
_FREE = r"(?![$<{])"  # not a template or placeholder: ${PASSWORD}, <token>, {{key}}

# Each pattern's value is its last group when it has one, so the name around the value stays readable for the model.
_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"),
    SECRET_RE,
    re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}"),                # a JSON web token
    re.compile(r"\bxox[abprs]-[\w-]{10,}"),                             # Slack
    re.compile(r"\b[sr]k_(?:live|test)_\w{8,}"),                        # Stripe
    # T-070: GitLab, npm, Google OAuth access, Atlassian API, Hugging Face tokens
    re.compile(r"\bglpat-[\w-]{20,}|\bnpm_[A-Za-z0-9]{36}\b|\bya29\.[\w-]{20,}|\bATATT[\w=-]{20,}|\bhf_[A-Za-z0-9]{30,}"),
    # Authorization: Basic / Token / Digest / ApiKey <value> (Bearer is in SECRET_RE)
    re.compile(r"(?i)\bauthorization[\"']?\s*[:=]\s*[\"']?(?:Basic|Token|Digest|ApiKey|Key)\s+([^\s\"',]{8,})"),
    # Cookie: sid=...; only real name=value pairs with a digit, not cookie: 'theme=dark' or `session=${sid}`
    re.compile(rf"(?i)\b(?:set-)?cookie[\"']?\s*:\s*[\"'`]?([^\"'`\r\n=;\s]++={_FREE}(?=[^\"'`\r\n;]*\d)[^\"'`\r\n]{{8,}})"),
    # a secret in a web address (?access_token=..., &sig=...): 12+ characters with a digit, not ?key=${{id}} or ?code=200
    re.compile(rf"(?i)[?&](?:access_token|refresh_token|id_token|token|api_?key|key|sig|signature|session(?:_?id)?|sid|"
               rf"password|code)=({_FREE}(?=[^&#\s\"'<>`]*\d)[^&#\s\"'<>`]{{12,}}+)"),
    re.compile(r"(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*+://[^\s:/@\"']++:([^\s/@\"']+)@"),   # the password in user:password@host
    re.compile(rf"(?i){_NAME}\s*(?::|=|=>)\s*[\"'`]({_FREE}[^\"'`\s]{{6,}}+)[\"'`]"),  # password = "abc123", not "${{PASSWORD}}"
    re.compile(rf"(?i){_NAME}\s*(?::|=)\s*((?=[A-Za-z0-9_+/=-]*\d)[A-Za-z0-9_+/=-]{{12,}}+)(?![\w(.])"),  # API_KEY=abc123, not token = getToken()
    re.compile(r"(?i)(?<![\w.-])(?:password|pwd)\s*=\s*([^;\s\"']{4,}+)(?=;)"),  # Server=db;User Id=sa;Password=Hunter2!x;
]


def hide_secrets(text: str | None) -> tuple[str, int]:
    """Returns the text with each secret replaced, and how many were found."""
    text, found = text or "", 0

    def hide(match: re.Match) -> str:
        nonlocal found
        found += 1
        if not match.re.groups:
            return HIDDEN
        whole, start = match.group(0), match.start(match.re.groups) - match.start(0)
        return whole[:start] + HIDDEN + whole[start + len(match.group(match.re.groups)):]

    for pattern in _PATTERNS:
        text = pattern.sub(hide, text)
    return text, found


_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]++@(?:[A-Za-z0-9-]++\.)++[A-Za-z]{2,}+\b")
# shortcut: only international numbers written with a leading +; local formats look like ids and dates, add per country if needed
# a space, bracket or dash after a country code (no leading 0), or 10-15 digits in one run: "+2026-11-21" and
# "+0.25 0.50" on diff lines are not phones
_PHONE = re.compile(r"(?<![\w+])\+(?:[1-9]\d{0,2}[\s(-][\d\s().-]{6,}\d|[1-9]\d{9,14})(?!\w)")


def hide_personal(text: str | None) -> tuple[str, int]:
    """T-070: email addresses and phone numbers, which a model or a ticket does not need. Kept apart from hide_secrets,
    whose count is a risk factor (an email in a pull request is not a leaked key)."""
    text, found = text or "", 0

    def hide(match: re.Match) -> str:
        nonlocal found
        found += 1
        return HIDDEN_PERSONAL

    for pattern in (_EMAIL, _PHONE):
        text = pattern.sub(hide, text)
    return text, found


def redact(text: str | None) -> tuple[str, int]:
    """For anything sent to a model provider or put in a ticket: secrets and personal data hidden. Counts the secrets."""
    clean, found = hide_secrets(text)
    return hide_personal(clean)[0], found

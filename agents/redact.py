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
    re.compile(rf"(?i)\b(?:set-)?cookie[\"']?\s*:\s*[\"'`]?([^\"'`\r\n=;\s]++={_FREE}(?=[^\"'`\r\n;]{{0,512}}\d)[^\"'`\r\n]{{8,}})"),
    # a secret in a web address (?access_token=..., &sig=...): 12+ characters with a digit, not ?key=${{id}} or ?code=200
    re.compile(rf"(?i)[?&](?:access_token|refresh_token|id_token|token|api_?key|key|sig|signature|session(?:_?id)?|sid|"
               rf"password|code)=({_FREE}(?=[^?&#=\s\"'<>`]{{0,512}}\d)[^&#\s\"'<>`]{{12,512}}+)"),
    # T-076: webhook addresses are secrets on their own
    re.compile(r"(?i)\bhooks\.slack\.com/(?:services|workflows|triggers)/[\w/-]{20,}+"),
    re.compile(r"(?i)\bdiscord(?:app)?\.com/api/webhooks/\d++/([\w-]{20,}+)"),
    re.compile(r"(?i)\b(?:outlook\.office(?:365)?\.com/webhook|(?<![\w-])[\w-]++\.webhook\.office\.com/webhookb2)/[\w@/-]{20,}+"),
    # T-076: passwords on a command line: --password=x, --password x, mysql -px
    re.compile(rf"(?i)(?<![\w-])--(?:password|passwd|pass|passphrase|token|api-key|secret)(?:=| +)[\"'`]?{_FREE}([^\s\"'`]{{4,}}+)"),
    re.compile(r"(?i)\bmysql(?:dump|admin)?\b[^\r\n]{0,80}?\s-p[\"'`]?(?![\s-])([^\s\"'`]{4,}+)"),
]
# the password in user:password@host, up to the last @ before the host (T-076: a password may hold an @); bounded,
# so a long run of @ cannot make it backtrack far
# last, so the other patterns do not scan the placeholders it writes (a log of many URLs with passwords)
_URL_PASSWORD = re.compile(r"(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*+://[^\s:/@\"']++:([^\s/\"']{1,200}?)@(?=[^\s/@\"']*(?:[/\s\"'?#]|$))")
# T-076: these need a name such as password or token, so they run only when one of those words is in the text (the
# lookahead at every word start is the costliest part of redaction on a long log)
_KEYWORDS = re.compile(r"(?i)pass|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|credential|session")
_NAMED = [
    # T-076: a whole config line (YAML, .env, ini) giving a password with a digit, unquoted: "  password: hunter2pass";
    # the whole-line anchor keeps code (password = getPassword(1)) out
    re.compile(r"(?im)^[ \t]*+(?:(?:export|set)[ \t]++|-[ \t]++)?[\w.-]{0,40}?"  # names bounded:
               r"(?:password|passwd|pwd|passphrase)[\w.-]{0,40}+(?<!hash)(?<!len)(?<!length)"  # no rescan of a long line
               r"[ \t]*+[:=][ \t]*+((?![/~])(?=[^\s#\"'`]*\d)[^\s#\"'`(){}<>$]{6,}+)[ \t]*+(?:#[^\r\n]*+)?\r?$"),
    re.compile(rf"(?i){_NAME}\s*(?::|=|=>)\s*[\"'`]({_FREE}[^\"'`\s]{{6,}}+)[\"'`]"),  # password = "abc123", not "${{PASSWORD}}"
    re.compile(rf"(?i){_NAME}\s*(?::|=)\s*((?![/~])(?=[A-Za-z0-9_+/-]{{0,512}}\d)[A-Za-z0-9_+/=-]{{12,512}}+)(?![\w(.])"),  # API_KEY=abc123, not token = getToken()
    # Server=db;User Id=sa;Password=Hunter2!x; (T-076: not password = getPassword(1); in code)
    re.compile(r"(?i)(?<![\w.-])(?:password|pwd)\s*=\s*([^;\s\"'()]{4,}+)(?=;)"),
]


_INVISIBLE = re.compile("[\u200b-\u200d\u2060\ufeff\u00ad]")  # zero-width and soft-hyphen characters
_JSON_ESCAPE = re.compile(r"\\u00(2[dDeE]|3\d|4[1-9a-fA-F]|5[0-9aAfF]|6[1-9a-fA-F]|7[0-9aAeE])")  # \u002d -> "-", only key characters
_URL_ESCAPE = re.compile(r"%(2[dDeE]|5[fF]|7[eE])")          # %5F -> "_": the characters keys are made of


def _plain(text: str) -> str:
    """T-076: undo the tricks that split or disguise a key without changing what it is (a zero-width space inside it,
    a JSON or URL escape of one of its characters). The model sees the plain text, which reads the same."""
    text = _INVISIBLE.sub("", text)
    text = _JSON_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), text)
    return _URL_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), text)


def hide_secrets(text: str | None) -> tuple[str, int]:
    """Returns the text with each secret replaced, and how many were found."""
    text, found = _plain(text or ""), 0

    def hide(match: re.Match) -> str:
        nonlocal found
        found += 1
        if not match.re.groups:
            return HIDDEN
        whole, start = match.group(0), match.start(match.re.groups) - match.start(0)
        return whole[:start] + HIDDEN + whole[start + len(match.group(match.re.groups)):]

    for pattern in _PATTERNS + (_NAMED if _KEYWORDS.search(text) else []) + [_URL_PASSWORD]:
        text = pattern.sub(hide, text)
    return text, found


_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]++@(?:[A-Za-z0-9-]++\.)++[A-Za-z]{2,}+\b")
# shortcut: only international numbers written with a leading +; local formats look like ids and dates, add per country if needed
# a space, bracket or dash after a country code (no leading 0), or 10-15 digits in one run: "+2026-11-21" and
# "+0.25 0.50" on diff lines are not phones
_PHONE = re.compile(r"(?<![\w+])\+(?:[1-9]\d{0,2}[\s(-][\d\s().-]{6,}\d|[1-9]\d{9,14})(?!\w)")
# T-076: a payment card: Visa, Mastercard, Amex, Discover first digits, 13-19 digits in groups or one run (Luhn checked)
_CARD = re.compile(r"(?<![\d-])(?:4|5[1-5]|2[2-7]|3[47]|6011|65)(?:[ -]?\d){11,17}(?![\d-])")


def hide_personal(text: str | None) -> tuple[str, int]:
    """T-070: email addresses and phone numbers, which a model or a ticket does not need. Kept apart from hide_secrets,
    whose count is a risk factor (an email in a pull request is not a leaked key)."""
    text, found = text or "", 0

    def hide(match: re.Match) -> str:
        nonlocal found
        found += 1
        return HIDDEN_PERSONAL

    text = _INVISIBLE.sub("", text)  # when called on its own, as redact's hide_secrets already does
    for pattern in (_EMAIL, _PHONE):
        text = pattern.sub(hide, text)

    def card(match: re.Match) -> str:  # only a number that is a card: a card's first digits and a valid Luhn sum
        digits = re.sub(r"\D", "", match.group(0))
        total = sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(map(int, reversed(digits))))
        return hide(match) if total % 10 == 0 else match.group(0)

    return _CARD.sub(card, text), found


def redact(text: str | None) -> tuple[str, int]:
    """For anything sent to a model provider or put in a ticket: secrets and personal data hidden. Counts the secrets."""
    clean, found = hide_secrets(text)
    return hide_personal(clean)[0], found

"""Secret handling for anything that may reach a model or a log (plan §7)."""

import re
from pathlib import PurePosixPath

# Files that are never read into model context.
_SECRET_FILE_PATTERNS = (
    re.compile(r"^\.env(\..*)?$"),
    re.compile(r"^.*\.(pem|key|p12|pfx|keystore|jks)$"),
    re.compile(r"^id_(rsa|dsa|ecdsa|ed25519)(\.pub)?$"),
    re.compile(r"^\.(npmrc|pypirc|netrc)$"),
    re.compile(r"^credentials(\.json)?$"),
)

_SECRET_VALUE_PATTERNS = (
    # Provider-style keys.
    re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{30,})\b"),
    re.compile(r"\b(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
)

# key = value / key: value assignments whose key looks secret.
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:api[_-]?key|secret|token|password|passwd)[A-Z0-9_]*)"
    r"(\s*[:=]\s*)([\"']?)([^\s\"']{6,})\3"
)

# The rules below only decide what a scan reports; `redact` masks every assignment above.

# In source code only a quoted literal can be a secret (`apiKey = process.env.KEY` is not one):
# assigned to a secret-looking name, or the default when that name is not set.
_KEY = r"([A-Z0-9_]{0,50}(?:api[_-]?key|secret|token|password|passwd)[A-Z0-9_]{0,50})"
_LITERAL = r"\s*(?:<\w+>|(?:secret)?str(?:ing)?\()?([\"'`])([^\s\"'`]{6,})\2"
_SECRET_LITERALS = (
    re.compile(
        rf"(?i)\b{_KEY}[\"'\])]{{0,2}}"
        rf"(?:(?:\??\s*:\s*[\w.\[\]|<>? ]{{1,40}}?)?\s*:?=|\s*:){_LITERAL}"
    ),
    re.compile(
        rf"(?i)\b{_KEY}[\"'\])]*\s*(?:[:=]\s*[\w.$()\[\]\"']+\s*)?"
        rf"(?:\|\||\?\?|\?:|\bor\b){_LITERAL}"
    ),
    re.compile(
        rf"(?i)env(?:iron\.get|\.fetch)?\(\s*[\"']{_KEY}[\"']\s*,(?:\s*default\s*=)?{_LITERAL}"
    ),
)
# Strings and comments in source code hold text: a URL, a connection string, a disabled setting. A
# string may stay open at the end of the line.
_TEXT_IN_CODE = re.compile(
    r"\"((?:[^\"\\]|\\.)*)\"?|'((?:[^'\\]|\\.)*)'?|`((?:[^`\\]|\\.)*)`?|(?:#|//|/\*|<!--)(.*)"
)

# A private key counts with key material after its header, so the scan needs no footer and code that
# only names the header is not a key.
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:\\[nr]|[\s\"'`+,\\])*(?:Proc-Type|[A-Za-z0-9+/]{16,})"
)

# What a value refers to instead of holding it; the default in ${NAME:-default} is a value.
_SHELL_DEFAULT = re.compile(r"\$\{\w+:?-([^}]*)\}")
_REFERENCE = re.compile(r"[$#%]?\{[^}]*\}*|\$\(.*")
_NEXT_PARAMETER = re.compile(r"[;&]\w+=")
_PLACEHOLDER = re.compile(
    r"(?i)(?:^|[-_])your|example|placeholder|change[-_]?me|replace[-_]?me|x{4}|\.{3}"
    r"|^(?:test|fake|dummy|mock|sample)[a-z_-]*\d{0,4}$|^(?:my|test)?(?:pass(?:word|wd)?|secret)\d*$"
)
_NOT_A_SECRET = re.compile(
    r"(?i)^(?:"
    r"(?:npm:)?[\d.,_<>=~^!*|+-]*(?:(?:a|b|rc|alpha|beta|dev|post)[\d.]*)?"  # number, version pin
    r"|\#[0-9a-f]{3,8}"  # colour
    r"|\$\w+|<.*|(?:process\.env|import\.meta|os\.environ)\b.*"  # variable, tag, environment
    r"|(?:[a-z_][\w.]*)?[(\[].*|[a-z_]+(?:\.[a-z_]+)+"  # call, index, attribute
    r"|(?=.*/)(?:https?://[\w.:-]+)?(?:/?(?:v\d+|[a-z_.:-]*)(?=/|$))*"  # path or address
    r")$"
)
# A name that describes the secret (`tokenType`, `TOKEN_KEY = 'my_app_token'`), not the secret.
_LABEL = re.compile(
    r"(?i)(?:name|type|kind|url|path|file|label|header|method|(?:token|storage)_?key)$"
)

REDACTED = "[REDACTED]"

_SECRET_KINDS = (
    "a provider API key",
    "a GitHub token",
    "an AWS access key",
    "a private key",
)


def _looks_secret(key: str, value: str) -> bool:
    """Whether the value of a secret-looking assignment is a real-looking secret, and not a
    reference, a placeholder, a number or plain words like 'bearer', 'Required' or 'authToken'."""
    value = _NEXT_PARAMETER.split(_SHELL_DEFAULT.sub(r"\1", value))[0]
    value = _REFERENCE.sub("", value).lstrip("`").rstrip("`,;:)?!")
    if _PLACEHOLDER.search(value) or _NOT_A_SECRET.match(value):
        return False
    if re.search(r"\d|[^\w.:|/-]", value):
        return True
    words = re.split(r"[\W_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value).strip("-_.:|/ "))
    return max(map(len, words)) > 15 or (len(words) > 2 and not _LABEL.search(key))


def _has_assignment(text: str) -> bool:
    return any(_looks_secret(m[1], m[4]) for m in _SECRET_ASSIGNMENT.finditer(text))


def _has_literal(text: str) -> bool:
    if any(_looks_secret(m[1], m[3]) for p in _SECRET_LITERALS for m in p.finditer(text)):
        return True
    return any(_has_assignment(m[m.lastindex]) for m in _TEXT_IN_CODE.finditer(text) if m.lastindex)


def find_secrets(text: str, *, code: bool = False) -> list[str]:
    """What kinds of secret `text` appears to contain (never the secret itself). `code`: the text
    is source code, where an unquoted value is an expression."""
    patterns = (*_SECRET_VALUE_PATTERNS[:3], _PRIVATE_KEY)
    kinds = [
        kind
        for kind, pattern in zip(_SECRET_KINDS, patterns, strict=True)
        if any(not _PLACEHOLDER.search(m[0]) for m in pattern.finditer(text))
    ]
    if (_has_literal if code else _has_assignment)(text):
        kinds.append("a hard-coded secret value")
    return kinds


def is_secret_file(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return any(pattern.match(name) for pattern in _SECRET_FILE_PATTERNS)


def redact(text: str) -> str:
    for pattern in _SECRET_VALUE_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return _SECRET_ASSIGNMENT.sub(lambda m: f"{m[1]}{m[2]}{m[3]}{REDACTED}{m[3]}", text)

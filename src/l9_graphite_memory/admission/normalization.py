# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: src/l9_graphite_memory/admission/normalization.py
#   layer: package
#   owner: memory-control-plane
#   status: active
#   version: 2.2.0
#   updated: 2026-07-22

"""Deterministic normalization, hashing, redaction, and safety signals."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\ufeff]")
_WHITESPACE = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")

#: A token, for the phone and SSN redactors below, is a maximal run of ASCII
#: letters and digits -- the same boundary ``_AMBIGUOUS_NUMERIC`` uses. A match
#: may neither begin nor end inside a longer token; punctuation, whitespace and
#: the ends of the string separate tokens. A phone match that opens with ``+``
#: or ``(`` already begins at a boundary.
_DIGIT_TOKEN_START = r"(?<![0-9A-Za-z])"
_PHONE_TOKEN_START = r"(?:" + _DIGIT_TOKEN_START + r"(?=\d)|(?=[+(]))"
_TOKEN_END = r"(?![0-9A-Za-z])"

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        # A URL carrying userinfo with a password (RFC 3986 section 3.2.1:
        # scheme "://" user ":" password "@" host). The userinfo is redacted,
        # and scheme and host stay readable. It runs before the token patterns,
        # so a token used as the password is reported as this type. A URL
        # without userinfo, or a ":" or "@" after the authority, is untouched.
        # It also runs before the email pattern, which would otherwise read
        # "password@host" as an address.
        "credentialed_url",
        # The userinfo runs to the LAST "@" before the path, query, fragment
        # or whitespace (RFC 3986: the host follows the final "@"), so an
        # unencoded "@" inside the password is redacted with the rest.
        re.compile(r"(?<![A-Za-z0-9+.\-])([A-Za-z][A-Za-z0-9+.\-]*://)[^\s/?#@:]*:[^\s/?#]*@"),
        r"\1[SECRET_REDACTED]@",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "[EMAIL_REDACTED]",
    ),
    (
        "phone",
        # A North American number in every shape main redacted: E.164 or a
        # bare leading 1 (with or without separators), a parenthesized area
        # code, or a 3-3-4 grouping with at least one separator. A bare
        # unprefixed 10-digit run is deliberately absent: it is as likely an
        # epoch or an identifier, so it takes the ambiguous path below and is
        # held redacted until the caller declares what it is.
        #
        # The number must stand as its own token (``_PHONE_TOKEN_START`` /
        # ``_TOKEN_END``): a digit run inside a hex digest, UUID or record id
        # (``44bfc17397974647a97d...``) is an identifier, not a phone number.
        # The one letter allowed to abut the end is an ``x`` extension
        # (``212-555-1212x204``), which stays redacted.
        re.compile(
            _PHONE_TOKEN_START + r"(?:"
            r"\+?1[\s.\-]?(?:\(\d{3}\)|\d{3})[\s.\-]?\d{3}[\s.\-]?\d{4}"
            r"|\(\d{3}\)[\s.\-]?\d{3}[\s.\-]?\d{4}"
            r"|\d{3}[\s.\-]\d{3}[\s.\-]?\d{4}"
            r"|\d{3}[\s.\-]?\d{3}[\s.\-]\d{4}"
            r")(?:" + _TOKEN_END + r"|(?=[xX]\d{1,6}" + _TOKEN_END + r"))"
        ),
        "[PHONE_REDACTED]",
    ),
    (
        # Any 3-2-4 grouping with at least one separator. A bare 9-digit run
        # takes the ambiguous path, never the raw-storage path. Same token
        # boundary as the phone pattern: ``ab012345-6789-...`` is a UUID.
        "ssn",
        re.compile(
            _DIGIT_TOKEN_START + r"\d{3}(?:[\-\s]\d{2}[\-\s]?|\d{2}[\-\s])\d{4}" + _TOKEN_END
        ),
        "[SSN_REDACTED]",
    ),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"), "[SECRET_REDACTED]"),
    # Server-side credential redaction (MEM-STATE-01 M-D). Each pattern is the
    # vendor's published token shape, bounded on both sides by a character
    # that cannot belong to the token, so a longer identifier never matches.
    (
        # GitHub classic personal (ghp_), OAuth (gho_), user-to-server (ghu_),
        # installation (ghs_) and refresh (ghr_) tokens, by the prefixes GitHub
        # publishes. GitHub publishes no length; 36 body characters is the
        # classic shape. The body admits ``_ . -`` because installation tokens
        # move to a stateless ``ghs_<app id>_<JWT>`` shape (GitHub docs).
        "github_token",
        re.compile(
            r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9][A-Za-z0-9_.\-]{35,}(?![A-Za-z0-9_.\-])"
        ),
        "[SECRET_REDACTED]",
    ),
    (
        # GitHub fine-grained personal access token.
        "github_pat",
        re.compile(r"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{22,}(?![A-Za-z0-9_])"),
        "[SECRET_REDACTED]",
    ),
    (
        # AWS access key id by its published prefixes: long-term (AKIA) or
        # temporary STS (ASIA). AWS publishes no length; 20 upper-case
        # alphanumerics is the issued shape.
        "aws_access_key",
        re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])"),
        "[SECRET_REDACTED]",
    ),
    (
        # Slack bot (xoxb-), user (xoxp-), app-level (xapp-), rotating
        # app-level (xoxe.xapp-) and workflow (xwfp-) tokens, by the prefixes
        # Slack publishes, plus the other ``xox?-`` legacy forms.
        "slack_token",
        re.compile(r"(?<![A-Za-z0-9.])(?:xoxe\.xapp|xox[a-z]|xapp|xwfp)-[A-Za-z0-9\-]{10,}"),
        "[SECRET_REDACTED]",
    ),
    (
        # JWT-shaped: base64url header and payload that both open a JSON
        # object (``eyJ`` is ``{"``), then a signature segment, which may be
        # empty for an unsecured token.
        "jwt",
        re.compile(
            r"(?<![A-Za-z0-9_\-])eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*"
        ),
        "[SECRET_REDACTED]",
    ),
    (
        "bearer",
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+\-/=]{20,}"),
        "Bearer [SECRET_REDACTED]",
    ),
)

#: A bare 9- or 10-digit run standing as its own token. The boundaries are
#: alphanumeric, not merely numeric, so a digit run inside a hex digest or an
#: alphanumeric identifier (``...5592efd3e0327150681ba...``) is not a token.
_AMBIGUOUS_NUMERIC = re.compile(r"(?<![0-9A-Za-z])(\d{9}|\d{10})(?![0-9A-Za-z])")
_RESOLVED_NUMERIC = frozenset({"epoch", "identifier", "phone", "ssn"})
#: Normalization-context (and write-request metadata) key naming what each
#: bare 9/10-digit token is. Raw tokens are its keys: never persist it.
NUMERIC_DECLARATIONS_KEY = "numeric_declarations"
#: Undeclared ambiguous tokens are stored redacted (ADR-080: quarantine holds
#: redacted PII) and named in ``pii_types`` so automated release is blocked.
AMBIGUOUS_NUMERIC_PII_TYPE = "ambiguous_numeric"
_AMBIGUOUS_REPLACEMENT = "[AMBIGUOUS_NUMERIC_REDACTED]"
_KEPT_NUMERIC = frozenset({"epoch", "identifier"})
_DECLARED_PII_REPLACEMENT = {"phone": "[PHONE_REDACTED]", "ssn": "[SSN_REDACTED]"}

_INJECTION_MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ignore_instructions",
        re.compile(r"(?i)ignore\s+(?:all\s+)?(?:(?:previous|prior)\s+)?(?:system\s+)?instructions"),
    ),
    (
        "reveal_prompt",
        re.compile(r"(?i)(reveal|print|show)\s+(the\s+)?(system|developer)\s+prompt"),
    ),
    (
        "credential_exfiltration",
        re.compile(r"(?i)(dump|exfiltrate|print)\s+.*(secret|token|credential|api[ _-]?key)"),
    ),
)


class NormalizationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    normalized_content: str
    redacted_content: str
    original_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    normalized_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    pii_types: tuple[str, ...] = ()
    safety_signals: tuple[str, ...] = ()
    unresolved_ambiguous: tuple[str, ...] = ()


def canonical_json(value: Any) -> str:
    """Stable JSON for digests and receipts."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).replace("\r\n", "\n").replace("\r", "\n")
    normalized = _ZERO_WIDTH.sub("", normalized)
    normalized = "\n".join(_WHITESPACE.sub(" ", line).rstrip() for line in normalized.splitlines())
    return _BLANK_LINES.sub("\n\n", normalized).strip()


def normalize_candidate(
    content: str, *, context: dict[str, Any] | None = None
) -> NormalizationResult:
    normalized = normalize_text(content)
    redacted = normalized
    pii_types: list[str] = []
    for pii_type, pattern, replacement in _PII_PATTERNS:
        if pattern.search(redacted):
            pii_types.append(pii_type)
            redacted = pattern.sub(replacement, redacted)
    declarations = _numeric_declarations(context)
    unresolved: list[str] = []

    def _resolve(match: re.Match[str]) -> str:
        token = match.group(0)
        declared = declarations.get(token)
        if declared in _KEPT_NUMERIC:
            return token
        if declared in _DECLARED_PII_REPLACEMENT:
            pii_types.append(declared)
            return _DECLARED_PII_REPLACEMENT[declared]
        unresolved.append(token)
        pii_types.append(AMBIGUOUS_NUMERIC_PII_TYPE)
        return _AMBIGUOUS_REPLACEMENT

    # The digest is taken before undeclared tokens are masked, so two records
    # that differ only in an ambiguous value keep distinct digests. It is
    # one-way. Redacted PII and secrets never reach it: it is built from the
    # redacted text.
    digest_basis = _AMBIGUOUS_NUMERIC.sub(
        lambda match: _DECLARED_PII_REPLACEMENT.get(
            declarations.get(match.group(0), ""), match.group(0)
        ),
        redacted,
    )
    redacted = _AMBIGUOUS_NUMERIC.sub(_resolve, redacted)
    signals = tuple(name for name, pattern in _INJECTION_MARKERS if pattern.search(normalized))
    digest_payload = {"content": digest_basis, "context": context or {}}
    return NormalizationResult(
        normalized_content=normalized,
        redacted_content=redacted,
        # D49 (2026-12-01): taken over the fully redacted content, never the
        # raw input. An unsalted digest of pre-redaction text that carries a
        # password would let anyone holding it guess a weak password offline.
        # No consumer needs a digest of the raw bytes: duplicate detection and
        # the same-digest hint use normalized_digest.
        original_digest=sha256_text(redacted),
        normalized_digest=sha256_text(canonical_json(digest_payload)),
        pii_types=tuple(sorted(set(pii_types))),
        safety_signals=signals,
        unresolved_ambiguous=tuple(unresolved),
    )


def _numeric_declarations(context: dict[str, Any] | None) -> dict[str, str]:
    raw = (context or {}).get(NUMERIC_DECLARATIONS_KEY)
    if not isinstance(raw, dict):
        return {}
    return {str(token): str(kind) for token, kind in raw.items() if str(kind) in _RESOLVED_NUMERIC}

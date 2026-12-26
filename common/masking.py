r"""Mask secrets and e-mail addresses in a text that is about to leave the machine.

The JavaScript twin is ``js/common/masking.mjs`` (ADR 0020 D01): the same text and environment give
the same masked text and count, so every pattern spells its classes in ASCII, with no ``\w``,
``\b`` or ``\s``. Standard library only.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping

_MASK = "***"
_EMAIL = "***email***"
_MIN_VALUE = 8

_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD", re.IGNORECASE | re.ASCII)
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?\Z")

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:(?:(?!-----BEGIN )[\s\S])*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"
    r"|(?:\r?\n[A-Za-z0-9+/=]{16,})+)"
)
_AUTHORIZATION = re.compile(
    r"(Authorization[\"']?[ \t]*[:=][ \t]*[\"']?(?:Bearer|Basic)[ \t]+)[A-Za-z0-9._~+/=-]{8,}",
    re.IGNORECASE | re.ASCII,
)
_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|gl(?:pat|oas|dt|rt|ptt|cbt|ft|soat)-[A-Za-z0-9_-]{20,}"
    r"|(?:xox[abposr]|xapp)-[A-Za-z0-9-]{10,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])"
    r"|sk-(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{20,}"
    r"|eyJ[A-Za-z0-9_-]{5,}\.eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]+"
    r")"
)
_URL_CREDENTIALS = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)([^ \t\r\n\"'/?#:@]*):([^ \t\r\n\"'/?#]+)@")
_ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Za-z0-9_]*=)"
    r"(?:\"([^\"\r\n]+)\"|'([^'\r\n]+)'|([^ \t\r\n\"'`,;&|=>][^ \t\r\n\"'`,;&|]*))",
    re.IGNORECASE | re.ASCII,
)
_EMAIL_ADDRESS = re.compile(r"(?<![A-Za-z0-9._%+-])(?<!://)[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_TOP_LABEL = re.compile(r"[A-Za-z]{2,}\Z")
_SCP_PATH = re.compile(r":[^ \t\r\n]")
_REFERENCE = re.compile(r"[A-Za-z_]+(?:\.[A-Za-z_]+)*\Z")
_CODE_WORDS = frozenset({"none", "null", "nil", "true", "false", "undefined", "lambda"})


def _placeholder(value: str) -> bool:
    """Whether ``value`` stands for a secret rather than being one: ``$VAR``, ``{var}``, ``<...>`` or ``***``."""
    return value.startswith(("$", "{", "<", _MASK))


def _environment_values(environ: Mapping[str, str]) -> list[str]:
    """The secret values of ``environ`` worth hiding, longest first, then by code point."""
    values = {
        value
        for name, value in environ.items()
        if _SECRET_NAME.search(name)
        and len(value) >= _MIN_VALUE
        and not _NUMBER.match(value)
        and not os.path.exists(value)  # noqa: PTH110 - Path.exists raises on a value too long for a name
    }
    return sorted(values, key=lambda value: (-len(value), value))


def mask(text: str, environ: Mapping[str, str]) -> tuple[str, int]:
    """``text`` with its secrets as ``***`` and e-mails as ``***email***``, and how many were replaced.

    Secrets are the values of ``environ`` whose name says so, ``NAME=value`` assignments with such a
    name, private-key blocks, ``Authorization`` values, well-known token shapes and the credentials of
    a URL. Placeholders and scp-style ``git@host:path`` stay.
    """
    count = 0
    for value in _environment_values(environ):
        count += text.count(value)
        text = text.replace(value, _MASK)

    def hide(pattern: re.Pattern[str], replacement: Callable[[re.Match[str]], str]) -> None:
        nonlocal text, count

        def counted(match: re.Match[str]) -> str:
            nonlocal count
            result = replacement(match)
            count += result != match.group(0)
            return result

        text = pattern.sub(counted, text)

    hide(_PRIVATE_KEY, lambda _match: _MASK)
    hide(_AUTHORIZATION, lambda match: match.group(1) + _MASK)
    hide(_TOKEN, lambda _match: _MASK)
    hide(_URL_CREDENTIALS, _url)
    hide(_ASSIGNMENT, _assignment)
    hide(_EMAIL_ADDRESS, _email)
    return text, count


def _url(match: re.Match[str]) -> str:
    if _placeholder(match.group(3)):
        return match.group(0)
    return f"{match.group(1)}{_MASK}@"


def _assignment(match: re.Match[str]) -> str:
    name, double, single, bare = match.groups()
    if bare is None:
        value, quote = (double, '"') if double is not None else (single, "'")
        return match.group(0) if _placeholder(value) else f"{name}{quote}{_MASK}{quote}"
    value = bare.rstrip(")]}.")
    # An unquoted call, keyword or number is code (``max_tokens=4096``), and so is a bare name passed to a
    # parameter not written env-style (``key=len``, ``token=args.token``): ``PASSWORD=swordfish`` still counts.
    if not value or _placeholder(value) or "(" in value or value.lower() in _CODE_WORDS or _NUMBER.match(value):
        return match.group(0)
    if name != name.upper() and _REFERENCE.match(value):
        return match.group(0)
    return f"{name}{_MASK}{bare[len(value) :]}"


def _email(match: re.Match[str]) -> str:
    found = match.group(0)
    if not _TOP_LABEL.match(found.rsplit(".", 1)[1]) or _SCP_PATH.match(match.string, match.end()):
        return found
    return _EMAIL

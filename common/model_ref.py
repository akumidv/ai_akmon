#!/usr/bin/env python3
"""The one owner of the ``carrier:model@effort`` target grammar (A85, D-A85-VERIFY-SPLIT).

A target is spelled ``carrier[:model[@effort]]``. This module holds only the string grammar, as
two pure splits; resolving what a part means (an alias, the ``default`` token, whether a row takes
the effort) stays in ``tools/model_routing/routing.py``. It lives in ``common/`` so that both the
launch layer and ``bin/verify.py`` import it: verify imports no routing module, because it checks
what routing loads and a broken routing must give a finding, not a crash.

Stdlib-only and free of project imports, like the rest of ``common/``.
"""

from __future__ import annotations


def split_opinion_entry(entry: str) -> tuple[str, str | None]:
    """A ``carrier[:model]`` entry as ``(provider, model)``, split on the FIRST colon only.

    A model id may itself hold ``/`` and ``:`` (``anthropic/claude-sonnet-4``, ``qwen3:8b``), so the
    carrier is whatever precedes the first colon and everything after it is the model.
    """
    provider, _, model = entry.partition(":")
    return provider, model or None


def split_model_effort(text: str | None) -> tuple[str | None, str | None]:
    """A ``model[@effort]`` text as ``(model, effort)``, split at its LAST ``@`` (ADR-0024/D17).

    A model id that itself encodes the level (``acme/qwen3.8-27b-max``) stays one id, because akmon
    never parses a model name; no ``@`` means no effort. An empty side is ``None`` for the model and
    kept as ``""`` for the effort, which no row lists, so ``m@`` is refused rather than ignored.
    """
    if text is None:
        return None, None
    model, at, effort = text.rpartition("@")
    if not at:
        return text or None, None
    return model or None, effort

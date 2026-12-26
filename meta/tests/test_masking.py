"""The secret and e-mail mask (``common/masking.py``), twin of ``js/common/masking.test.mjs``.

The rows of each kind, positive and negative, are the table both implementations read:
``meta/conformance/units/masking.toml``. Secrets are assembled here, never written as credentials.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from common.masking import mask

_AKMON = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "hooks").is_dir() and (parent / "bin").is_dir()
)
_TABLE = tomllib.loads((_AKMON / "meta" / "conformance" / "units" / "masking.toml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", _TABLE["case"], ids=[case["id"] for case in _TABLE["case"]])
def test_the_shared_table(case):
    assert list(mask(*json.loads(case["args_json"]))) == json.loads(case["expected_json"])


def test_an_existing_path_is_not_a_secret_but_the_same_value_of_a_missing_file_is(tmp_path: Path):
    present = tmp_path / "key-file"
    present.write_text("x", encoding="utf-8")
    missing = str(tmp_path / "no-such-file")

    text = f"{present} {missing}"

    assert mask(text, {"A_KEY": str(present), "B_KEY": missing}) == (f"{present} ***", 1)

"""Synthetic regressions at the package export boundary."""
import json

import pytest

from test_generation import sample
from generator import ContractError, generate_package


OBJECT = {"mistake": "Example mistake", "correct": "Example fix", "severity": "medium"}
TEXT = "  合成文本\n第二行  "


def export(tmp_path, **fields):
    payload = sample()
    payload["concepts"] = [{"id": "sample-concept", "title": "Synthetic concept",
                            "one_liner": "Synthetic takeaway", "source_questions": ["q1"], **fields}]
    source = tmp_path / "input.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    out = generate_package(source, tmp_path / "package", profile_name="ruankao-xitixiangmu", fixture=True)
    assert json.loads(source.read_text(encoding="utf-8")) == payload
    return json.loads((out / "data/concepts.json").read_text(encoding="utf-8"))[0]


@pytest.mark.parametrize("value, expected", [
    ([TEXT], [{"mistake": TEXT}]),
    ([OBJECT, {"mistake": "Only a mistake"}], [OBJECT, {"mistake": "Only a mistake"}]),
    ([TEXT, OBJECT], [{"mistake": TEXT}, OBJECT]),
    ([], []),
])
def test_common_mistakes_export_preserves_values(tmp_path, value, expected):
    assert export(tmp_path, common_mistakes=value)["common_mistakes"] == expected


def test_common_mistakes_can_be_omitted(tmp_path):
    assert "common_mistakes" not in export(tmp_path)


@pytest.mark.parametrize("value, bad", [
    (None, None), (False, False), ("not a list", "not a list"), ({}, {}),
    ([3], 3), ([None], None), ([[]], []), ([""], ""), ([" \t"], " \t"),
    ([{"correct": "fix"}], {"correct": "fix"}),
    ([{"mistake": ""}], {"mistake": ""}),
    ([{"mistake": "  "}], {"mistake": "  "}),
    ([{"mistake": 3}], {"mistake": 3}),
    ([{"mistake": "m", "correct": []}], {"mistake": "m", "correct": []}),
    ([{"mistake": "m", "correction": "x"}], {"mistake": "m", "correction": "x"}),
    ([{"mistake": "m", "severity": []}], {"mistake": "m", "severity": []}),
    ([{"mistake": "m", "severity": "other"}], {"mistake": "m", "severity": "other"}),
])
def test_invalid_common_mistakes_abort_export(tmp_path, value, bad):
    with pytest.raises(ContractError, match=r"sample-concept.*common_mistakes") as error:
        export(tmp_path, common_mistakes=value)
    assert repr(bad) in str(error.value)
    assert not (tmp_path / "package").exists()

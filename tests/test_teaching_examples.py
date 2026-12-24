"""Check the worked examples against independent calculations, without a model."""
import json
from math import comb
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from teaching_review import review_teaching

EXAMPLES = json.loads((ROOT / "examples/teaching-examples.json").read_text(encoding="utf-8"))
CARDS = {c["id"]: c for c in EXAMPLES["concepts"]}


def questions(cid):
    return CARDS[cid]["cornell_note"]["pairs"]


def transfer(cid):
    return questions(cid)[CARDS[cid]["teaching_review"]["transfer_pair"] - 1]


def givens(pair):
    return [int(n) for n in re.findall(r"[0-9]+", pair["cue"])]


def test_examples_pass_review_without_claiming_real_sources():
    assert "合成示例" in EXAMPLES["description"]
    assert len(EXAMPLES["concepts"]) == len(CARDS) == 6
    report = review_teaching(EXAMPLES["concepts"], [], [], [])
    assert report["status"] == "passed", report["findings"]
    assert report["semantic_verification"] == "not_performed"
    for card in CARDS.values():
        assert card["teaching_review"]["evidence_reason"]
        for table in card["core_concept"]["comparisons"]:
            assert table["vs"] != card["title"]
            assert table["dimensions"]
            for row in table["dimensions"]:
                assert row["dimension"] and row["current"] and row["compared"]
                assert row["current"] != row["compared"]
        assert all(item["mistake"] != item["correct"] for item in card["common_mistakes"])


def test_channels_count_each_unordered_pair_once():
    base, _, restricted = questions("communication_channels")
    changed = transfer("communication_channels")
    channels, = givens(base)
    target, people = givens(changed)
    assert comb(people, 2) == channels < target < comb(people + 1, 2)
    assert f"{people} 人" in base["note"]
    assert f"{comb(people + 1, 2)} 条" in changed["note"]
    assert "没有整数解" in changed["note"]
    assert f"{givens(restricted)[0] - 1} 条" in restricted["note"]
    new_edges = comb(8, 2) - comb(6, 2)
    assert f"增加 {new_edges} 条" in CARDS["communication_channels"]["common_mistakes"][0]["correct"]


def test_reserve_transfer_preserves_total_budget():
    base, included, _ = questions("cost_baseline")
    work, contingency, management = givens(base)
    baseline = work + contingency
    total = baseline + management
    assert f"= {baseline} 万元" in base["note"]
    assert f"= {total} 万元" in base["note"]
    assert givens(included) == [baseline, contingency, management, total + contingency]
    assert f"仍为 {total} 万元" in included["note"]
    changed = transfer("cost_baseline")
    initial, reserve, approved = givens(changed)
    assert (initial, reserve) == (baseline, management)
    assert f"基准升至 {initial + approved} 万元" in changed["note"]
    assert f"储备降至 {reserve - approved} 万元" in changed["note"]
    assert f"仍为 {total} 万元" in changed["note"]
    assert "cost_baseline" in CARDS["earned_value"]["learning_relations"]["prerequisites"]


def test_payback_respects_timing_and_incomplete_horizon():
    base, _, shortfall = questions("static_payback")
    changed = transfer("static_payback")
    zero, investment, first, second, third = givens(base)
    assert zero == 0
    assert givens(changed) == [investment, first, second, third]
    gap = investment - first - second
    assert 0 < gap < third
    assert "年末" in base["cue"] and "回收期为 3 年" in base["note"]
    assert "均匀" in changed["cue"]
    assert f"回收期为 {2 + gap / third:g} 年" in changed["note"]
    remaining = gap - givens(shortfall)[-1]
    assert remaining > 0 and f"仍差 {remaining} 万元" in shortfall["note"]
    assert "未回收" in shortfall["note"]


def test_shared_successor_waits_for_both_branches():
    base, _, shortened = questions("critical_path")
    a, b, c, d = givens(base)
    finish = a + max(b, c) + d
    assert b > c and f"{finish} 天" in base["note"]
    assert f"推迟 {b - c} 天" in base["note"]
    changed = transfer("critical_path")
    assert givens(changed) == [a, c, b, d]
    assert f"第 {a + b} 天" in changed["note"]
    assert f"工期仍为 {finish} 天" in changed["note"]
    assert "A→B→D 和 A→C→D 同为关键路径" in changed["note"]
    assert givens(shortened)[:3] == [a, b, d]
    shorter_b = givens(shortened)[-1]
    assert shorter_b < b
    assert f"总工期为 {a + max(shorter_b, b) + d} 天" in shortened["note"]


def test_earned_value_uses_two_distinct_comparisons():
    base, _, underspend = questions("earned_value")
    pv, ev, ac = givens(base)
    assert f"= {ev - pv} 万元" in base["note"]
    assert f"= −{ac - ev} 万元" in base["note"]
    assert f"= {ev / pv:g}，进度超前" in base["note"]
    assert f"= {ev / ac:g}，成本超支" in base["note"]
    changed = transfer("earned_value")
    assert givens(changed) == [pv, ev, ev]
    assert ev > pv and "CPI = 1" in changed["note"]
    assert "没有超支" in changed["note"] and "成本持平就不符合" in changed["note"]
    pv, ev, ac = givens(underspend)
    assert ev < ac < pv
    assert f"= −{pv - ev} 万元" in underspend["note"]
    assert f"= −{ac - ev} 万元" in underspend["note"]

"""Synthetic tests for the narrow answer/explanation consistency check."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from answer_review import review_answers


class AnswerReviewTests(unittest.TestCase):
    def test_explicit_final_choice(self):
        for text in (
            "故选D", "本题应选 D。", "代入后只有一项符合，故选Ｄ",
            "【AI推断】检查式子后，故选D。【Agent 推导】",
            "因此，选择（D）。", "正确答案为 D。", "正确答案为：D", "答案：D",
            "正确选项是D项。", "The correct answer is D.",
        ):
            with self.subTest(text=text):
                finding, = review_answers([dict(id="example", answer="A", explanation=text)])
                self.assertEqual(set(finding), {"code", "id", "severity", "repair"})
                self.assertEqual(finding["id"], "example")
                self.assertEqual(finding["code"], "ANSWER_EXPLANATION_CONFLICT")
                self.assertEqual(finding["severity"], "error")
                for token in ("A", "D", "原卷"):
                    self.assertIn(token, finding["repair"])

    def test_both_fields_checked_even_if_source_agrees(self):
        q = dict(id="sample", correct_answer="B", explanation="正确答案是 B。",
                 generated_analysis={"explanation": "复核，故选A。"})
        finding, = review_answers([q])
        self.assertIn("生成解析", finding["repair"])
        q["explanation"] = "正确答案为 E。"
        original = copy.deepcopy(q)
        finding, = review_answers([q])
        self.assertIn("题目解析", finding["repair"])
        self.assertIn("生成解析", finding["repair"])
        self.assertEqual(q, original)

    def test_multiple_choice_is_unordered(self):
        q = dict(id="multi", answer="A、D，C")
        for text in ("本题应选 D、A 和 C。", "答案为CAD", "正确答案：Ｃ、Ａ、Ｄ。"):
            with self.subTest(text=text):
                self.assertEqual(review_answers([dict(q, explanation=text)]), [])
        finding, = review_answers([dict(q, explanation="故选 A、B 和 D。")])
        self.assertIn("ACD", finding["repair"])
        self.assertIn("ABD", finding["repair"])

    def test_options_without_answer_string(self):
        q = dict(id="flags", options=[dict(label="B", is_correct=True),
                                      dict(label="A", is_correct=False)],
                 generated_analysis={"explanation": "所以选 A。"})
        finding, = review_answers([q])
        self.assertIn("B", finding["repair"])

    def test_nonconclusive_text_never_guesses(self):
        for text in (
            "不选D。", "故不选D", "不能选 D", "排除D。", "D项正确。", "D 错误。",
            "A 比 D 更适合。", "故选 D 比 A 更好。", "相比之下，应选 D。",
            "若条件改为单向，故选D。", "如果换个条件，应选D。",
            "例一，故选 D。", "教学演示，故选 D。", "即使不确定，选 D。",
            "示例中，答案是D。", "例如，故选 D。", "有人误以为，答案是D。",
            "“故选D”是错误示范。", "故选D？", "故选 D 或 E。",
            "故选 D，还要继续检查。", "故选D。以上是反例。",
            "答案是 DATA。", "选项 D 表示一种情况。", "选项是 D。",
            None, "", {"note": "故选D"},
        ):
            with self.subTest(text=text):
                self.assertEqual(review_answers([dict(id="skip", answer="A", explanation=text)]), [])

    def test_missing_key_or_explanation(self):
        self.assertEqual(review_answers([
            dict(id="no-key", explanation="故选B。"),
            dict(id="no-analysis", answer="D"),
            dict(id="not-an-object", answer="A", generated_analysis="故选B"),
        ]), [])

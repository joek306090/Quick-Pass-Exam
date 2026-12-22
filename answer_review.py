"""Flag explicit disagreements with the answer key, never infer a correct answer."""
from __future__ import annotations

import re
import unicodedata


# Only a final, affirmative declaration can block publication. In particular,
# mentions of options, distractor analysis and partial selections are not keys.
_CONCLUSION = re.compile(
    r"(?:^|[。!.,;\n])\s*(?:本题\s*)?"
    r"(?:(?:故|因此|所以|综上所述|综上|据此|最终),?\s*)?"
    r"(?:应?选(?:择)?(?:选项)?|(?:正确答案|正确选项|答案)(?:[是为]:?|:)|"
    r"(?i:(?:the )?(?:correct )?answer(?: is|:)))"
    r"\s*(?P<open>\()?(?P<choices>[A-E](?:[A-E、,和及与跟 \t]{0,22}[A-E])?)"
    r"(?(open)\))项?"
    r"\s*[。!.]?\s*$"
)
# The package can include a provenance tag after the concluding sentence.
_TAG = r"【(?:Agent|AI|来源|依据|教辅|原卷)[^】\n]{0,160}】"
_SOURCE_TAG = re.compile(rf"^{_TAG}|{_TAG}$")
_NONFINAL_CONTEXT = re.compile(
    r"例如|比如|举例|示例|例题|反例|例子|例\s*[一二三四五\d]|演示|假设|假如|如果|若|即使|可能|也许|"
    r"相比|对比|比较|对照选项|误选|误以为|错误示范|错误示例|变式|另一题|上题|原答案|旧答案|"
    r"(?i:\b(?:if|suppose|example|assuming|perhaps)\b)"
)


def _labels(value: str) -> str:
    """Compare sets in canonical order, as in generator.validate_questions."""
    stripped = re.sub(r"[、，,\s和及与跟]", "", value.upper())
    return "".join(sorted(set(stripped))) if re.fullmatch("[A-E]+", stripped) else ""


def _conclusion(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).strip()
    text = _SOURCE_TAG.sub("", text).strip()
    match = _CONCLUSION.search(text)
    if not match:
        return ""
    # Reject conditionals and worked examples, even when the last clause looks
    # like an answer. A source tag at the start is not a teaching example.
    context = text[:match.start()]
    if _NONFINAL_CONTEXT.search(context):
        return ""
    return _labels(match["choices"])


def review_answers(questions: list) -> list[dict]:
    """Return at most one finding per question. Structure is checked separately."""
    findings = []
    for q in questions:
        answer = q.get("answer") or q.get("correct_answer")
        if not answer:
            answer = "".join(o["label"] for o in q.get("options", []) if o.get("is_correct") is True)
        key = _labels(answer) if isinstance(answer, str) else ""
        if not key:
            continue
        generated = q.get("generated_analysis")
        texts = [
            ("题目解析", q.get("explanation")),
            ("生成解析", generated.get("explanation") if isinstance(generated, dict) else None),
        ]
        conflicts = []
        for source, text in texts:
            conclusion = _conclusion(text)
            if conclusion and conclusion != key:
                conflicts.append(f"{source}结论为 {conclusion}")
        if conflicts:
            findings.append({
                "code": "ANSWER_EXPLANATION_CONFLICT",
                "id": q["id"],
                "severity": "error",
                "repair": f"答案栏为 {key}，{'，'.join(conflicts)}。请核对原卷、选项顺序和答案依据，修正不一致处。",
            })
    return findings

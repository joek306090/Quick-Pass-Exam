# 教学内容检查与保留播放

## 先写一张可迁移的卡

选一个能解释多道题的规则。先让学习者看见现象，再说明能推广的原因、适用条件、失效条件和易错判断。把可视化当作推理的一部分。讲到除以二时数同一条边的两个端点，讲到关键路径汇合时比较两条路径的完成时刻。每步明确在图上找什么、执行什么操作、结果意味着什么。

先看 `examples/teaching-examples.json` 中最接近的合成示例。文件只示范教学字段，不是可直接提交的原卷。六篇依次演示无向配对、成本基准、回收期、关键路径、挣值，以及非计算类的风险应对策略。真实任务必须重新核对题干、证据、算式与答案，不能移植示例中的事实、页码或结论。

- `one_liner` 可用于速记。用 `core_concept.definition` 定义对象，`principle` 讲原因，`rules` 写判定条件，`syntax` 解释公式、变量和单位。适用时写容易混淆的概念和区分维度。
- `core_concept.comparisons` 用来区分两个概念。`vs` 写对方的名称，`dimensions` 至少两行，两列分别说明两个概念。例如自由时差与总时差，可比较“不影响谁”和“怎么算”。错误说法及其纠正只写在 `common_mistakes`。
- 把具体可执行的检查放到 `best_practices`，在 `common_mistakes` 逐条解释不同的、有诱惑力的错法。实际考题写清题意、依据、推导和选项取舍，分别保留原文与推断的状态。不要替换原题来制造变式。
- 把换条件的提问与解答直接写进学习者能看到的 `cornell_note.pairs`。例如 153 条能反推 18 人，换成 154 条还存在完全配对的整数解吗？解答应比较 18 人对应 153 条、19 人对应 171 条并说明人数与渠道数的关系。考点不同则改变问题类型，拒绝批量替换标题或数字。
- 每个支持性节选须核对原页和具体断言。多卡共用一段文字时，分卡解释它分别支持什么。材料不足则缩小主张，保留限制。只有可说明学习理由的联系才写入 `learning_relations`。真实联系也要在学习者可见的原理、应用或学习路径中讲清楚。

## 在原考点对象里补一项审阅记录

```json
{
  "teaching_review": {
    "kind": "calculation",
    "transfer_pair": 2,
    "relation_reason": "本例只依赖两两配对规则。单向传递或指定汇报关系需要另行计数。",
    "evidence_reason": "教辅支持完全配对公式。154 条是自编反例，可用两个相邻整数解验证。"
  }
}
```

`kind` 取 `calculation`、`concept` 或 `fact`。前两类必须有解释性原理和变式，`transfer_pair` 是从 1 起算的问答位置。填写 `relation_reason` 说明已核对的联系或独立原因，每张卡分别说明理由，不能虚构联系。单一记忆事实可以用 `fact` 与具体的 `reason`，免除推导和变式要求。关联计算方法的考点不能用它豁免。缺直接证据或只有共用摘录时写 `evidence_reason`，说明支持边界。教辅和题源内容确实很少、达不到内容底线时，写 `scope_reason`，说明查过的材料与页码以及缺少的内容，每张卡分别写。使用它的卡会列入报告的 `scope_limited_concepts`，交付时告诉用户是哪些卡、缺什么材料。

内容底线由以下检查提示，写法见 `card-authoring.md`：`RULES_THIN`、`RULES_FRAGMENTED`、`FRAMEWORK_MISSING`、`MISTAKES_THIN`、`SELF_TEST_THIN`、`SELF_TEST_TEMPLATED`、`SCOPE_REASON_REUSED`、`SCOPE_REASON_VAGUE`。`SUPPORT_IS_INTRO` 表示把章节开场白（“本章主要学习……”）当成了直接依据，说明没有读到讲解正文，须重新打开正文页。以 `GRAPH_` 开头的提示针对知识图谱，见 `card-authoring.md` 的“知识图谱要讲清关系”。这些检查只能发现明显单薄或套模板的卡，不能证明内容正确或讲得透彻。

此记录供审阅，不能替代原有的 `content_review`、`learning_support_review` 与学习正文。

## 生成与验收

在 Skill 根目录执行。新建时省略下例中两处 `--preserve-playback-from`。用真实原件路径与完整 v2 输入替换示例路径。正式学习包默认走严格检查。确认用户范围和原卷盘点后才可生成。

```sh
python3 scripts/quick-pass.py --agent-content --require-teaching \
  --profile ruankao-xitixiangmu --input work/agent-content.json \
  --source-root originals --source-inventory work/source-inventory.json \
  --preserve-playback-from original-package --output revised-package
python3 scripts/verify-package.py revised-package --require-teaching \
  --preserve-playback-from original-package
```

核对 `reports/teaching-review.json` 与 `reports/quality-report.json` 中的 `playback`。失败时检查输出目录旁的 `.failed-quality.json`，按 `code`、`id` 和 `repair` 定位。原卷覆盖失败会另写 `.method-coverage.json`。逐项修订后重跑，不能手改结果。原始范围、方法覆盖、教学质量、语义审阅和界面测试分别汇报。

- 旧包可直接运行只读复核。兼容模式不带 `--require-teaching`，允许生成含待复核提示的草稿。明确的答案与解析末尾结论冲突仍会拦下整包新建。旧包单卡重放会保留冻结题目并报告冲突，不能据此交付新内容。只读复核始终将明确冲突标为阻断。
- 新版严格检查拦截复述、缺推导、缺变式、仅有答案字母、重复的关系说明、悬空关系、支持范围未说明、分步缺失等可判定问题。仅能检查字段和一致性，不能独立确定答案的正误、证据语义或学生是否掌握。通过后仍要让另一轮审阅遮住原题答案并实际完成变式。
- 整包重编从原始输入副本开始，带回最新已核验的方法对象。保留题号、方法和考点 ID，保持已绑定的题目、案例、来源与方法对象一致。补齐独立原卷盘点，切勿从当前题目列表倒造原卷。用新的输出目录，保留旧包及答题记录。重做图解才使用 `--redo-from` 和 `--redo-method`，它们会冻结考点，不能与保留播放选项混用。
- 如果绑定题的解析本身有错，先核对题源、改正原稿，再走对应课件重审和网站读取验证。不能为了通过而丢弃图解、移除检查、修改旧清单或覆盖生产笔记。桌面和手机检查变式问答、关联跳转、播放、回退、改数和还原。记录失效降级，区分可回放与可重新计算。

# 生成完整性：教辅、章节、等级、图谱与图表

Agent-first 不执行旧内容生成器 prompt。编写 JSON 前按本合同组织输入、输出和逐项验收；本地检查只核对声明与引用，不能证明内容语义真实。缺口会进入 `reports/quality-report.json.generation_review`，并使 manifest 的 `quality_status` 为 `review_required`，不能把结构 passed 当作内容通过。

## 输入：确认资料与权威考纲

在筛选原件前，冻结用户确认的教辅清单到 `source-inventory.json.confirmed_materials`（相对原始根目录的路径数组）。不要只从 source-root 中已经存在的文件反推用户清单；用户提到但尚未提供的资料也要列出，向用户报告缺件并取得原件。没有固定教辅本数要求。用户明确排除的论文等保留 excluded 与具体原因，不因本规范自动改成 included。

每个 included 教辅的清单记录增加 `parse_review`：

```json
{
  "path": "guide.pdf", "decision": "included", "source_id": "guide",
  "parse_review": {"status": "ocr", "pages_read": 12, "text_chars": 3456,
                   "reason": "逐页 OCR 后对照原图检查，图表单独核对"}
}
```

status 使用 `text`、`ocr`、`visual`；失败/未读可写 `failed`、`unread` 并说明原因，不能视为完成。PDF 的 pages_read 应覆盖实际物理页数；非分页文档按 1 个文档单元记录。text/ocr 填实际非零文本量，visual 说明实际视觉检查范围，不能凭空声明解析完成。此记录是 Agent 审阅声明，不是程序运行 OCR 的证明。已有 `no_evidence_reason` 仍保留，但零关联不能因填写理由静默通过。

补考纲时**不要新建 profile 或改科目 ID**，也不修改内置 profile 文件。用独立 `syllabus.json` 提供已核验的 `syllabus_authority`（非空字符串，说明官方来源、版本与节点核验过程）和 `syllabus_tree`。文件只接受以下三个顶层字段，`profile` 必须与命令行基础科目 ID 完全一致，防止跨考试误用：

```json
{
  "profile": "ruankao-xitixiangmu",
  "syllabus_authority": "合成格式示例，不是真实官方考纲；使用时替换为核验说明",
  "syllabus_tree": [
    {"id": "sample:1", "title": "合成章节", "children": [
      {"id": "sample:1.1", "title": "合成小节"}
    ]}
  ]
}
```

```bash
python3 scripts/quick-pass.py --input <agent-content.json> --agent-content \
  --profile ruankao-xitixiangmu --syllabus <syllabus.json> --output <new-directory> --open
```

中级使用 `ruankao-xitongjicheng`（命令和考纲文件两处一致）。`--syllabus` 只叠加考纲，不更换科目身份；manifest.profile 始终为基础 ID，manifest.syllabus_sha256 记录独立文件哈希。未知/派生 ID 即使有同名 JSON 也会被拒绝，不支持 `extends`。新增受支持考试需正式更新科目契约，而不是由 Agent 临时创建文件。未提供考纲文件仍可生成，但缺树会明确报告，不能宣称章节验收合格。

树必须是非空节点数组；每个节点包含非空字符串 id/title，id 全树唯一，叶节点可省略 children 或使用空数组。两个考纲分卷的节点 ID 应含分卷前缀，不能把同一考试的两份考纲当成两个考试。不可从教辅目录或 domain_examples 自动生成考纲权威结构。公开内置 profile 尚未附带权威树；仅有第三方 syllabus_source URL 不能替代官方节点核验。程序只验结构，不证明官方出处或章节语义正确；用户考纲文件与转录内容不得提交公开仓库。

## 主归属和逐对证据

在 `--syllabus` 树中找能完整覆盖考点核心判据的最具体条目，优先叶子。比如问特定法规规定的义务，应找该法规条目，而不是泛称的技术主题。将同一节点写为 `{"chapter":"unit:2.1","chapter_title":"该节点原标题"}`；不得借用父子标题。打包按 ID 补齐或纠正标题，不改 ID；未知 ID 留待核验。查看 `generation_review.chapters.cross_chapter_topics`：考点标题含其他分支的条目名时会提示，不自动改归属；未命中也要人工核对同义、跨章主题。

`teaching_evidence[]` 示例（两个考点都反向引用 `e1`）：

```json
{"id":"e1","source_id":"guide","concept_ids":["a","b"],"status":"input_provided",
 "relation":"related","relations":{"a":"supports","b":"related"},
 "locator":{"page":8,"page_kind":"body","excerpt":"成本绩效指数等于挣值除以实际成本。"}}
```

该句能支持 a 的计算公式，不能证明 b 的成本基线变更条件。`relations` 键须与考点集合完全一致，值沿用 `relation` 枚举；混合关系的旧读者兜底字段 `relation` 填 `related`。单考点可只填 `relation`。旧多考点共用的 `supports` 没有逐对声明时一律降为 `related`，不删链接。

从 PDF 首张（含封面）起数物理页 1，不填印刷页码；`page_kind` 选 `body`、`toc`、`unknown`。逐页摘录完整原句，摘要另写且不得超出该页。目录只用于找正文，不能作为支撑；找不到正文就标相关或待核验。检查 `generation_review.teaching.pair_checks` 的声明、输出和原因：已标或疑似目录、未知页型、无文字层、忽略空白仍未命中、未核验的 supports 降为 related。扫描件、水印、排版和 OCR 可能造成误判；非 PDF 不做页匹配。按 `review_checklist` 查看原件，命中也不证明直接支撑。

案例依据要摘出能判定结论的完整事实。比如只引“负责人随后……”无法证明程序缺失；应引用完整的行动和审批条件，再指出违反哪项规则、应补哪一步。答题结构若换题后仍可原样使用，就补写本题事实到结论的推导，不要只写“指出问题—分析原因—提出建议”。

## 选择题选项标签：打包前阻断

`questions[].options` 必须为非空对象数组，label 为不重复的单个大写 `A`、`B`、`C`、`D` 或 `E`，与 WebApp 导入规则一致。小写、空白、题号前缀、多字母、F、数字和非字符串均拒绝，程序不裁剪、不转大写、不删题号。不合法时错误包含题目 ID 与原标签值。Agent 对照原件显式修订 payload，并记录改动；不能手改 ZIP 或改检查报告过关。每个选项还必须有非空文本和 boolean is_correct，至少一个正确项；answer/correct_answer 如有提供，须引用已有标签并与 is_correct 一致。不能只修标签而忽略答案引用。

## 输出：三项独立的考点要求

1. `concepts[].chapter` 填权威考纲节点 **ID**（展示标题从树读取）。空值、不在树中的 ID、缺权威树都必须报告；不得用 parent 或考点标题兜底过关。
2. `concepts[].study_advice` 为四档复习优先级，不是 `difficulty_level`：

```json
{
  "kind": "core", "label": "核心必背",
  "evidence": [{"type": "question_frequency", "question_ids": ["q1", "q2"],
                "count": 2, "scope": "本次已完整阅读的两份试卷",
                "reason": "两份卷分别考查同一判定规则，结合考纲要求优先复习"}],
  "text": "先掌握判定规则，再做变式"
}
```

kind/label 固定对应：`core/核心必背`、`required/必背`、`watch/留意`、`basic/了解`。每档都要有 evidence；不要为凑齐四档强制分配比例。

**定档顺序：先看考试重点，再用真题往上调。** 一两套真题里多数考点只出现一次，按次数定档会让大部分考点落到「了解」，还会把偶然多考的题型（如一卷固定几道的专业英语）误判成重点。所以：

1. 先对照 profile 的 `exam_focus`（通用备考经验，不是官方权重）：考点命中某个领域时，`min` 是这一档的下限，`max` 是上限。每个领域用 `fields` 说明看标题还是看所在章节（如知识领域只看章节，避免「信息安全风险管理」被当成风险管理），用 `exclude` 排除易误判的词，用 `within` 要求考点所在章节属于某些知识领域（如核心过程只在项目管理章节里算）。比如计算题领域至少「核心必背」，十大知识领域的章节至少「必背」，专业英语最高「留意」；上限优先于下限。这时 evidence 写 `{type: "exam_focus", area: "<领域 id>", reason}`。
2. 真题频次只用来往上调：样本里反复出现的，可以比下限再高一档。「核心必背」只能来自三种依据：计算题等下限就是核心必背的领域、官方考纲权重、统计至少 5 套试卷的 `question_frequency.paper_count`（不能超过本包题目 `source_paper` 的实际套数）。其他依据（如教辅里反复出现）最高定为「必背」，否则报 `LEVEL_FREQUENCY_SAMPLE_SMALL`。
3. 生成后看 `generation_review.levels.distribution`：考点 ≥10 且「核心必背+必背」少于 15%，或「了解」超过一半，报 `LEVEL_DISTRIBUTION_SKEWED`，逐卡复核；复核后仍如此就在交付报告写明原因，不为凑比例改档。

`exam_focus` 依据类型需要网站同时支持（快考通网站 `learning_insights.package_advice`）。旧版网站会把带这种依据的整条建议判为无效，退回自己计算，所以发布这一版 Skill 前，先确认网站已部署对应版本。

低于下限报 `LEVEL_BELOW_EXAM_FOCUS`，高于上限报 `LEVEL_ABOVE_EXAM_FOCUS_CAP`。question_frequency 引用本卡真实 source_questions，count 等于去重题数，scope 指明统计局限，不能把样本频次冒充全考试频率。也可使用 `{type: "syllabus_weight", node_id, value, locator, reason}` 定位官方考纲权重，或 `{type: "source_evidence", evidence_ids: [...], reason}` 引用关联本卡的教辅证据。reason 解释为什么这些依据支持此档，而不只写“重要”。缺依据则保留未知并报告，不得猜。
3. `learning_relations` 独立验收，沿用 `{prerequisites: [id], next_concepts: [id], related_concepts: [id]}`。前置/后续用前两项；包含/对比/易混用 related_concepts，具体关系和学习理由写在卡片可见文字中，不私建 Web 无法消费的结构。检查悬空 ID、自环、整包零关系与孤立考点。确实独立就解释限制，不为了凑边虚构关系。补齐章节不等于知识图谱合格。

   **先后关系要逐卡判断，不能只写相关。** Web 学习地图只把 prerequisites/next_concepts 画成“先学 → 后学”箭头；只有 related 的包看不出学习路线。对每张卡问两件事：
   - 定义依赖：不懂 A 的定义、公式或产出物，就看不懂 B 吗？（例：成本基准 → 挣值分析，PV 就是成本基准）
   - 过程输入输出：A 过程的输出是 B 过程的输入吗？（例：项目章程 → 规划范围管理；范围管理计划 → 创建 WBS；沟通管理计划 → 管理沟通）

   两者任一成立，并且学习者不先学 A 就难以理解 B，才写 `prerequisites`；考点只是过程中的一个工具时，用 related_concepts。写明先后关系时，在卡片可见文字（如 learning.path_note）写明理由；只是“同一主题、可对照”才用 related_concepts。章节相邻、编号相邻不是依据。考点 ≥10 而先后关系少于考点数的 1/5 时，generation_review 报 `LEARNING_FLOW_SPARSE`，需逐卡复核后修复或在交付报告说明原因。

## 输出：题目图表依赖与整页溯源

为 `questions[]`、`cases[]` 和 `cases[].sub_questions[]` 分别填写 `needs_figure`。判断题干/选项/共享背景本身是否依赖图表，不是判断“有没有整页截图”。有必需图表填 true，可靠核验纯文字填 false，无法判断填 null。缺失或非 boolean 都按未知报告，不默认 false。案例子问依赖共享图表时也填 true。

依赖图表的题目按 @references/question-figures.md 裁出图表，写入 `diagram_images`；题干恢复原文。`source_page`/`source_pages` 继续保留溯源整页。整页原图一律折叠供核对，因为同一页可能印有答案；所以依赖图表的题必须有裁图。

## 交付检查

- 查看 generation_review.teaching 的每份教辅 concept_count/concept_ids、parse_review 和 concepts_without_teaching_evidence。缺清单、未解析、零关联、没有教辅证据的考点均需逐项修复或如实报告。代码只数真实声明的边，不证明 supports 合理。
- 分别审阅 chapters、levels、graph；任何一项 review_required 都不能宣传“考纲和知识图谱已合格”。
- 每张 calculation 方法默认编写 qp_steps；按 qp-steps.md 对不能可靠编写的卡逐项解释纯文字降级，禁止无效步骤凑数。
- 对照源 payload → ZIP data → Web vault → 页面逐字段核对；纯文字、有图、未知三态都要覆盖，方法播放器和图谱边都需浏览器检查。只重打包不算通过；合成样本仅算冒烟，真实资料回归另附证据。
- 新包使用新输出目录；用户要求旧包不动时不替换旧包、不迁移作答。分别报告结构、Agent 语义审阅、浏览器和人工内容验收。

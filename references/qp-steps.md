# 计算方法默认编写分步数据（qp-steps-v1）

calculation 方法卡默认要求编写 `methods[].qp_steps` 对象；由宿主 Agent 使用自己的模型编写，Skill 不增加任何模型调用。不能可靠编写时仅保留文字，填写具体 `qp_steps_omission_reason`；缺失字段逐卡报告 `METHOD_QP_STEPS_MISSING`，没有原因时报告「未说明原因」，不能无效步骤凑数。缺字段兼容旧输入但不静默通过；重打包已有 payload 不自动生成缺失块。已有 output 拒绝覆盖，不做跨包历史判新旧或增量 merge。

## 输入、输出与生成要求

输入依据是当前方法的完整 `title` 与非空纯文本/Markdown `formula`（不含「公式定义」标题）。公式应为一个节正文，不嵌入一级/二级标题；空公式或会拆节的公式只保留文字、不发布块。保留原题、适用条件、假设与单位，不能把合成演示说成原题答案。

输出字段是 calculation 默认要求的 `qp_steps`，不能可靠生成时用 `qp_steps_omission_reason` 说明文字降级原因。其完整 JSON 合同见 `schema/qp-steps-v1.schema.json`。`method` 必须与当前 `title` 完全一致；`provenance.generator` 填 `skill`，`source_questions` 填真实关联题目 ID，`generated_at` 填 ISO-8601 时间。`provenance.basis_hash` 必须使用同包 `qp_steps.basis_hash(title, formula)` 计算：两段分别按明确 ECMAScript 空白集合归一为单空格后去首尾空格，以一个 LF 分隔，再 UTF-8 SHA-256；不去 Markdown、不改标点、不做 Unicode 规范化。不要猜 hash。

对象最小形状示意（省略号为说明，不是可提交数据）：

```text
methods[i].qp_steps = {
  "schema": "qp-steps-v1", "method": methods[i].title,
  "kind": "method" 或 "trace", "view": "formula" 或 "table",
  "inputs": [{"id": "X", "label": "输入", "example": 2}],
  "steps": [{"id": "Y", "title": "计算", "explain": "说明", "expr": "X*2"}],
  "provenance": {"generator": "skill", "source_questions": [...],
                 "generated_at": "ISO-8601", "basis_hash": "64位hash"}
}
```

数据不是程序；只允许 Schema 的表达式、单层 choices、显示用 verdicts，无循环/动态执行。`method` 可改输入重算，`trace` 仅回放给定数字，换数字不能套用旧 trace。最多 40 个输入、80 步、64 KiB；每个 choices 组合的示例必须可计算且有限。

## 挣值偏差判断：生成时逐卡执行

只用于 `calculation` 中以同一项目、同一时点 PV（计划工作预算）、EV（已完工作预算）、AC（实际花费）直接判读进度和成本的卡。核对数据出处、非负值和单位，单位不一致时拒绝，不猜换算。正文说明输入来源，公式节列出四式，区分原题要求和扩展指标。不要把求 PV/EV 的乘法、用 CPI 预测剩余成本的多步计算或答题策略改写成偏差判断。

```python
import qp_visual
m.update(qp_visual.earned_value(m, pv=100, ev=120, ac=150, unit='元',
    generated_at='2026-01-01T00:00:00Z'))
```

用实际输入和时间替换示例，未给单位用空串。对照[合成样例](earned-value.json)：`qp_steps` 为无分支 method/formula，`qp_method_scope.type=independent-comparisons`。同级 `qp_visual.scene` 为 bars，列全输入且不重复；每帧只绑定 base.ref=ev、other.ref=pv 或 ac、end.ref=当前步骤 ID。compare 对应 SV、CV 相减，保留单位；ratio 对应 SPI、CPI 相除，无单位。每步先问再预测，用 verdicts 比较差额与零、比值与一，分别解释落后/符合计划/超前、超支/持平/节约。分母为零仅该比值显示「无法计算」。不存计算结果。两种图解共用下述整块哈希和单卡重试规则。

## 首次回收：生成时逐卡执行

只对按年度净额累计、首次非负即回收的方法使用 [合成字段样例](payback.json)。AI 选择图解类型、绑定题目对象和编写教学文字；WebApp 控制数值计算、布局、动画。只交数据，不生成 HTML/JS。若需要先折现，只能绑定已核对且明确标为现值的各期净额；不能把原始流入当现值，也不能声称可调折现率。

先查题干、表头和原解析，记录 `qp_convention_basis` 的出处与摘录。年末收付为 `year_end`，明确年内均匀或解析按比例插值为 `uniform_within_period`，不能从选项或刚好归零反推。找不到依据时省略下面的 convention 和 evidence，函数写入「按年末收付（演示约定）」并采用 year_end，正文也须明示是演示；质量报告 `METHOD_CONVENTION_REVIEW` 待复核。结构校验不证明摘录的真实性。

从原表末列独立读取 `last_year`，从第 0 年带符号净额起逐年抄全（0–7 年要八项），保留零值和回收后各期，不能截断或补猜。用 Skill 根目录模块为当前方法 `m` 生成字段：

```python
import qp_visual
m.update(qp_visual.payback(m, [-120, 45.25, 80], last_year=2, unit='元',
    generated_at='2026-01-01T00:00:00Z', convention='year_end', evidence='合成题干：各年末收付'))
```

替换示例数据、时间、单位（未给则空串）与依据。检查 `kind=method`、`view=formula`、无分支，块内 `qp_method_scope.type=cashflow-first-crossing`，`initial`、`flows` 依次覆盖全部输入，`balances` 顺序绑定每一步上期累计加本期流量。每步 title 用问句，explain 只提预测问题，禁止写死答案或附固定 verdicts。结果由 `templates` 六个标签决定：remaining 只用 `{remaining}`，exact、year_end 各用 `{year}`，uniform_within_period 用 `{year}` 和 `{payback}`，unrecovered、after 不含占位符。每个占位符恰一次，不写数字、尖括号或其他花括号。

`qp_visual` 与 `qp_steps` 同级，version 为整数 1，紧凑 UTF-8 ≤8192 字节。cashflow 场景含期初；每期 accumulate 绑定 start（上期 balance）、change（本期 flow）、end（本期 balance，ref 等于 step）。hint 仅可用 `{start}`、`{change}`、`{end}`，不写数字。调整教学文字后核对全部绑定，再设 `m['qp_visual']['basis_hash'] = qp_visual.basis_hash(m['qp_steps'])`：SHA-256 输入为 `qp-visual-v1`、LF 和含 provenance 的完整块（UTF-8、键排序、紧凑 JSON、不转义中文、禁 NaN），不是公式 hash。

单卡重试：按 `reports/quality-report.json` 中 `cases.findings` 的 id 只重写该卡字段，保留其他卡，用原 `--agent-content` 命令输出到新目录。`METHOD_QP_VISUAL_DROPPED` 看 field/reason；图解错误只移除图解，scope 或模板错误则整个不安全的分步块及依赖图解一起省略，保留正文。旧站只显示正文，不另造 trace。

跨版本重做时保留原包，使用 `--redo-from` 指向含 manifest.json 的旧包目录，并为每个目标计算卡指定一次 `--redo-method ID`。只改 formula、qp_steps、qp_visual 和必要的 qp_convention_basis；沿用原资料、清单和考纲，输出到旧包之外的新目录。打包器检查非目标数据和资源，沿用原包校验通过的页面图；若证据关系被降级或其他内容发生变化，停止交付，不绕过校验。导入得到新学习包，旧作答不自动迁移。

## 校验与持久化

`case_contract.validate_cases_methods` 在真实生成路径中校验可选字段；结构/表达式非法、method 不等于 title、非 calculation 卡、basis_hash 与当前文字不一致时，删除字段，保留文字，质量报告记录 `METHOD_QP_STEPS_DROPPED`。不修补过期 hash 让它假通过。旧 payload 无块不会自动补，旧块依据未变可保留、依据已变则删除。

通过的对象保存到 `data/methods.json`；静态 HTML 携带同一数据，不新增独立 Skill 播放器。导入 Web 时映射到 frontmatter `type: calc_method`、`method: title`、`## 公式定义` 原样公式和 `## 分步演示数据` 的 qp-steps 围栏；Web 信任边界再次校验，失败只省略块。浏览器播放器由 Web 的 qp-steps 播放链提供，不以 JSON 校验代替播放器验收。

源码、Schema、共享用例按 `qp-steps-source.json` 的逐文件 SHA-256 固定内容版本；更新时一起同步并重跑共享用例及解包测试。公开清单不包含内部仓库地址或提交元数据。纯标准库校验器不依赖 WebApp 路径/Schema 资源定位；WorkBuddy 与 Generic ZIP 都带源码和 Schema。共享测试用例保留在开发/源码快照，不进入运行发行 ZIP。

真实 BYOK、双路真题固定输出对照和同播放器验收须另附实际证据；合成用例通过仅代表结构/计算冒烟。

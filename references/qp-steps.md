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
  "inputs": [{"id": "X", "label": "来源：库存表入库件数", "example": 2}],
  "steps": [{"id":"stock","title":"核对库存","explain":"来源：库存表入库列，期初无库存。","expr":"X"},
            {"id":"left","title":"扣除订单","explain":"含义：库存减订单两件，负数的绝对值是缺口。","expr":"stock-2","unit":"件",
             "verdicts":[{"test":"<0","text":"缺货"},{"test":"=0","text":"刚好足够"},{"test":">0","text":"有余量"}]}],
  "provenance": {"generator": "skill", "source_questions": [...],
                 "generated_at": "ISO-8601", "basis_hash": "64位hash"}
}
```

数据不是程序；只允许 Schema 的表达式、单层 choices、显示用 verdicts，无循环/动态执行。`method` 可改输入重算，`trace` 仅回放给定数字，换数字不能套用旧 trace。最多 40 个输入、80 步、64 KiB；每个 choices 组合的示例必须可计算且有限。

## 普通公式与决策表：从原题到结论

核对关联 `question_ids` / `sub_question_ids`、原卷物理页和表头（含末列、单位、状态日）。输入取原始量，不把可推导的小计、比例或答案当输入。对每个输入及内联 input 在 label 写 `来源：行列或题干条件`，首步 explain 以 `来源：` 开头，指出题号、物理页和取数规则。固定参数也要就地解释。按上例填写 inputs、steps，再调用：

```python
from case_contract import teaching_steps
m['qp_steps'] = teaching_steps(m, inputs=inputs, steps=steps, generated_at=timestamp,
                               kind='method', view='formula')
```

- 末步 explain 写 `含义：`、单位与适用范围；把判断放在 `verdicts`，与未舍入值比较，覆盖相等、零和边界。不得在可编辑步骤标题或解释写死赢家。逐候选计算与最优值的差，每个 `=0` 独立入选；改数验换人、并列。概率给 min/max，零分母不得产生预测。
- 逐行加权再求和；分期先算当期再累计；合流比较全部前驱。筛选题逐对象判读、标出入选条件并计数，不能拿首行代表全部；关联案例另标口径。优化题列约束、排除界、候选与复算依据，不把局部斜率当全局证明。
- 固定枚举、特定冲突和固定跨零区间用 `kind='trace'`，不开放改数。`view='table'` 时 show.table 只能放数字或表达式，逐帧解释行列、代号与未定格，highlight 标当前格；末步省略 show 以显示公式和判词。若依据变化，重新验源，不复用旧答案。
- 生成助手拒绝缺项；直接提交旧 JSON 可保留有效块但列入 `METHOD_TEACHING_REVIEW`，指定重做则拒绝不合格目标。检查只验证结构、输入依赖与常见固定选择措辞，不证明原页真实、判词完备或数学最优。下列专用 scope 使用自身的指标/期次绑定和判词协议。

## 单行四指标挣值偏差判断：生成时逐卡执行

只用于 `calculation` 中以同一项目、同一时点 PV（计划工作预算）、EV（已完工作预算）、AC（实际花费）直接判读进度和成本的卡。核对数据出处、非负值和单位，单位不一致时拒绝，不猜换算。正文说明输入来源，公式节列出四式，区分原题要求和扩展指标。不要把求 PV/EV 的乘法、用 CPI 预测剩余成本的多步计算或答题策略改写成偏差判断。

```python
import qp_visual
m.update(qp_visual.earned_value(m, pv=100, ev=120, ac=150, unit='元',
    generated_at='2026-01-01T00:00:00Z'))
```

用实际输入和时间替换示例，未给单位用空串。对照[合成样例](earned-value.json)：`qp_steps` 为无分支 method/formula，`qp_method_scope.type=independent-comparisons`。同级 `qp_visual.scene` 为 bars，列全输入且不重复；每帧只绑定 base.ref=ev、other.ref=pv 或 ac、end.ref=当前步骤 ID。compare 对应 SV、CV 相减，保留单位；ratio 对应 SPI、CPI 相除，无单位。每步先问再预测，用 verdicts 比较差额与零、比值与一，分别解释落后/符合计划/超前、超支/持平/节约。分母为零仅该比值显示「无法计算」。不存计算结果。两种图解共用下述整块哈希和单卡重试规则。

## 多行比较与筛选

保留完整 method/formula 计算、每行命中判词和汇总；对同一刻度的直接比较，按原步序生成 `m['qp_visual'] = qp_visual.partial_bars(m['qp_steps'], ['svA', 'cvA', 'svB', 'cvB'])`（替换为实际步骤 ID）。`scene.partial: true` 才允许省略帧；`scene.bars` 恰为所绑输入的并集。未绑定步仍显示公式，不是丢图。所有绑定输入单位须完全相同，未标统一为空串，不猜单位；compare 差额同单位，ratio 仍限 independent-comparisons，结果无量纲。不适用的另题输入不参与刻度。旧版不识别时退公式。

重做必须从最新累计包开始，按 ID 对照历次签收图解；不可从无图原包推断历史能力。查 `cases.findings` 的 `METHOD_QP_VISUAL_DROPPED`：`REDO_OMITTED` 表示重做漏带原图，其余按字段和原因修复，不得当作签收通过。

## matrix：最大后悔值最小化

只用于同单位、方案 × 需求状态的完整数表，不用于概率加权或一般决策表。核对原表、符号和物理页后，按 `references/matrix.json` 的合成 `method` 与 `args` 调用 `method.update(qp_visual.minimax_regret(method, **args))`。`expected` 是要写回的三个字段，不是整卡；保留实际标题与关联题 ID。`rows`、`columns` 各给出有序的 `{id,label}` 列表，`values` 按行再按列提供数字（含负号），`unit` 为统一单位，`source` 为取数出处短句，`generated_at` 为生成时间，`direction` 必填。

输出 `formula`、`qp_steps`（method/formula）和 `qp_visual`（v1）。`scene.cells` 用 `payoff.行ID.列ID` 绑定输入 ref。`focus-column` 与 `pick-extreme` 同步同列：收益 `higher-is-better` 取最高减本格，成本 `lower-is-better` 用本格减最低。`diff-to-cell` 将同列差写入 `target=regret.行ID.列ID`；`row-extreme` 限本行，`pick-min-of-max` 仅比各行最大值。每帧以 `step` 和 `scope` 绑定计算与比较范围。末步 `reveal_step` 从快照选出全部并列方案，不写 verdicts、固定答案、HTML 或 JS。

行列、方向或取数依据不明确时不猜，保留原文并报复核。图解超限或绑定失败时保留有效公式步骤，检查 `METHOD_QP_VISUAL_DROPPED` 的 `field` 和 `reason`（如 CELL、SCOPE、DIRECTION、SIZE），不能把降级算作图解成功。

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

## 非计算教学：案例答题与双代号绘图

`--redo-method ID` 也接受 `answering`，只可改 `lesson` 和 `qp_visual`。不要改 type、公式、原步骤或关联。旧包如早于原卷盘点功能，只有保留原覆盖清单和合格历史报告的重做可以按 `limited` 交付，明确提示未完成独立盘点；新生成仍须盘点。不得删掉原有审校记录。

输入 `index` 为含 cases、sources 的对象（重做用原包 data；新编时来源须已核实 SHA-256 和 page_count），`m` 为当前卡。选双向关联的小问，逐页核验题表和同卷 verified 答案。用物理页，不从标题猜。宿主编写 `frames`，每步 `{id,title,explain,source}`，source 取 `table` 或 `answer`，explain 说明题中哪条事实导致本步、为什么排除另一种做法，不能只重复标题。普通简答按事实→判断→可评分答案，不填绘图参数。

```python
from qp_lesson import teaching_lesson
m.update(teaching_lesson(index, m, sub_question_id=qid, table_page=p, answer_page=a,
                         steps=frames, activities=rows, nodes=events, edges=arrows))
```

双代号按 `aoa-contrast.json` 的合成对照检查字段，勿照抄内容或 hash。rows 为 `{id,duration,predecessors}`，事件 `{id,role:event,label}`，实箭线 `{id,role:work,from,to,activity_ref}`，仅传递约束时用 `{id,role:dummy,from,to,duration:0}`。每帧再加 `action,target`：focus-source 指活动、add-node 指事件、add-edge 指两端已画的箭线，最后 verify-predecessors 指 all。逐条说清从哪个事件出发、为何分开或汇合、是否需要虚工作；从起点沿虚链反查，去掉双方传递冗余后紧前集合必须相同。仅用纯文本与声明式动作，禁 HTML/JS。

返回 `lesson:{sub_question_id,sources:[{id,source_id,page}],steps[,activities]}`，绘图另带 `qp_visual:{version:2,basis:{kind:lesson,hash},scene:{type:node-link,mode:aoa,layout:layered,nodes,edges},steps:[{step,action,target}]}`。hash 绑定去附件的卡、落盘案例、来源和脚本，勿给旧图自动换 hash。检查 `cases.findings`：`METHOD_LESSON_DROPPED` 保留正文，`METHOD_QP_VISUAL_DROPPED` 保留有效脚本；按 id/field/reason 单卡重试。结构校验不是内容审核，网站仅演示已审核且匹配的脚本；纯文字答题脚本不冒充 AOA，也不保证网站播放。

## 活动节点、沟通渠道和进度纠偏

用最终包的 `questions,cases,sources` 作 index。每个来源为 `{id,source_id,page}`，page 是原文件物理页。每步 `{id,title,explain,source}` 的 source 必须引用本课来源 id。文字只解释依据与条件，不写可执行内容。没有依据不要猜，保留正文并报告。

```python
from qp_graph_courses import teaching_course
m['graph_courses'] = [teaching_course(index, m, topic=label, question_ref=qid,
    sources=refs, steps=frames, activities=rows, start_boundary=None)]
```

计算卡按关联题分开编 1–4 课，首课为主例。每课返回 `{lesson,qp_visual}`，v2 的节点、依赖边和摘要由函数生成。选择题用题页，案例用双向关联小问页或已核答案页。每帧在文字外加：

- CPM：原表 `rows=[{id,duration,predecessors},…]`，非负整数工期，最多 40 项。`action=focus-neighbors,target=A` 聚焦，`reveal-metric` 的 target 如 `A.EF`；op 取 forward（ES/EF）、backward（LS/LF）、float（TF/FF）。末帧可 `highlight-path`，用 control 指定终点或 critical 指 all。局部图以零工期末节点标记 start_boundary，说明不是实际工期，只正推和看 FF，边界仅揭示 ES。不得填计算结果。
- 渠道：以 `channels=原渠道数` 代替 activities 和 start_boundary；帧只加 action，依次说明 add-edge、mark-double-count、show-channels、show-double、show-group-count、verify-count。四人示意去重，实际人数由播放器验证，不把非整数解取整。

支持同轴等待的读端在汇合点正推揭示 ES 时，按紧前工期和依赖在同一时间轴显示等待，待所有紧前完成才回填 ES；只揭 EF 不触发，无需新增字段。

提交 graph_courses 的单卡重做冻结公式、qp_steps 和原有图解。无效数组只去该卡的图课，查 `METHOD_GRAPH_COURSES_DROPPED` 后按 ID 重新编写。

```python
from qp_decision import teaching_decision
m.update(teaching_decision(index, m, sub_question_id=qid, sources=refs, steps=text, decision=data))
```

纠偏卡仍为 answering。来源 table、answer 对应本问与 verified 答案，metrics 是同案例另一问的 verified 答案，control、changes、evm 对应教材的控制、变更与挣值页。`data={scenario,metric_question_id,metrics,calculation_notes,facts,options}`。metrics 按 ev/pv/ac 给 `{day,scope,unit,value}`，calculation_notes 三键各写取数说明；不同日、口径或缺值不判读。facts 键只取 `qp_decision.FACTS`，值 yes/no/unknown，缺事实不默认满足。options 每个 `qp_decision.OPTIONS` 枚举一次，字段仅 `{id,title,condition,cost,source}`，source 取 answer/control/changes/evm，逐项回查原答案或教材对应证据页。枚举 id 选择固定规则，禁止 correct 或自由文本判分。text 顺序为情境、指标、九项各一步、结论；标题点明措施，解释何时适用、代价和排除理由。函数生成同序动作与摘要。读端另行审核，修改已审文案也须重新审核。

## 固定题图解（计算卡，均保留 qp_steps.kind=trace）

只从已核对的原表或原图取数，绑定题号和 PDF 物理页。只输出声明式 JSON，不生成 HTML/JS。用 `--redo-from` 和 `--redo-method` 重做时以下两种协议不要混用：

```python
from qp_trace import plane_visual, shortest_course
# 平面：课文就是 trace.steps，先按 v1 编写和校验 trace；不另设顶层 lesson。
m.update(qp_steps=trace, qp_visual=plane_visual(trace, scene, actions))
# 最短路：原 trace 完整保留；index 包含 questions 与 sources。
m.update(shortest_course(index, m, lesson=lesson, scene=network))
```

**平面**：`case_basis` 的 `source_id,page,excerpt` 标注 `provenance.source_questions` 对应的原表。`scene={type:"plane",axes:[横轴名,纵轴名],nonnegative:true,constraints:[{id,label,a,b,rhs,op}],objective:{a,b,sense,unit}}`，系数、右端仅引用整数输入 ID（绝对值≤10000）；1–5 条 `>=` 或 `<=`，目标 `min`/`max`。无 choices 或 scope。`actions` 与 trace 逐步同序，每项 `{step,action,target?}`。依次 draw-constraint（每条及 axisX、axisY）、intersect-region、mark-vertex（所有交点，用声明顺序的边界 ID 对，逐点解释违反哪项或为何全部满足）、evaluate-objective（仅可行点，表达式与单位须吻合）、pick-optimum。交集和末步省略 target。说明无界方向是否改善目标；末步必须 `expr:""`，由几何回填判词，不套用普通公式的数值判词规则。平行、重合、不可行、并列最优不强画。

**最短路**：`network={type:"node-link",mode:"directed-weighted",layout:"grid",nodes:[{id,x,y}],edges:[{from,to,weight}],start,candidates,unit}`。至多 12 个不同网格点（整数 0–9），64 条有向边（整数权 0–9999），不补逆向，不含自环和重复边。`lesson={topic,question_ref,sources:[{id,source_id,page}],steps:[{id,title,explain,source}],reveal_step}`，来源页逐题核对。按 `qp_shortest.solve(network)['events']` 逐项编写：未定最小且非负边不能绕出更短路，同距按节点顺序；按声明顺序检查每条出边，说明候选小才更新、长则保留原值、同长保留前驱；逐候选沿前驱倒查，最后仅比较可达站的最短距离。`source` 指来源 ID，`reveal_step` 指末步。不把距离、路径或获胜者另存进图层。读端还须审核原题及课文，不得靠自算摘要绕过。

图层校验失败查 `METHOD_QP_VISUAL_DROPPED` 的 field/reason（如 `PLANE_VALUE`、`NEGATIVE_WEIGHT`、`STALE`），保留有效 trace；图解专用 lesson 与图层一起移除。回退不等于图解验收通过。

## 校验与持久化

`case_contract.validate_cases_methods` 在真实生成路径中校验可选字段；结构/表达式非法、method 不等于 title、非 calculation 卡、basis_hash 与当前文字不一致时，删除字段，保留文字，质量报告记录 `METHOD_QP_STEPS_DROPPED`。不修补过期 hash 让它假通过。旧 payload 无块不会自动补，旧块依据未变可保留、依据已变则删除。

通过的对象保存到 `data/methods.json`；静态 HTML 携带同一数据，不新增独立 Skill 播放器。导入 Web 时映射到 frontmatter `type: calc_method`、`method: title`、`## 公式定义` 原样公式和 `## 分步演示数据` 的 qp-steps 围栏；Web 信任边界再次校验，失败只省略块。浏览器播放器由 Web 的 qp-steps 播放链提供，不以 JSON 校验代替播放器验收。

源码、Schema、共享用例按 `qp-steps-source.json` 的逐文件 SHA-256 固定内容版本；更新时一起同步并重跑共享用例及解包测试。公开清单不包含内部仓库地址或提交元数据。纯标准库校验器不依赖 WebApp 路径/Schema 资源定位；WorkBuddy 与 Generic ZIP 都带源码和 Schema。共享测试用例保留在开发/源码快照，不进入运行发行 ZIP。

真实 BYOK、双路真题固定输出对照和同播放器验收须另附实际证据；合成用例通过仅代表结构/计算冒烟。

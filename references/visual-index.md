# 图解能力索引

先确定要解释的关系，再按 [分步与图解生成说明](qp-steps.md) 校验。表中列的是生成入口的关键输入，不是新协议。`m` 是当前方法卡，计算块绑定标题、公式和关联题号。`index` 取最终包中用到的 questions、cases、sources；来源写 `{id,source_id,page}`（物理页），文字步写 `{id,title,explain,source}`，source 引用本课来源 id。

| 教学关系 | 适用组件与入口 | 必需字段与约束 | 合成样例（相对本页） | 不适用时如何降级 |
|---|---|---|---|---|
| 各年净额怎样改变余额，何时首次非负？ | cashflow · `qp_visual.payback` | m、从第 0 年起连续带符号净额、last_year、unit、generated_at；有依据再给 convention、evidence | [回收期](payback.json) | 口径无据仅作年末演示并标待复核；缺期不猜，保留可信正文 |
| 同一时点 EV 与 PV、AC 相差多少？ | bars · `qp_visual.earned_value` | m、同单位非负 pv/ev/ac、unit、generated_at；独立比较四指标 | [挣值](earned-value.json) | 分母为零仅停该比值；预测或口径不一致不用四指标模板 |
| 多行差额中，哪些步可共用刻度？ | bars 部分绑定 · `qp_visual.partial_bars` | 完整 method/formula 块、原序 step_ids；同单位直接比较，示例只绑 d、f | [两组差额](partial-bars.json) | 未绑步显示公式，保留逐行判词和汇总；旧读端退公式 |
| 为什么要分开事件，虚箭线传递哪条依赖？ | node-link/aoa · `qp_lesson.teaching_lesson` | index、answering 卡、sub_question_id、table_page、answer_page、activities、nodes、edges；文字步加 action/target，末步反查紧前 | [双代号](aoa-contrast.json) | 图错保留有效 lesson；缺题表或已核答案则留正文并报告 |
| 汇合为何等最迟的紧前，怎样逆推和算时差？ | node-link/activity-on-node · `qp_graph_courses.teaching_course` | index、m、topic、question_ref、sources、activities（id/duration/predecessors）、文字步加 action/target/op；局部图标 start_boundary | [CPM](cpm.json) | 局部边界不推全程；图课失效保留原公式步骤 |
| 两人一对为何除二，怎样反推人数？ | node-link/undirected-pairs · `qp_graph_courses.teaching_course` | index、m、topic、question_ref、sources、channels、文字步加 action；四人示意去重再验算 | [渠道](channels.json) | 非整数不取整；有向或非全互联回原题解释 |
| 落后时哪些措施有依据，代价是什么？ | decision · `qp_decision.teaching_decision` | index、answering 卡、sub_question_id、sources、steps、decision（scenario、metric_question_id、同日同范围同单位 metrics、calculation_notes、facts、九项 options） | [纠偏](decision.json) | 未知事实标 unknown，口径不齐不判，缺证据留正文 |
| 有向边何时更新前驱，如何比较候选站？ | node-link/directed-weighted · `qp_trace.shortest_course` | index、含 trace 的 m、lesson（topic/question_ref/sources/steps/reveal_step）、grid 场景的 nodes、edges、start、candidates、unit；按 solve 事件编步 | [最短路](directed-weighted.json) | 负权或方向不明不演示，不补反向边；保留有效 trace |
| 哪些交点可行，目标为何在这里最优？ | plane · `qp_trace.plane_visual` | 卡上 case_basis（source_id/page/excerpt）、trace、scene（axes、nonnegative、constraints、objective）、同序 actions；系数引用输入 ID | [平面](plane.json) | 非二元或超出支持域退有效 trace，不虚构最优点 |
| 如何逐列选优，再按行比较最大后悔值？ | matrix · `qp_visual.minimax_regret` | m、rows、columns、values、direction、unit、source、generated_at；完整同单位数表 | [矩阵](matrix.json) | 缺方向或缺格不猜；图失效退可信公式，概率加权另解 |

样例只演示字段，不含原卷。带 `expected` 的文件用 `method`、`args` 和所需的 `index` 重建返回值；平面用 `method.qp_steps` 作首参，CPM 和渠道把返回值放入 `graph_courses` 数组。其余样例直接对照 `qp_steps` 或 `lesson` 与预期 `qp_visual`；双代号示例只验证脚本与图的对应，正式卡须重新绑定来源。不要把样例外层、示例页码或散列照搬进学习包。

降级不算图解成功。查 `cases.findings` 的字段和原因；图课查 `METHOD_GRAPH_COURSES_DROPPED`，图层查 `METHOD_QP_VISUAL_DROPPED`。计算也不可靠时保留正文并报告。结构校验不替代来源审核，也不保证特定版本的网站可播放。

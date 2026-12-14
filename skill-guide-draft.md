# 只重做一张方法卡（使用指南草稿）

**先保留旧包。** 这项操作会生成一个新 ZIP，不会替换网站上的笔记。你需要原来的学习包 ZIP、生成它的 `agent-content` 文件和关联资料。只有 ZIP 时，先找回生成目录，不要让助手凭题名重写整包。

1. 在旧包解压目录的 `data/methods.json` 里按标题找到卡片的 `id`。请助手核对原始 `agent-content` 的 SHA-256 与旧包 `manifest.json` 的 `input_sha256` 一致。在副本上操作，保持原资料相对路径。
2. 可以直接对助手说：「只重做 ID 为 ___ 的计算卡，核对原题、单位和公式，补上分步图解。不要改其他题、考点、证据和关联。用原包做对照，打包到新目录，给我差异和校验结果。」如果报告 `METHOD_QP_VISUAL_DROPPED`，把卡片 ID 和 `field`、`reason` 一起发给助手，只修这张卡并换一个输出目录。
3. 核对报告，再压缩整个新目录（包括 `manifest.json`），在网站同一科目选择「导入现成学习包」，先预览再确认。不要先删除旧包。若报告提示其他内容变了，先核对输入、科目、资料清单与版本，不要去掉对照参数强行交付。

**旧作答不会自动迁到新包。** 同一账号、同一科目下，修改后导入的是另一个学习包。实测旧包已答的题在新包里显示未答；切回旧包还能看到原记录。汇总视图若识别为同一题，能看到旧作答，这不表示它被复制到了新包。原样重复导入同一份包也不是更新。

**网站原地更新**指保留原学习包身份、只更新其中的卡片。这里的重新打包和导入不提供这种操作；要接着旧进度练习，请继续选择旧包。

### 给操作助手的命令示例

按 `references/qp-steps.md` 只替换目标计算卡的公式、分步、图解及必要的回收口径依据。案例绘图和简答卡保留 `answering`，仅重写 `lesson` 和可选的 `qp_visual`。逐步标明理由、题表和答案页；遇到 `METHOD_LESSON_DROPPED` 时按 `field` 和 `reason` 只修该卡。旧包缺原卷盘点时会标 `limited`，不表示复核通过。将以下路径和 ID 换成实际值，并保留上次使用的 `--profile`、考纲和资料清单等参数：

```sh
python scripts/quick-pass.py --agent-content --input copy/new.json \
  --redo-from old/quick-pass-package --redo-method demoEVM --output new-package
```

`--redo-from` 指向含 `manifest.json` 的旧包目录；多个目标重复写 `--redo-method`。检查 `reports/quality-report.json` 的 `cases.findings` 及 `data/methods.json` 中目标卡的 `qp_steps`、`qp_visual`。只有公式没有图解时仍可分步，但不算图解重做成功。此操作不调用网站模型；如让宿主助手重新编写内容，仍可能使用助手的额度。

图课与原公式分开：计算卡提交 `graph_courses` 时只替换该数组，检查每个 `lesson`、`qp_visual` 和 `METHOD_GRAPH_COURSES_DROPPED`。进度纠偏由 `qp_decision.teaching_decision` 生成带题源的回答脚本和动作，不能手填判定。

# 边界情况、失败处理与完整示例

本文件是 [SKILL.md](../SKILL.md) 的配套参考，覆盖循环中途的各种意外与不同任务类型的角色映射。

## 目录

- [一、失败分类与处理](#一失败分类与处理)
- [二、重试上限与阻塞上报](#二重试上限与阻塞上报)
- [三、任务类型与职责映射](#三任务类型与职责映射)
- [四、任务中途需求变化](#四任务中途需求变化)
- [五、完整示例](#五完整示例)
- [六、OCR 与 gac 故障处理与命令速查](#六ocr-与-gac-故障处理与命令速查)

## 一、失败分类与处理

| 现象 | 属于什么 | 处理 |
|---|---|---|
| 执行 agent 报错、超时、被取消，没有可用结果 | 委托失败（不是完成） | 读取其输出文件 / 日志；框架支持恢复则续跑，否则带更窄的范围重派执行；仍失败则按阻塞上报 |
| OCR 证实阻塞问题 / 验收标准未通过 | 正常循环 | 主 agent 出 `Verdict: FAIL`，把阻塞项原文（含 file:line 与复现方式）附入新一轮执行 brief → 执行 → 重新运行 OCR 评审并核实 |
| OCR 无法运行、覆盖不完整且受影响文件未手工核对 | 评审无效 | **不得当作 PASS**；解决环境问题后重跑 OCR，或手工核对受影响文件 diff 并在记录中说明；环境问题无法解决则上报阻塞 |
| `ocr` CLI 未安装 / 找不到 | OCR 环境缺失 | **不得当作 PASS**；请用户同意后 `npm i -g @alibaba-group/open-code-review`；不可安装则报告阻塞 |
| `ocr review` LLM 连接失败 / provider 未配置 | OCR 原生模式不可用 | 按 open-code-review skill 排查（`ocr config provider` / `ocr llm test`）；经用户同意改用 `open-code-review-delegate` skill；不得静默跳过 |
| OCR 覆盖不完整 / 大文件被 skipped | 评审有缺口 | 记录 skipped 原因；影响本步验收的文件由主 agent 手工核对 diff 并在记录说明；不得把未评审文件算作已评审 |
| OCR 评论是误报 | 误报 | 给出反驳证据后丢弃，不进入阻塞项；原始报告仍保留入台账 |
| OCR 评论被证实为阻塞问题 | 正常循环 | 记入阻塞项，`Verdict: FAIL`，附 file:line 与复现；修复后下一轮重新运行 OCR |
| 主 agent 评审后发现遗漏了验收标准外的用户需求 | 验收标准有缺口 | 回到 Step 0：把漏掉的需求补成新 step（或修订当前 step 标准并记录原因），重新走闭环；不要口头认定已完成 |
| 执行 agent 改了范围外的文件 | 越界修改 | 主 agent 判 FAIL，要求执行 agent 撤回范围外改动并说明原因 |
| 执行者与 OCR / 验收证据冲突 | 以证据为准 | 主 agent 核对证据本身（读码 / 复现）；不以“执行者说没问题”推翻证据 |
| 评审结论“不确定 / 可能有问题” | 未通过 | 视为 FAIL / 未完成：补充取证，给出明确证据后再裁决 |
| `gac` 无改动可提交 / 无 TTY / 模型或鉴权失败 | 提交失败 | 确认工作区确有本步改动；无 TTY 必须加 `-y`；查 `gac config` 的 provider / model / apiKey；失败不算 step 关闭，修复后重试 |
| `gac` 命中 merge / rebase 保护 | 安全保护拦截 | 先按用户意图结束 merge / rebase，不得擅自 `--force` |
| `gac` 已提交但推送失败 / 非 fast-forward / 无上游分支 | 部分完成 | 台账标「已提交待推送」；不要重复提交，用 `git push` 重试、`git push -u origin <branch>` 设上游或先拉取 rebase；禁止强推（除非用户明确要求）；最终仍失败则报告阻塞 |
| `gac` 被 pre-commit 钩子拦截 | 提交未完成 | 修复钩子报错后重试；不得擅自 `--no-verify` |

## 二、重试上限与阻塞上报

- 建议同一 step 最多 **3 轮**（执行 → OCR 评审与裁决 算一轮）；简单任务可设 2 轮，复杂任务最多 5 轮，设定后写进计划。
- 每轮重试必须带来**新信息**：新的阻塞项证据、新的修复尝试、或对需求的新澄清。同一失败原样重复出现 → 立即停下分析根因，不要机械重试。
- 达到上限仍未 PASS 时，停止循环，向用户给出结构化报告：

```
阻塞：Step N 在 3 轮后仍未通过评审
- 验收标准：<本步标准>
- 已尝试：
  1. 轮次 1：<执行方案> → 评审 FAIL：<阻塞项>
  2. 轮次 2：<执行方案> → 评审 FAIL：<阻塞项>
  3. 轮次 3：<执行方案> → 评审 FAIL：<阻塞项>
- 当前证据：<OCR 报告 / 命令输出 / 文件路径>
- 建议：<需要用户决策的点 / 放宽哪条标准 / 拆分 step>
```

- 禁止的“脱困”手段：放宽或改写验收标准、跳过 OCR 评审、把 FAIL 改判为 PASS、合并到下一步“一起验”、静默放弃某个需求。

## 三、任务类型与职责映射

| 任务类型 | 执行 agent 做什么 | OCR + 主 agent 验什么 | 证据形态 |
|---|---|---|---|
| 写功能 / 修 bug | 编码、跑自测 | OCR 评审 diff（评论逐条核实）+ 逐条核对验收标准、重跑测试、检查越界与回归 | 测试输出、diff、file:line、OCR 报告 |
| 调研 / 定位问题 | 给出结论与依据（不在本步改代码） | OCR 评审变更 + 主 agent 独立核对结论：打开引用文件、复现关键观察、检查反例 | 文件引用、命令输出、复现步骤 |
| 重构 | 按约束改结构、跑测试 | OCR 评审 diff + 行为不变（测试全绿）、约定达成、无越界 | 测试输出、diff 统计、OCR 报告 |
| 写文档 / 设计稿 | 产出文档 | OCR 评审（如适用）+ 对照需求逐条核对、检查示例可运行、无矛盾 | 文档路径、引用/示例输出 |
| 代码 review 请求 | 执行者 = 第一评审（产出问题清单与证据） | OCR 评审提供独立评论；主 agent 逐条核实每个问题的真实性、有没有误报 | file:line、复现方式 |
| 数据 / 配置变更 | 产出脚本或变更内容 | OCR 评审 diff + 核对变更范围、可回滚性、在隔离环境验证 | 命令输出、diff |

原则：执行者与评审者（OCR + 主 agent 核实）**不能是同一方**；执行者做什么，评审就以对抗视角查什么。

## 四、任务中途需求变化

- 用户在中途改了需求：停下来，由主 agent 更新剩余 step 与验收标准，并记录变化原因；已完成且仍有效的 step 保留 PASS 记录，受影响的 step 重新走闭环。
- 执行 / 评审中发现原需求本身矛盾：不要自行选一个方向继续；向用户澄清后再定标准。
- 不要为了“让评审通过”而悄悄把验收标准降低——任何标准变更都必须显式记录并说明来源（用户改需求 / 主 agent 发现原标准不可检验）。

## 五、完整示例

任务：“给命令行工具增加 `--json` 输出选项”。主 agent 拆解如下。

### Step 0：拆解

| Step | 目标 | 验收标准 |
|---|---|---|
| 1 | 参数层支持 `--json` | `parse_args(["--json"])` 得到 `json=True`；不传时仍为 `False`；`pytest tests/test_cli_args.py` 全绿 |
| 2 | 输出层序列化 JSON | 成功输出合法 JSON 对象含 `status`、`items` 字段；失败时仍输出 `{"error": ...}` 且退出码非 0；对应单测全绿 |
| 3 | 帮助与文档 | `--help` 列出 `--json`；README 增加示例且示例命令实际可运行 |

### Step 1（PASS 示例）

- 主 agent 派执行 brief：只改 `src/cli/args.py`、`tests/test_cli_args.py`；验收标准同表；验证命令 `pytest tests/test_cli_args.py`。
- 执行 agent 交付：改了 2 个文件，测试 12 passed（不提交，改动留在工作区）。
- 主 agent 自己运行 `ocr review --audience agent --analysis --format json --output <tmp> --background "..."`，完整读取并核实评论；再逐条核对 + 亲自跑 `pytest tests/test_cli_args.py` + 查看 diff 是否只动了范围内文件。
- 主 agent 产出裁决记录 `Verdict: PASS`，逐条附证据及 OCR 摘要，登记台账；随后运行 `gac -y --push`，核对 `git log -1` 与 `git status -sb` 已推送（commit hash / 分支入账）→ 放行 Step 2。

### Step 2（FAIL → 循环示例）

- 第 1 轮执行：实现 `--json` 成功路径；自测通过。
- 第 1 轮评审：主 agent 先跑 OCR 评审并核实评论；成功路径达标，但失败路径仍输出纯文本 `Error: ...`，违反“错误时输出 JSON error 且退出码非 0” → `Verdict: FAIL`，阻塞项：`src/cli/main.py:87 error path prints plain text — repro: cli --json --bad-input`。未 PASS，不提交不推送。
- 主 agent 把阻塞项原文附入第 2 轮执行 brief（范围限 `src/cli/main.py` 错误分支），执行 agent 修复并重跑单测。
- 第 2 轮评审：主 agent 重新运行 OCR 评审 + 核实评论 + 重跑命令 + 核对失败路径 JSON 与退出码 + 检查是否越界 → `Verdict: PASS`。
- 主 agent 运行 `gac -y --push` 提交并推送，核对 commit hash / 上游同步后登记证据 → 放行 Step 3。

### Step 3（收尾）

- 全部 step PASS 后做一次最终集成评审（主 agent 运行 OCR 分支范围评审并亲自核对）：`ocr review --audience agent --analysis --format json --from <基线ref> --to HEAD --output <tmp> --background "<整体背景>"`，验证整体目标（成功 / 失败路径的 `--json` 行为、帮助与 README 示例一致、原有行为未回归）；发现问题 → 修复 → 重审 → `gac -y --push`。
- 主 agent 汇总：每步 PASS 证据、OCR 摘要与报告路径、commit hash / 推送分支、变更文件清单、非阻塞建议；确认工作区干净且 `git rev-list @{u}..HEAD` 为空；核对所有委托都有结论。

## 六、OCR 与 gac 故障处理与命令速查

### OCR

- 原生评审（workspace）：`ocr review --audience agent --analysis --format json --output <临时文件> --background "<本步目标 + 需求 + 验收标准要点>"`
- 分支范围（最终集成）：加 `--from <基线ref> --to HEAD`；单提交：`--commit <sha>`。
- 输出长时用 `--output` 落盘后完整读取，禁止 `head` / `tail` 截断。
- delegate 模式：`ocr delegate preview --format json` → `ocr delegate rule --format json <paths...>` → 按 diff 用宿主模型评审。
- CLI 安装：`npm i -g @alibaba-group/open-code-review`（需用户同意）。

### gac

- 提交并推送全工作区：`gac -y --push`；仅已暂存：先 `git add <本步文件>` 再 `gac -s -y --push`。
- 脚本化：`gac -y --push --json`（stdout 只有 JSON，字段含 `messages` / `committed` / `uncommitted` / `pushed` / `skippedReason` / `error`）。
- 仅预览：`gac --dry-run`；本地启发式降级：`--fallback`（失败重试时可用）。
- 安全红线：不得擅自 `--force`（merge / rebase 保护）、`--no-verify`（跳过钩子）；强推需用户明确要求。
- 推送后核对：`git log -1 --oneline`、`git status -sb`、`git rev-list @{u}..HEAD`（应为空）。

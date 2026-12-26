---
name: verified-step-loop
description: 循环执行检验工作流（框架无关，可用于 pi、Claude Code、Codex 等任意 agent 框架）：把任务拆成有序 step，每步按「主 agent 规划派单 → 执行 agent 实现 → 检验 agent 独立验收」闭环，只有检验 agent 明确 PASS 才进入下一步，FAIL 就带证据回到执行 agent 修复，循环直到通过。适用于需要分步交付、每步可验证的任务。当用户要求“循环执行检验”“分步执行、每步验收”“主 agent / 执行 agent / 检验 agent”“做完一步检验一步，通过再下一步”“step by step 验证”“每步都要有验收”时使用；凡任务包含多个可验收阶段且框架支持 subagent 时也必须使用——即使没有明说“循环检验”。评审阶段采用 OCR（open-code-review）做代码评审，评审通过后用 gac 生成 Conventional Commit 并提交推送。
---

# 循环执行检验（主 → 执行 → 检验 → PASS 才下一步）

**核心机制**：框架支持 subagent 时，每个 step 强制走「主 agent → 执行 agent → 检验 agent（OCR 评审 + 验收核对）」三方闭环；检验 agent 给出 **PASS** 才允许主 agent 用 `gac` 提交推送并开始下一个 step；**FAIL** 则带着失败证据回到执行 agent 修复，再交检验 agent 复验（含重新 OCR 评审），直到 PASS（或触发重试上限后停下上报）。

本 skill 只规定**过程与角色**，不绑定任何框架的工具名；评审与提交分别使用 OCR（`open-code-review`）与 `gac` 两个跨框架 CLI；具体框架如何映射见下方「框架适配」。

## 铁律

1. **一步一闭环**：每个 step 必须经过 执行 → 检验 → PASS，才能进入下一个 step。不合并、不跳过、不口头豁免。
2. **三权分立**：
   - **主 agent**：拆解、写验收标准、派单、裁决放行、维护台账，不代执行 agent 干活；
   - **执行 agent**：只负责本 step 的实现 / 调研，交付改动与自验证据；
   - **检验 agent**：只读、独立、干净上下文，逐条核对验收标准并亲自取证，不改任何文件。
   - 执行者不自验，检验者不改码，主 agent 不跳过检验直接放行。
3. **先定标准，再派单**：每个 step 的验收标准必须可检查、可穷尽；写不出可检验的标准就先不派单。
4. **证据裁决**：PASS / FAIL 依据可核查的证据（命令输出、测试结果、diff、file:line），"我觉得没问题" 不构成 PASS。
5. **独立上下文**：每个子代理都看不到主 agent 的对话历史，因此派出的任务书必须自包含（背景、范围、验收标准、路径、验证方式、上轮失败证据）。
6. **不通过不前进**：FAIL 后不允许执行下一步，也不允许擅自降低验收标准。
7. **评审走 OCR**：检验阶段必须调用 OCR（`open-code-review`，原生 `ocr review`；原生不可用时经用户同意走 `open-code-review-delegate`）对本次改动做代码评审。OCR 的每条评论都是待核实的线索，检验 agent 必须亲自核实（读码 / 复现），不能原样当结论，也不能只看执行者的描述。
8. **通过才提交推送**：只有 Verdict = PASS 后，才由主 agent 用 `gac` 生成 Conventional Commit 并提交推送（默认 `gac -y --push`）。未 PASS 不提交、不推送；提交或推送失败时该 step 不算关闭。

## 框架适配：先探测能力，再选执行形态

开始前先做一次**能力探测**（把结论记在计划里）：当前框架有没有可起独立上下文的 subagent？能否限定子代理工具权限？结果如何返回（同步 / 异步 wait / 文件 / 通知）？

同时探测评审与提交工具：

- **OCR**：`ocr --version` 可用且已配置 provider（如 `~/.opencodereview/config.json` / `ocr config`）→ 走原生 `open-code-review` skill（`ocr review`）；`ocr` CLI 缺失则请用户同意后安装 `npm i -g @alibaba-group/open-code-review`，或停下报告阻塞；原生 LLM 连接失败时经用户同意改用 `open-code-review-delegate` skill（用宿主模型，同样依赖 `ocr` CLI）。不得静默跳过 OCR 评审。
- **gac**：`gac --version` 与 `gac config` 可用；确认仓库有远端与当前分支上游（`git remote -v` / `git status -sb`）。`gac -y --push` 属于用户指定的无人值守流水线，允许非交互提交。

| 能力形态 | 判定 | 做法 |
|---|---|---|
| **A. 角色化 subagent** | 能起独立上下文子代理，并可限定工具权限（写 / 只读） | 严格执行 主 → 执行 → 检验；执行者给写+执行工具，检验者只读+可运行验证命令 |
| **B. 独立会话 / 一次性调用** | 没有角色化 subagent，但框架可开干净上下文（新会话、headless、独立进程） | 用两个独立上下文分别充当执行 agent 与检验 agent；检验侧指令只读，完成后核对无意外改动 |
| **C. 单 agent 双阶段** | 既无 subagent 也无独立上下文 | 降级：先执行，再明确切到「检验者视角」重读原始验收标准、重跑命令、检查 diff、专门找茬；FAIL 照样回修直到 PASS，并注明“单 agent 自检” |

常见框架的映射（仅为示例，工具名随版本变化，以当前环境实际可用工具为准）：

| 框架 | 执行 agent | 检验 agent | 备注 |
|---|---|---|---|
| pi | `acp_delegate`：`worker`（调研类用 `researcher`） | `acp_delegate`：`reviewer` | 异步派发后用 `acp_delegate_wait` 取结果；失败 run 可 `resumeFrom`；检验时 reviewer 运行 `ocr` 评审，主 agent 用 `gac -y --push` 提交推送 |
| Claude Code | 子代理（Task / Agent 工具，或 `.claude/agents` 自定义执行者） | 只读评审子代理（不给 Edit / Write 权限） | 等子代理完整返回后再裁决 |
| Codex | 有 subagent 工具则用执行角色；否则用独立会话 / 一次性无状态调用 | 独立只读会话或只读子代理 | 具体命令以本机 `codex --help` 为准 |
| 其他 | 有写权限子代理用子代理，否则独立会话 | 只读 / reviewer 角色 | 都没有 → 形态 C |

支持 subagent 时**禁止**主 agent 自己实现并自己宣布通过；**禁止**让执行 agent “顺便检查一下”代替检验 agent。
失败通知（如子代理报错、超时、被取消）不是 PASS：先读其输出，再决定恢复、重派或报告阻塞。
各框架详细适配与探测清单见 [references/framework-adapters.md](references/framework-adapters.md)。

## 工作流

### Step 0 — 主 agent：探测能力 + 工作区预检 + 拆解 + 制定验收标准
- 探测框架能力，选定执行形态（A / B / C），记入计划。
- 工作区与工具预检：`git status --short` 记录基线（默认要求干净；已有无关改动先提交/暂存或请用户处理，避免 OCR 评审与 gac 提交混入无关改动）；确认当前分支与远端；确认 OCR 模式（native / delegate）与 `gac` 可用；记下用于最终集成评审的基线 ref。
- 把目标拆成有序 step；每个 step 小到一次可独立验收。单步任务也走完整闭环一次。
- 每个 step 写清：目标、范围（允许修改 / 不要触碰）、不做清单、验收标准（可检查、可穷尽）、验证命令。
- 验收标准必须来自用户需求，不擅自扩张或缩水；需求有歧义先问用户。
- 建台账（模板见 [references/briefs.md](references/briefs.md)）。
- **完成条件**：框架能力形态、OCR 模式与 gac 可用性已确认；工作区基线与目标分支已记录；每个 step 都有可执行的验收标准与验证方式，且 step 间依赖顺序明确。

### Step 1 — 主 agent → 执行 agent
- 写自包含执行 brief（完整模板见 [references/briefs.md](references/briefs.md)）：背景、本步目标、范围、验收标准、验证命令、相关路径；重试时附上轮检验的失败证据。
- 按已选形态派给执行 agent（形态 A：写权限子代理；形态 B：独立会话；形态 C：主 agent 进入执行阶段）。
- 派发后必须等结果并读取结果文件 / 输出，再继续；异步框架不得凭“应该完成了”前进。
- 执行方必须交回：修改清单（file:line）、真实验证命令与输出、遗留风险。执行 agent **不提交、不推送**，改动留在工作区供检验 agent 做 OCR 评审。
- **完成条件**：执行方返回且结果已读取；主 agent 只确认“是否按 brief 交付”，不替代检验下结论。

### Step 2 — 主 agent → 检验 agent：OCR 评审 + 验收核对
- 起干净的只读检验 agent（形态 A：只读子代理；形态 B：独立只读会话；形态 C：切到检验者视角），brief 包含：本步验收标准、执行者的变更摘要、被检验代码位置、验证命令、OCR 评审指令与业务背景，以及要求：
  - **2a. OCR 评审（必须）**：按 `open-code-review` skill 对当前工作区本步改动跑 OCR（workspace 模式，不加 `--from` / `--commit`）：
    - 业务背景 = 本步目标 + 用户需求摘要 + 验收标准要点，通过 `--background` / `--background-file` 传入；
    - 默认命令：`ocr review --audience agent --analysis --format json --output <临时文件> --background "<背景>"`；大 diff 或输出较长时必须 `--output` 落盘后**完整读取**，禁止用 `head` / `tail` 截断；
    - 原生 provider 不可用或 LLM 连接失败时，按 `open-code-review-delegate` skill 用 `ocr delegate preview/rule` + 宿主模型完成评审（切换前需主 agent 征得用户同意）；
    - 记录 `mode`、`reviewable_files`、每文件 reviewed / skipped（含原因）、覆盖率与原始报告路径；
  - **2b. 核实 OCR 评论**：OCR 的每条评论都只是待核实声明——逐条对照代码 / 最小安全复现确认（Critical / High / Medium 必查）。能证实的才计入阻塞项（阻塞 = 影响验收标准或造成明确缺陷的已验证问题）；误报要给出反驳证据后丢弃；未核实的评论不得直接当结论；
  - **2c. 验收核对**：逐条核对验收标准，给出每条 PASS / FAIL + 证据；**亲自运行**验证命令，不轻信执行者的声称；检查越界修改、遗漏需求、回归；阻塞问题给出 file:line 与复现方式；
  - 输出 `Verdict: PASS` 或 `Verdict: FAIL`（任一验收标准未过、或存在任一已证实的阻塞问题即 FAIL）。报告须含 OCR 评审摘要（模式 / 命令、覆盖情况、已证实发现、已排除误报）与逐条验收证据。
- 检验 agent 不修改仓库文件（只读权限；形态 B/C 无法强制权限时，核对 `git status` / diff 确认除 OCR 会话记录外无改动）。
- **完成条件**：拿到含明确 Verdict、OCR 评审摘要与原始报告路径、逐条核对表与证据的检验报告。

### Step 3 — 主 agent：裁决、gac 提交推送与循环
- **Verdict = FAIL**：不得进入下一步，也不得提交 / 推送。把检验报告的阻塞项精确附入新一轮执行 brief，回到 Step 1；复验时重新起检验 agent（干净上下文）并重新运行 OCR 评审。
- **Verdict = PASS**：评审完成 → 由**主 agent**（不是检验 agent，也不是执行 agent）用 `gac` 提交并推送本步改动：
  - 先看 `git status --short`，确认待提交内容只有本步已评审的改动；若有与本步无关的基线改动，只 `git add <本步文件>` 后执行 `gac -s -y --push`，禁止 `git add -A` 把无关改动卷入；
  - 默认命令：`gac -y --push`（脚本化解析用 `gac -y --push --json`；只需预览时 `gac --dry-run`）；
  - 不得用 `--force` 绕过 merge / rebase 保护，不得用 `--no-verify` 跳过 git 钩子（除非用户明确同意）；
  - 推送后核对：`git log -1 --oneline` 确认本次提交、`git status -sb` 显示已同步上游、`git rev-list @{u}..HEAD` 为空；把 commit hash、分支、远端写入台账；
  - **提交或推送失败**（模型 / 鉴权错误、无 TTY、无变更、钩子失败、非 fast-forward、无上游分支等）：该 step 不算关闭，按 [references/edge-cases.md](references/edge-cases.md) 处理（修复重试 / 设上游 / 报告阻塞）；不得标记 PASS 后带病前进；
  - 提交与推送均成功后，才登记本步 PASS 并关闭本步，进入下一个 step。
- **重试上限**：建议同一 step 最多 3 轮（执行 → 检验 算一轮，每轮检验都含 OCR 评审）。达到上限仍未 PASS → 停下，向用户报告：阻塞点、已尝试方案、轮次与证据；不要偷偷改标准或跳过。
- **完成条件**：当前 step 已 PASS，相关改动已由 gac 提交并推送且证据入账；或已按上限停下并上报阻塞。

### Step 4 — 收尾（全部 step PASS 后）
- 推荐做一次最终集成检验（仍由独立检验 agent + OCR 评审）：覆盖跨 step 约束与用户整体目标；分支范围评审可用 `ocr review --audience agent --analysis --format json --from <基线ref> --to HEAD --output <临时文件> --background "<整体背景>"`。
- 核对最终状态：工作区干净、当前分支已推送（`git status -sb`、`git rev-list @{u}..HEAD` 为空）、每个 step 的 commit hash 都在台账中；若集成评审发现问题 → 修复后重新走 OCR 评审，并通过 `gac -y --push` 提交推送修复。
- 汇总输出：每个 step 的 PASS 证据、OCR 评审摘要与原始报告路径、commit hash / 推送分支、变更清单、未决风险 / 非阻塞建议。
- 核对所有派发过的子代理任务都有结论；失败的委托要么已恢复 / 重派，要么已上报。
- **完成条件**：所有 step 均为 PASS，集成结论、台账与推送状态齐全，工作区干净，无悬空任务。

## 验收标准写法

- **可检查**：能用命令、测试、文件内容或 diff 客观判定。
- **可穷尽**：覆盖该步全部要求，不留“顺便看看”。
- 反例 vs 正例：
  - 差：`接口工作正常` → 好：`POST /users 返回 201 且含 id；重复邮箱返回 409；pytest tests/api/test_users.py 全绿`
  - 差：`清理代码` → 好：`删除 src/legacy/ 下全部文件；全仓库无 legacy_query 引用；pytest 全绿`

## 主 agent 放行前检查单

每个 step 进入下一步之前逐项核对：

- [ ] 执行结果已读取（不是“应该做完了”）
- [ ] 检验 agent 是独立、干净上下文的只读角色（不是执行者本人）
- [ ] 检验 agent 已运行 OCR 评审，报告中有 OCR 摘要（模式、覆盖率、原始报告路径）
- [ ] OCR 评论已逐条核实，误报有反驳证据；阻塞项全部关闭
- [ ] 检验报告有 `Verdict: PASS`，且每条验收标准都有证据
- [ ] 没有把 FAIL 当 PASS
- [ ] PASS 后已由主 agent 用 `gac` 提交并推送；commit hash 与推送状态已核对并入账
- [ ] 以上全部满足，才允许开始下一个 step

## 反模式

| 反模式 | 后果 | 正确做法 |
|---|---|---|
| 主 agent 自己写代码、自己验收 | 绕开三权分立，错误无人兜底 | 派执行 agent，再派检验 agent |
| 让执行 agent “顺便验一下” | 自证偏差 | 独立检验 agent |
| 检验 agent 只看描述不跑命令 | 盖章式验收 | 必须亲自运行验证、给出证据 |
| 未 PASS 就开下一步 / 合并步骤 | 错误累积、难以定位 | 一步一闭环 |
| 验收标准写成形容词 | 无法判定 PASS / FAIL | 写成可检查的条件 |
| FAIL 后把整段对话倒给执行者 | 噪声大、改动跑偏 | 只附精确阻塞项与证据 |
| 无限重试或偷偷放宽标准 | 死循环 / 虚假通过 | 3 轮上限，停下上报 |
| 异步派发后不等待、不读结果 | 凭臆测前进 | 等结果返回并读取输出 |
| 把失败通知当完成 | 漏交付 | 读输出，恢复或重派 |
| 跳过 OCR 评审，只靠执行者描述 + 口头检查 | 评审流于形式 | 检验 agent 必须运行 OCR 评审并核实评论 |
| OCR 评论不核实直接当结论 | 误报引发无效循环或漏判 | 逐条核对代码 / 复现，误报给出反驳证据 |
| 用 `head` / `tail` 截断 OCR 输出 | 漏掉早期评论 | `--output` 落盘后完整读取 |
| 未 PASS 就 gac 提交 / 推送 | 把缺陷固化进历史 | 仅 PASS 后由主 agent 提交推送 |
| 用 `git add -A` 或宽范围 gac 把无关改动一起提交 | 污染提交 | 仅提交本步已评审文件（`gac -s -y --push`） |
| 提交 / 推送失败还标记 step PASS | 交付状态不实 | 不算关闭，修复重试或上报阻塞 |
| 擅自 `--force` / `--no-verify` 绕过 gac 保护 | 破坏历史 / 跳过质量门 | 仅在用户明确同意时使用 |
| 照搬某框架的工具名 | 换框架就失效 | 按能力形态对号入座 |

## 参考文件

- 执行 / 检验 brief 模板（含 OCR 评审指令）、Verdict 格式（含 OCR 摘要）、台账模板 → [references/briefs.md](references/briefs.md)
- 跨框架适配细节（pi / Claude Code / Codex / 通用形态 B、C）→ [references/framework-adapters.md](references/framework-adapters.md)
- 失败分类与处理（含 OCR / gac 故障）、任务类型映射、完整示例、OCR 与 gac 速查 → [references/edge-cases.md](references/edge-cases.md)

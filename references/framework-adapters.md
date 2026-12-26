# 跨框架适配指南

本文件是 [SKILL.md](../SKILL.md) 的配套参考。SKILL.md 只规定过程与职责，本文件说明如何把它落到 pi、Claude Code、Codex 及其他 agent 框架上。评审阶段统一使用 OCR 评审，**不需要检验子代理**；执行阶段按框架能力选择形态 A / B / C。

## 目录

- [一、能力探测清单](#一能力探测清单)
- [二、形态 A：执行子代理](#二形态-a执行子代理)
- [三、形态 B：只有独立会话 / 一次性调用](#三形态-b只有独立会话--一次性调用)
- [四、形态 C：单 agent 执行](#四形态-c单-agent-执行)
- [五、各框架映射](#五各框架映射)
- [六、跨框架可移植性注意](#六跨框架可移植性注意)

## 一、能力探测清单

开始任务前，查看当前框架的工具列表与文档，回答：

1. 能否起**独立上下文**的子代理 / subagent 来当执行 agent？工具名可能是 `subagent`、`agent`、`task`、`delegate`、`spawn` 等。
2. 能否给执行子代理**写 + 命令执行**工具权限？
3. 子代理结果如何返回？同步返回 / 异步任务 id + 等待工具 / 写入结果文件 / 完成通知。
4. 能否恢复或续跑之前的子代理会话（session id / resume）？
5. 是否有**独立会话或一次性无状态调用**方式（CLI headless 模式、新会话、独立进程）？
6. 是否有任务 / 计划跟踪工具（可选，用于登记 step 台账）？
7. OCR 评审能否运行：`ocr` CLI 是否可用、provider 是否已配置（`ocr config` / `~/.opencodereview/config.json`）？走原生 `ocr review` 还是 delegate 模式？
8. `gac` 是否可用（`gac --version`、`gac config`）；仓库是否有远端与当前分支上游（`git remote -v`、`git status -sb`）？

按结论选执行形态：

- 第 1、2 条满足 → **形态 A**（执行子代理）
- 有独立上下文能力但无法角色化 / 限权 → **形态 B**（独立会话 / 一次性调用）
- 以上都没有 → **形态 C**（主 agent 亲自执行）

把选定的形态、OCR 模式与 gac 可用性记在计划里。无论哪种形态，**评审阶段都跑 OCR 评审，由主 agent 运行并核实裁决，PASS 后用 gac 提交推送**。

## 二、形态 A：执行子代理

每个 step：

1. **主 agent** 写执行 brief → 派给执行子代理（写权限 + 命令执行）→ 等待并读取结果。
2. **主 agent** 自己运行 OCR 评审（workspace 模式）→ 完整读取报告 → 逐条核实 OCR 评论 → 亲自核对验收标准并运行验证命令 → 产出 `Verdict` 裁决记录。
3. **主 agent** 按 Verdict 裁决：
   - PASS → 主 agent 运行 `gac -y --push` 提交推送并核对结果 → 关闭本步进入下一步；
   - FAIL → 把阻塞项附入新一轮执行 brief，回到第 1 步；修复后重新运行 OCR 评审并重新核实。

要点：

- 执行与评审分离：执行是子代理，评审是 OCR（独立模型 / provider），**不复用执行者做评审**，不派检验子代理。
- 重试时执行子代理可以恢复原会话（如果框架支持），也可以新起；但任务书都必须是自包含的。
- 异步时等结果再评审；不要轮询空转，按框架的等待 / 通知机制处理。
- 顺序依赖的 step 不并行派发；只有当前 step PASS 且提交推送后才派下一步。
- OCR 与 gac 分工固定：**主 agent 跑 OCR 评审并核实**；**主 agent 跑 gac 提交推送**（不交给执行子代理）。

## 三、形态 B：只有独立会话 / 一次性调用

没有角色化 subagent，但框架能开干净上下文（新会话、headless CLI、独立进程）时：

- **执行上下文**：把执行 brief 写入任务输入（或文件），开一个干净会话说“按此 brief 执行”；要求不提交、不推送。
- **OCR 评审**：执行完成后，由主 agent 在当前工作区运行 OCR 评审（`ocr review`），完整读取报告并核实评论与验收标准；不需要另开评审会话。
- 结果传递：执行输出落盘到日志文件或作为命令行输出返回，主 agent 读取后再评审裁决。
- 主 agent 不要把自己的长对话原样塞进一次性调用——只给 brief 里列出的必要信息。

示例流程（命令名仅为示意，以本机帮助为准）：

```
# 执行上下文（独立会话）
<cli> run --prompt-file step1-exec-brief.md > step1-exec.log
# 主 agent 读取执行日志后，对当前工作区运行 OCR 评审
ocr review --audience agent --analysis --format json --output step1-ocr.json --background "..."
# 主 agent 核实 OCR 评论 + 验收标准 → 裁决 → PASS 后 gac -y --push
```

## 四、形态 C：单 agent 执行

既无 subagent 也无独立上下文时，在同一会话内用**明确阶段切换**完成分步闭环，仍然一步一闭环：

**Phase 1 — 执行**：按执行 brief 完成本步，记录修改清单与自验输出；不提交、不推送。

**Phase 2 — 评审**（明确切到「评审者视角」，按 [briefs.md](briefs.md) 的裁决记录格式产出报告）：

1. 重新从用户原始需求中读出本步验收标准（不依赖执行时的自我解释）。
2. **运行 OCR 评审**（`ocr review --audience agent --analysis --format json --output <临时文件> --background "<本步背景>"`），完整读取输出，逐条核实 OCR 评论（证实阻塞项 / 排除误报）。
3. 重跑验证命令，贴真实输出与退出码。
4. 查看完整 diff，确认没有越界修改。
5. 逐条核对验收标准，并主动**找茬**：边界输入、错误路径、回归、遗漏需求。
6. 输出裁决记录（含 OCR 评审摘要与原始报告路径）。

- FAIL → 回到 Phase 1 修复 → 再次进入 Phase 2 重验（重新跑 OCR），直到 PASS 或达到重试上限。
- PASS → 运行 `gac -y --push`，核对 commit 与推送成功后关闭本步。
- 交付时注明：「本框架不支持 subagent，各 step 采用单 agent 执行 + OCR 评审」。

## 五、各框架映射

> 工具名会随版本变化，使用前以当前环境实际可用工具 / 帮助输出为准；关键是**能力形态**，不是名字。OCR 评审与 gac 提交推送在所有框架中都是同一套 CLI 环节，由主 agent 执行。

### pi

- 委托工具：`acp_delegate`，角色 `worker`（读写执行）、`researcher`（只读调研）、`reviewer`（只读评审）、`planner`、`oracle`。
- 执行 agent：`acp_delegate({ agent: "worker", task: <执行 brief> })`；调研类 step 用 `researcher`。
- 结果获取：异步 run 用 `acp_delegate_wait({ runId })` 阻塞等待；完成通知到达后读结果文件；失败 / 取消的 run 保留输出文件，可用 `resumeFrom: "<runId>"` 续跑，或读输出后重派。
- OCR 评审：主 agent 运行 `ocr` 评审（按 `open-code-review` skill 使用；原生不可用时经用户同意改用 `open-code-review-delegate`），不另派 reviewer 子代理。
- 提交推送：裁决 PASS 后由主 agent 运行 `gac -y --push`，核对 `git log -1`、`git status -sb`、`git rev-list @{u}..HEAD` 后再派发下一步。
- 注意事项：`worker` 不能自评；异步失败通知不是完成。

### Claude Code

- 通过子代理（Task / Agent 工具，或在 `.claude/agents/` 定义自定义执行子代理）实现形态 A。
- 可定义执行子代理（如 `step-executor`，tools 含 Read / Edit / Write / Bash）。
- 主 agent 在执行子代理完成后运行 `ocr review` 并核实评论与验收标准，然后 `gac -y --push`。
- 若当前环境没有可用的子代理工具，按形态 B（独立会话）或形态 C（单 agent 执行）降级。
- 把本 skill 放在项目的 `.claude/skills/verified-step-loop/SKILL.md` 或用户级 skills 目录即可被识别（Agent Skills 格式）。

### Codex（OpenAI Codex CLI / IDE）

- 不同版本对 subagent 的支持不同：若当前版本提供子代理 / 多 agent 工具，则按形态 A 映射执行角色。
- 若没有角色化 subagent，但有非交互 / 一次性执行方式（如 `codex exec` 或等价命令，具体参数以 `codex --help` 为准），用独立调用充当执行，按形态 B 执行。
- 若连独立会话也不可得，按形态 C 由主 agent 执行后切到评审视角做 OCR 评审。
- 若 Codex 通过 `AGENTS.md` 加载规范：在 `AGENTS.md` 中引用本 skill 的路径并复述触发条件（与本 skill 的 description 一致），让 Codex 在涉及分步验收的任务时读取正文。

### 其他框架（Cursor、Gemini CLI、OpenCode、Windsurf、自研 agent 等）

按「能力探测清单」对号入座：

- 有 subagent 且可限权 → 形态 A；
- 无 subagent 但有新会话 / headless / 独立进程 → 形态 B；
- 都没有 → 形态 C。

工具名不同不影响流程：始终是「主 agent 派执行 → OCR 评审 → 主 agent 核实裁决 → PASS 后 gac 提交推送」。

## 六、跨框架可移植性注意

- **角色名稳定，工具名局部化**：流程文档只使用「主 agent / 执行 agent / OCR 评审」；具体工具名只出现在映射表里，换框架时只改映射。
- **不把框架专属特性写成必需步骤**：如任务 id、wait 工具、`resumeFrom`、完成通知都是各框架的优化能力；缺失时用“等结果返回 / 读输出文件”这类通用方式替代。
- **评审不依赖子代理**：OCR 是 CLI，任何框架都能运行；主 agent 负责运行与核实。
- **Skill 文件形态**：保持标准 `SKILL.md` + YAML frontmatter（`name`、`description`），Claude Code、pi 等直接识别；通过 `AGENTS.md` 加载的框架则在 `AGENTS.md` 里写指针与触发条件。
- **交付透明**：在最终报告里说明本次采用的是形态 A / B / C（以及框架名），读者能判断执行与评审的独立性程度。
- **OCR 与 gac 是跨框架固定环节**：评审由主 agent 运行 OCR（`open-code-review` skill），提交推送由主 agent 运行 `gac`。框架未安装对应 skill 时，按对应 skill 文档安装或直接按 CLI 用法执行；不要因为框架不同而跳过或改写这两个环节。

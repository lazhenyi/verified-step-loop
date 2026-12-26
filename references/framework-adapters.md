# 跨框架适配指南

本文件是 [SKILL.md](../SKILL.md) 的配套参考。SKILL.md 只规定过程与角色，本文件说明如何把它落到 pi、Claude Code、Codex 及其他 agent 框架上，并给出无 subagent 时的降级方案。

## 目录

- [一、能力探测清单](#一能力探测清单)
- [二、形态 A：角色化 subagent](#二形态-a角色化-subagent)
- [三、形态 B：只有独立会话 / 一次性调用](#三形态-b只有独立会话--一次性调用)
- [四、形态 C：单 agent 双阶段](#四形态-c单-agent-双阶段)
- [五、各框架映射](#五各框架映射)
- [六、跨框架可移植性注意](#六跨框架可移植性注意)

## 一、能力探测清单

开始任务前，查看当前框架的工具列表与文档，回答：

1. 能否起**独立上下文**的子代理 / subagent？工具名可能是 `subagent`、`agent`、`task`、`delegate`、`spawn` 等。
2. 能否**限定子代理的工具权限**（只读 vs 可写 vs 可执行命令）？决定了检验 agent 能否被硬性设为只读。
3. 子代理结果如何返回？同步返回 / 异步任务 id + 等待工具 / 写入结果文件 / 完成通知。
4. 能否恢复或续跑之前的子代理会话（session id / resume）？
5. 是否有**独立会话或一次性无状态调用**方式（CLI headless 模式、新会话、独立进程）？
6. 是否有任务 / 计划跟踪工具（可选，用于登记 step 台账）？
7. OCR 评审能否运行：`ocr` CLI 是否可用、provider 是否已配置（`ocr config` / `~/.opencodereview/config.json`）？走原生 `ocr review` 还是 delegate 模式？
8. `gac` 是否可用（`gac --version`、`gac config`）；仓库是否有远端与当前分支上游（`git remote -v`、`git status -sb`）？

按结论选形态：

- 第 1、2 条满足 → **形态 A**
- 有独立上下文能力但无法角色化 / 限权 → **形态 B**
- 以上都没有 → **形态 C**

把选定的形态与理由记在计划里，后续步骤按对应形态执行。

## 二、形态 A：角色化 subagent

每个 step：

1. **主 agent** 写执行 brief → 派给执行子代理（写权限 + 命令执行）→ 等待并读取结果。
2. **主 agent** 写检验 brief（含 OCR 评审指令与业务背景）→ 派给新的只读检验子代理（读 + 可执行验证命令，无写工具）→ 检验者运行 OCR 评审、核实评论、核对验收标准 → 等待并读取结果。
3. **主 agent** 按 Verdict 裁决：PASS → 主 agent 运行 `gac -y --push` 提交推送并核对结果 → 关闭本步进入下一步；FAIL → 把阻塞项附入新一轮执行 brief，重新起检验子代理复验（含重新 OCR 评审）。

要点：

- 执行与检验是**两个不同的子代理**；不复用同一个子代理实例，也不让执行者在同一会话里自验。
- 检验子代理必须是干净上下文（不复用上一轮检验的对话也可以，避免被上轮结论锚定）。
- 重试时执行子代理可以恢复原会话（如果框架支持），也可以新起；但任务书都必须是自包含的。
- 异步时等结果再裁决；不要轮询空转，按框架的等待 / 通知机制处理。
- 顺序依赖的 step 不并行派发；只有当前 step PASS 后才派下一步。
- OCR 与 gac 分工固定：**检验子代理跑 OCR 评审**（只读命令，不改仓库）；**主 agent 跑 gac 提交推送**（写动作不交给只读检验者，也不让执行者自己提交）。

## 三、形态 B：只有独立会话 / 一次性调用

没有角色化 subagent，但框架能开干净上下文（新会话、headless CLI、独立进程）时：

- **执行上下文**：把执行 brief 写入任务输入（或文件），开一个干净会话说“按此 brief 执行”。
- **检验上下文**：把检验 brief 写入任务输入，开另一个干净会话，要求只读 + 运行验证命令 + 按 open-code-review skill 跑 OCR 评审并核实评论。
- 如果检验会话无法硬性限制写权限：
  - 在 brief 中明确要求只读、不改任何文件；
  - 检验前后由主 agent 检查工作区状态（`git status --short` / `git diff --stat`），确认检验过程没有产生改动（忽略运行测试产生的已知缓存目录）。
- 结果传递：执行 / 检验的输出落盘到日志文件或作为命令行输出返回，主 agent 读取后再裁决。
- 主 agent 不要把自己的长对话原样塞进一次性调用——只给 brief 里列出的必要信息。

示例流程（命令名仅为示意，以本机帮助为准）：

```
# 执行上下文（独立会话）
<cli> run --prompt-file step1-exec-brief.md > step1-exec.log
# 检验上下文（独立只读会话）
<cli> run --read-only --prompt-file step1-verify-brief.md > step1-verify.log
# 主 agent 读取两个日志，按 Verdict 裁决
```

## 四、形态 C：单 agent 双阶段

既无 subagent 也无独立上下文时，在同一会话内用**明确阶段切换**模拟分权，仍然一步一闭环：

**Phase 1 — 执行**：按执行 brief 完成本步，记录修改清单与自验输出。

**Phase 2 — 检验**（明确切到「检验者视角」，按检验 brief 的格式产出报告）：

1. 重新从用户原始需求中读出本步验收标准（不依赖执行时的自我解释）。
2. **运行 OCR 评审**（`ocr review --audience agent --analysis --format json --output <临时文件> --background "<本步背景>"`），完整读取输出，逐条核实 OCR 评论（证实阻塞项 / 排除误报）。
3. 重跑验证命令，贴真实输出与退出码。
4. 查看完整 diff，确认没有越界修改。
5. 逐条核对验收标准，并主动**找茬**：边界输入、错误路径、回归、遗漏需求。
6. 输出与形态 A 相同的 Verdict 报告（含 OCR 评审摘要与原始报告路径）。

- FAIL → 回到 Phase 1 修复 → 再次进入 Phase 2 重验（重新跑 OCR），直到 PASS 或达到重试上限。
- PASS → 由同一 agent 以主 agent 身份运行 `gac -y --push`，核对 commit 与推送成功后关闭本步。
- 交付时注明：「本框架不支持 subagent，各 step 验收采用单 agent 双阶段自检」。
- 诚实要求：不要在执行阶段先“写好”一份虚假的检验报告；Phase 2 必须重新取证。

## 五、各框架映射

> 工具名会随版本变化，使用前以当前环境实际可用工具 / 帮助输出为准；关键是**能力形态**，不是名字。

### pi

- 委托工具：`acp_delegate`，角色 `worker`（读写执行）、`reviewer`（只读评审）、`researcher`（只读调研）、`planner`、`oracle`。
- 执行 agent：`acp_delegate({ agent: "worker", task: <执行 brief> })`；调研类 step 用 `researcher`。
- 检验 agent：`acp_delegate({ agent: "reviewer", task: <检验 brief> })`。
- 结果获取：异步 run 用 `acp_delegate_wait({ runId })` 阻塞等待；完成通知到达后读结果文件；失败 / 取消的 run 保留输出文件，可用 `resumeFrom: "<runId>"` 续跑，或读输出后重派。
- 注意事项：`worker` 不能当检验者，`reviewer` 不能改代码；异步失败通知不是 PASS。
- OCR 评审：`reviewer` 在只读前提下按 `open-code-review` skill 运行 `ocr` 评审（OCR 仅往 `~/.opencodereview` 写会话记录，不改工作区）；原生不可用时经用户同意改用 `open-code-review-delegate`。
- 提交推送：裁决 PASS 后由**主 agent** 运行 `gac -y --push`（或其他 `gac` 模式，按 gac skill 规则），核对 `git log -1`、`git status -sb`、`git rev-list @{u}..HEAD` 后再派发下一步；不交给 `reviewer` / `worker`。

### Claude Code

- 通过子代理（Task / Agent 工具，或在 `.claude/agents/` 定义自定义子代理）实现形态 A。
- 可定义两个自定义子代理：
  - `step-executor`：tools 含 Read / Edit / Write / Bash 等；
  - `step-verifier`：tools 只含 Read / Grep / Glob / Bash（无 Edit / Write），系统提示强调只读与证据裁决。
- 主 agent 在每个 step 先调用执行子代理并等待结果，再调用检验子代理；等子代理完整返回后按 Verdict 裁决。
- 若当前环境没有可用的子代理工具，按形态 B（独立会话）或形态 C（双阶段）降级。
- 把本 skill 放在项目的 `.claude/skills/verified-step-loop/SKILL.md` 或用户级 skills 目录即可被识别（Agent Skills 格式）。

### Codex（OpenAI Codex CLI / IDE）

- 不同版本对 subagent 的支持不同：若当前版本提供子代理 / 多 agent 工具，则按形态 A 映射执行与检验角色。
- 若没有角色化 subagent，但有非交互 / 一次性执行方式（如 `codex exec` 或等价命令，具体参数以 `codex --help` 为准），用两个独立调用分别充当执行与检验，按形态 B 执行；检验调用的 prompt 明确只读。
- 若连独立会话也不可得，按形态 C 在单会话内双阶段自检。
- 若 Codex 通过 `AGENTS.md` 加载规范：在 `AGENTS.md` 中引用本 skill 的路径并复述触发条件（与本 skill 的 description 一致），让 Codex 在涉及分步验收的任务时读取正文。

### 其他框架（Cursor、Gemini CLI、OpenCode、Windsurf、自研 agent 等）

按「能力探测清单」对号入座：

- 有 subagent / 自定义 agent 且可限权 → 形态 A；
- 无 subagent 但有新会话 / headless / 独立进程 → 形态 B；
- 都没有 → 形态 C。

工具名不同不影响流程：始终是「主 agent 派执行 → 主 agent 派只读检验 → PASS 才下一步」。

## 六、跨框架可移植性注意

- **角色名稳定，工具名局部化**：流程文档只使用「主 agent / 执行 agent / 检验 agent」；具体工具名只出现在映射表里，换框架时只改映射。
- **不把框架专属特性写成必需步骤**：如任务 id、wait 工具、`resumeFrom`、完成通知都是各框架的优化能力；缺失时用“等结果返回 / 读输出文件”这类通用方式替代。
- **权限能限则限**：检验 agent 优先用工具权限硬性设为只读；不能限权时靠明确指令 + 工作区状态核对兜底。
- **Skill 文件形态**：保持标准 `SKILL.md` + YAML frontmatter（`name`、`description`），Claude Code、pi 等直接识别；通过 `AGENTS.md` 加载的框架则在 `AGENTS.md` 里写指针与触发条件。
- **交付透明**：在最终报告里说明本次采用的是形态 A / B / C（以及框架名），读者能判断验收的独立性程度。
- **OCR 与 gac 是跨框架固定环节**：评审由检验者运行 OCR（`open-code-review` skill），提交推送由主 agent 运行 `gac`。框架未安装对应 skill 时，按对应 skill 文档安装或直接按 CLI 用法执行；不要因为框架不同而跳过或改写这两个环节。

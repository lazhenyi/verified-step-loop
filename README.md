# verified-step-loop

循环执行检验工作流（框架无关）。把任务拆成有序 step，每步按「主 agent 规划派单 → 执行 agent 实现 → 检验 agent 独立验收」闭环：只有检验 agent 明确 **PASS** 才进入下一步，**FAIL** 就带证据回到执行 agent 修复，循环直到通过。

## 特性

- **一步一闭环**：执行 → 检验 → PASS 才进入下一个 step，不合并、不跳过。
- **三权分立**：主 agent 负责规划、裁决与台账；执行 agent 只负责实现；检验 agent 只读、独立、干净上下文，逐条核对验收标准并亲自取证。
- **OCR 代码评审**：检验阶段使用 [open-code-review](https://github.com/alibaba/open-code-review)（`ocr review`）对本次改动做独立评审；OCR 的每条评论都必须由检验 agent 亲自核实（读码 / 复现），区分已证实阻塞项与误报。
- **gac 提交推送**：评审 PASS 后由主 agent 使用 [gac](https://github.com/lazhenyi/git-auto-commit) 生成 Conventional Commit 并提交推送（`gac -y --push`），提交或推送失败不算完成。
- **跨框架适配**：支持 pi、Claude Code、Codex 及其他支持 subagent / 独立会话 / 单 agent 的框架（形态 A / B / C 自动降级）。

## 结构

```
SKILL.md                          # 主流程与铁律
references/
  briefs.md                       # 执行 / 检验 brief 模板、Verdict 格式、台账模板
  framework-adapters.md           # 跨框架适配细节
  edge-cases.md                   # 失败分类、OCR / gac 故障处理、完整示例与速查
```

## 安装

将本目录放入对应 agent 的 skills 目录即可（标准 Agent Skills 格式：`SKILL.md` + YAML frontmatter）：

```bash
git clone https://github.com/lazhenyi/verified-step-loop.git ~/.pi/agent/skills/verified-step-loop
```

其他框架同理（如 Claude Code 的 `.claude/skills/` 或用户级 skills 目录）。

## 依赖

- **OCR**：[open-code-review](https://github.com/alibaba/open-code-review) 的 `ocr` CLI；原生模式需配置 provider，或使用 delegate 模式复用宿主 agent 模型。
- **gac**：[git-auto-commit](https://github.com/lazhenyi/git-auto-commit) 的 `gac` CLI，需可访问模型与 git 远端推送权限。
- 框架支持时建议具备只读 reviewer 子代理；无 subagent 时按 skill 内形态 B / C 降级。

## 触发场景

当用户要求「循环执行检验」「分步执行、每步验收」「主 agent / 执行 agent / 检验 agent」「做完一步检验一步，通过再下一步」「step by step 验证」等，或任务包含多个可验收阶段且框架支持 subagent 时使用。

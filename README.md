# verified-step-loop

循环执行检验工作流（框架无关）。把任务拆成有序 step，每步按「主 agent 规划派单 → 执行 agent 实现 → OCR 独立评审 → 主 agent 核实裁决」闭环：只有主 agent 核实 OCR 评论与验收标准后确认 **PASS** 才进入下一步，**FAIL** 就带证据回到执行 agent 修复并重新 OCR 评审，循环直到通过；PASS 后由主 agent 使用 `gac` 生成 Conventional Commit 并提交推送。

## 特性

- **一步一闭环**：执行 → OCR 评审 → 主 agent 核实裁决 → PASS 才进入下一个 step，不合并、不跳过。
- **职责分离**：主 agent 负责规划、运行 OCR、核实裁决、台账与提交推送；执行 agent 只负责实现，不评审自己、不提交、不推送；OCR 以独立模型 / provider 评审 diff，所有点评都必须由主 agent 亲自核实（读码 / 复现），区分已证实阻塞项与误报。
- **OCR 代码评审**：评审阶段使用 [open-code-review](https://github.com/alibaba/open-code-review)（`ocr review`）；原生 provider 不可用时经用户同意改用 delegate 模式。
- **gac 提交推送**：评审 PASS 后由主 agent 使用 [gac](https://github.com/lazhenyi/git-auto-commit) 提交推送（`gac -y --push`），提交或推送失败不算完成。
- **跨框架适配**：支持 pi、Claude Code、Codex 及其他 agent 框架（执行形态 A / B / C 自动降级）；评审不依赖评审子代理。

## 结构

```
SKILL.md                          # 主流程与铁律
references/
  briefs.md                       # 执行 brief 模板、OCR 评审与裁决记录、台账模板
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
- 执行阶段若框架支持执行子代理则优先使用；无 subagent 时按 skill 内形态 B / C 降级。

## 触发场景

当用户要求「循环执行检验」「分步执行、每步验收」「做完一步检验一步，通过再下一步」「step by step 验证」等，或任务包含多个可验收阶段且框架支持 subagent 时使用。

# Agy CLI · MCP Server

遵循同级 [AGENTS.md](AGENTS.md) 的公共约定。若上下文缺失，先从当前项目根读取该文件。工作区或规则来源不明时，按[初始化指南](PROJECT_SETUP.md#agy-cli-工作区规则)核对后再操作。 按[流程精简与验收成本控制](openspec/specs/engineering-practices/spec.md#requirement-单人全栈开发模式下的工程流程精简与验收成本控制)集中审阅，引用有效证据，临时资源按生命周期交接。模板先查版本，按需详查。

项目根目录默认保持最新 `dev`。从最新 `dev` 建 `feature/*`，合并后按[工作区收尾](openspec/specs/git-collaboration/guide.md#工作区与工作树收尾)核查占用、独有提交及本地文件（含忽略项）。创建方按授权回收，存在遗失风险时先验证恢复。安全时返回 `dev`，受阻则保留现场并交接。

启用 Beads 远端同步时遵循 [AGENTS.md](AGENTS.md)。与公开仓库同步的内容必须可公开，工程 PR 和清理均排除 [Dolt 专用引用](openspec/specs/git-collaboration/guide.md#beads-原生引用与同步)。

默认长期保留 `dev` 和 `main`。按[分支清理规则](openspec/specs/git-collaboration/guide.md#已合并功能分支自动清理机制)分别核验本地和远端的工作、依赖及授权。仅合并不含删除，明确预授权范围内无需再问。仅暂停有疑点的对象，复扫并报告。历史批量清理先确认清单和试恢复。

涉及 Windows 安装器或维护路径时先读[Windows 安装维护主规范](openspec/specs/windows-installer/spec.md)，按 AGENTS.md 选读本地附件与 [ADR-002](openspec/specs/windows-installer/ADR-002-windows-installer.md)，核实服务器配置来源、维护等级和匹配的操作回执。独立验证 MCP 发现，随附技能另验。按 AGENTS.md 的发行信任要求核实实际 Host 和普通账号的执行路径。本地自助安装默认双击 EXE，核对状态对应的操作、拒绝提示及删除下载件后的离线恢复。内部默认验证独立工作站，不能假设已集中下发工具或证书。终端可用不能代替 Host 实测。遇阻保留脱敏提示并停止，不自行放宽安全策略。采用[公共安装模板](openspec/specs/windows-installer/inno-setup/README.md)时，构建端锁定正式基线 Inno Setup 7.1.1 x64，引用同版 `setup.iss`。不得发布示例或以入口安装成功代替业务复验。

核对项目根的 [writing-guards](.agents/hooks.json)。CLI 用 `/hooks` 查看注册，App 在本地受信工作区单独验证。`write_file`、`edit_file` 以 `PostToolUse` 写后复核为主，不依赖 `PreToolUse` 辅助提示送达。未读完当前两份规范时立即补读，主动纠正授权范围内的明确问题并显式复验。合规不重写，无进展时停下并报告。

- `MANUAL.md`（含本地实施副本）写后按 [手册指南](openspec/specs/manual-writing/guide.md#手册写入与校验)对每个实际文件显式校验。
- `SKILL.md` 写后检查自动校验结果，再复核行为。失败时修复并[显式复验](openspec/specs/skill-writing/guide.md#1-写入与校验)。
- 终端写入、Hook 未生效或反馈缺失时执行相同的读写流程。缺少校验命令或有效结果时报告并暂停交付。

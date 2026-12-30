# 工程模板接入与维护决策

本次是存量迁移，分支为 `feature/project-setup`，起点为 `9e3eb62bb90b02fdc6f5e0aa84893cc4400c0a1a`。不迁移 MCP 业务代码，不改变用户安装和任务库。

## 来源与实施边界

- `tsyecommercialdesigner-cloud/zhenzhen-gptimage2.6-mcp` 为公开仓库，默认分支 main，保留 SHA-1。根提交 `0cbb48e4e2bb1a86819214c892f2d172decc4d1e` 已含业务源码，GitHub 未记录模板来源。
- 比对私有模板 `tsyecommercialdesigner-cloud/mcp-server-template` 的 `c5fc662e26ac567f0f1bcca9b4e6b907129bf81563c892bf5f08fe354369272f`。迁入文件按 LF 规范化后与该快照相符，项目 .gitignore 单独合并。已核对两份工作流、三份脚本、两份规则及 windows-installer 全部 11 个文件。该快照仅作迁移参照，无法证明建仓历史，保留 `revision: null`。本次迁移按维护者对公开目标仓库的推送与 PR 授权执行。
- OpenSpec 2.0.0 使用 `openspec/config.yaml` 的 spec-driven。保留 .agents、.claude、.codex 入口及原有 OpenSpec 技能。三个 Hook 配置仅核对文件，不宣称已受信或在各宿主触发。未接入 Beads、业务 Skills 或 JS 应用。

## 原有规则逐项核对

以起点提交中的 [工程规范](../openspec/specs/engineering-practices/spec.md) 和 [手册规范](../openspec/specs/manual-writing/spec.md) 为清单。业务规范及历史验收原文保留。

| 原工程条目 | 接入结果 |
|---|---|
| 规范与变更追溯 | 保留预期、实际与修复的边界 |
| 架构决策与兼容性 | 保留 design.md 内 ADR、SDK 与 Host 分开验证 |
| 依赖与检查可复现 | 保留锁定安装，日常启动不更新依赖 |
| 分层验证与证据 | 区分隔离测试、协议、Host、供应商 |
| 首次 Host 联调前确认配置 | 仅需要改文件时首次确认，后续字段不变可沿用 |
| 发布版本的 Host 验收环境 | 正式安装、指定配置目录和实际会话，隔离结果单列 |
| 测试资源及证据保留 | 真实原件和脱敏账本在被忽略的 .cache/，结论进仓库，独占临时资源收尾 |
| MCP 契约与信任边界 | 服务端校验，描述不授予权限 |
| 副作用与恢复 | 授权、收费、幂等、未知不重发 |
| 结果来源与响应预算 | 保留任务定位、分页与部分失败 |
| Git 与合并验证 | 保留忽略规则正反例及合并差异核验 |
| 分支职责与单人审查 | 由 [Git 协作规范](../openspec/specs/git-collaboration/spec.md) 承载，保持单人审查与两阶段 PR |
| 分阶段 CI 与发布验收 | 采用四级触发，替代纯文档跳过本层、main PR 全量构建和合并后 push 验证。保留候选追溯与单次发布 |
| CI 工作流安全 | 保留只读权限、固定 Action 提交、凭据扫描与失败停止 |
| 版本发布与恢复 | 保留发布前目标命令、回滚兼容校验。发布后回填本地实施副本，按授权延迟合入 |

手册原十条分别保留成员文档职责、原十节内容覆盖、项目元数据、可复制示例、安装及凭据优先级、三 Desktop 实际验收、DSH 双代理绕过变量、能力与副作用、升级回滚和验收证据。按[指南](../openspec/specs/manual-writing/guide.md#六类操作的十项覆盖清单)映射到六类操作。保留 codeproxy、Windows Sandbox 的适用范围、GIF 原件与预览区别。已发布 v0.1.9 手册不因迁移改写。

## 本地验证和远端门禁

从仓库根目录运行 PowerShell 7.4+，本地使用 uv 0.14.0、受管 CPython 3.12.14 x64 和锁文件。CI 用隔离工具目录，Node.js 24.24.0 仅供工具使用。以下为本次本地检查结果，命令均退出 0。

| 检查 | 结果 |
|---|---|
| `pwsh -NoProfile -File scripts/ci/dev.ps1` | 单元 71、组件 77 通过，覆盖工作流及规则、配置、调度、仓储、恢复与模拟供应商 |
| `pwsh -NoProfile -File scripts/ci/main.ps1` | 契约 34、集成 15 通过。真实 FastMCP stdio 客户端、共享后台、恢复、队列和 Windows ACL。按平台排除 1 个 POSIX chmod 用例 |
| `openspec validate --specs --strict`、`uv lock --check` | 17 份规范通过，锁文件未改变 |
| `pwsh -NoProfile -File scripts/ci/check-manual.ps1` | 根手册和隔离模拟副本的命令语法及三种配置格式通过，不执行成员命令 |
| `ruff format --check scripts/ci`、`ruff check scripts/ci`、`uvx --from pyright==1.1.407 pyright --pythonpath .venv/Scripts/python.exe scripts/ci` | Ruff 0.16.5 与 Pyright 检查新增 CI Python 代码，未对旧业务代码批量格式化 |
| 隔离 `uv build --no-create-gitignore` 和 `scripts/ci/packages.py inspect` | 验证只交付 wheel 和 sdist、四版 SQL 及源包锁文件。模拟 .local/manuals/ 副本未入包。默认构建多出的 .gitignore 已通过构建参数排除 |

仅 PR 运行 `quality`，合入后复核提交与文件树。旧 related_tests.py、verify_merge.py 留作历史参考，不接入新工作流。第四层仅从 main 手动调度，核对普通合并、第三层原件、标签与目标版本。保留默认令牌 ACL 和用户所有者令牌回归，锁定旧版提交 `f62b9760757247ec93b1f9d18bb431293bbeac77`。检查同批附件、独立安装 wheel、源码包升级回滚与全量测试，正式放行另行授权。

GitHub Actions 已启用。迁移前 dev 和 main 均无生效规则。[PR #27](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-gptimage2.6-mcp/pull/27) 首轮发现 Windows 工具路径比较及调度测试冷启动问题，修正路径规范化和在途测试前置条件，未改生产超时或重试。[第二层验收](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-gptimage2.6-mcp/actions/runs/52709960871) 在候选 c8ddef60e98694affd36d796e350089e7fc89d31 通过，单元 71、组件 77。

按维护者授权启用本仓库 [dev Ruleset 30875289](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-gptimage2.6-mcp/rules/30875289)。已回读规则及实际覆盖，仅匹配 dev，强制 PR、最新基线和 GitHub Actions（15368）的 quality，禁止删除和强推，无绕过，额外批准数为零。更新本记录后以 PR 最新候选和检查结果判定放行，阻断及复核证据见 PR。main 仍待单独授权，按 [分阶段配置](../PROJECT_SETUP.md#分阶段配置) 接入。
main 发布流程须选择普通 merge，squash 或 rebase 无法提供双亲证据。未执行第四层、正式发布、真实 Desktop 或收费请求。

## 生命周期决策

| 项目 | 当前边界与待办 |
|---|---|
| 支持与渠道 | Windows x64，Codex Desktop、Claude Desktop Cowork、DeepSeek Harness Desktop。以正式 GitHub Release 为准。现行安装使用 Git、uv 和 GitHub API，未验证免 API 交付、EXE 或全离线安装。设备清单及支持期限待维护者确认 |
| 维护等级与成本 | L3。持久任务、数据库迁移和多 Host 共用后台使错误恢复可能重复计费。复用现有锁、快照和离线回滚用例，每个新增来源版本需单独核实。缺少自包含独立维护工具，需另行设计与验收，现有脚本不证明 L3 达标 |
| 目录与归属 | 默认 D:\MCP\zhenzhen-gptimage2.6-mcp，成员保有配置、SQLite、原件和导出目录。维护备份须与安装分离。不向 Host 分发开发用 Skills |
| 兼容与恢复 | v0.1.2 到候选的隔离路径已接入第四层，尚未对本次候选执行。v2→v3、v3→v4 等为内部 schema 步骤，不据此承诺所有历史版本可直升。其他来源未经验证不切换。恢复前核实一致性和新增写入，保留新数据及已验证旧快照，未知提交不重发 |
| 停机与退出 | 维护者确认停机窗口、停止接入与共享后台、核查在途任务与锁后再变更。复验协议和原件再重启各 Host。默认保留配置、数据和备份，彻底删除另行授权，保留期限待确认 |

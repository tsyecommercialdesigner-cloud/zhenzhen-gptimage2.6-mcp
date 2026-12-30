# Windows 工作站运行环境兼容矩阵

配合[逐台部署手册](IT-MANUAL.md)使用。先按[项目需求](#项目运行环境需求表)选组件，核对基线，最后填写[部署检查表](#工作站部署检查表)。默认使用独立工作站。集中管理仅在实际启用时参考[附录 C](IT-MANUAL.md#附录-c-集中管理可选)。

## 工具链版本基线

以下是 [ADR-001](ADR-001-runtime-toolchain.md) 的默认选型与核对要点。**具体设备组合尚待实测和批准。** 安装与回退均须满足项目声明、当前安全要求和已有授权。

| 组件 | 默认版本或来源 | 使用前核对 |
|---|---|---|
| Windows 与 Host | [受支持的 Windows](https://learn.microsoft.com/windows/release-health/) 和项目指定 Host | 系统构建、架构、补丁、账号、实际执行位置及权限 |
| PowerShell | 仅在需要时另装[受支持的 PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/powershell-support-lifecycle) | 宿主路径、脚本兼容性及有效策略 |
| uv | [0.14.0](https://github.com/astral-sh/uv/releases/tag/0.14.0) | 已有版本按项目实测兼容范围、锁格式、参数和可用构建核对。联网时核实包源或代理证书链，0.14.0 在 Windows 默认使用系统证书库 |
| CPython | `3.12.14`，由 uv 管理 | 精确补丁版本、解释器路径、架构、原生扩展及虚拟环境 |
| NVM for Windows | [2.0.1](https://github.com/nvm-windows/nvm/releases/tag/v2.0.1) | 安装账号、作用域、选版及切换对其他项目的影响 |
| Node.js | [24.24.0](https://nodejs.org/en/blog/release/v24.24.0)，由 nvm 管理 | [发行摘要](https://nodejs.org/dist/v24.24.0/SHASUMS256.txt)、实际路径、架构、模块加载和适用的网络调用 |
| npm | 所选 Node.js 配套版本，按实记录 | 来源、全局前缀、包源及安装权限 |
| 普通版 pnpm | [11.25.0](https://registry.npmjs.org/pnpm/11.25.0)，通过 npm 安装 | 核对实际入口、Node.js 兼容性、锁格式与冻结安装 |

**安全复核。** 结合[Python 支持期](https://devguide.python.org/versions/)、[uv 证书更新](https://github.com/astral-sh/uv/releases/tag/0.13.4)、CPython [3.12.15](https://www.python.org/downloads/release/python-31215/) 和 [3.12.16](https://www.python.org/downloads/release/python-31216/) 修复，以及 [Node.js 支持状态](https://nodejs.org/en/about/previous-releases)和[安全公告](https://nodejs.org/en/blog/vulnerability/december-2026-security-releases)复核实际构建。原 Node.js `24.21.0` 不用于新增部署。安全风险未解决、已撤销或超出支持范围时暂停部署及回退，按[升级步骤](IT-MANUAL.md#5-日常升级与版本切换)处理。不得自动改用最新版本。

## 项目运行环境需求表

按运行位置与实际依赖选择，可组合。例子只说明需要核对的内容。按项目版本引用发行说明中的精确要求、排除项、输入输出权限、网络及恢复条件。

| 项目或交付形式 | 需要准备 | 可跳过 |
|---|---|---|
| 纯指令技能或由 Host 执行 | 目标 Host、必要资源和实际调用权限 | 额外的本地解释器和包管理器 |
| 自包含技能、应用或独立维护工具 | 匹配系统与架构的完整包、必要系统组件及可信恢复材料 | 为包内组件另装全局副本 |
| 本地 Python 项目 | uv 准备精确解释器，按 `uv.lock` 隔离依赖 | 日常入口可直接启动时无需调用 uv |
| 已构建的 Node.js 项目 | nvm 准备 Node.js，核对入口和随包依赖 | 依赖已齐时无需 pnpm、编译器或现场构建 |
| 需在本地准备 Node.js 依赖 | 按基线准备 Node.js 与配套 npm，按项目锁选普通版 pnpm 或原有 npm 流程 | 已有 npm 项目不必迁移锁文件 |

若沿用旧记录，环境 L0 表示基础系统和 Host，L1 为 Python，L2 为 Node.js，两者可并存。环境 L3 仅供开发等岗位使用。MCP 维护等级另按项目判定，本表不替代升级来源与迁移路径验收。

## 工作站部署检查表

可复制下表或直接引用现有记录。单台设备填写必要项，未使用的组件标注“不适用”。同一组合的安全复核、试点和恢复证据可共用。未验证的必要项不得填通过。

| 检查项 | 通过条件 | 实测值或记录 |
|---|---|---|
| 设备与项目 | 已确认日期、维护者、设备代号、项目版本、渠道和账号类型 | 待填 |
| Windows 与 Host | 版本、构建、架构、权限和执行位置符合要求 | 待验 |
| 文件来源与策略 | 实际收到的文件与可信版本、摘要一致，按[附录 B](IT-MANUAL.md#附录-b-windows-安全与执行策略)核实标记、签名和提示 | 待验 |
| uv 与 Python | 版本、路径、项目虚拟环境与实际导入正确 | 待验 |
| nvm、Node.js 与 npm | 选版、运行时路径、架构、配套 npm 版本与前缀正确 | 待验 |
| pnpm | 版本、入口、包源和项目锁匹配 | 待验 |
| 普通账号实际调用 | 重开 Host 后技能生效或 MCP 完成协议发现和安全调用，旧项目可用 | 待验 |
| 更新与恢复 | 本机有可用退路，关联同组合的更新、受阻保护、断网恢复及卸载结果 | 待验 |
| 交付结论 | 记录安全复核、试点结果、批准人及范围、限制和复核期限 | 待评估 |

记录保留脱敏路径和证据编号即可。区分试点、已批准、暂停和退役。组件、签名、渠道或策略变更时保留原版本与恢复结论，补验受影响的组合。仅在出现异常、证据不足或合规要求时追加专项检查。

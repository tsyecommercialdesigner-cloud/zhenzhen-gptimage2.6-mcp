# Windows 工作站运行环境部署及维护手册

供获授权的维护者逐台配置员工电脑。默认在员工自己的 Windows 会话中操作。按项目 `MANUAL.md` 和[项目需求表](compatibility-matrix.md#项目运行环境需求表)选组件。下文以 ADR-001 默认版本为例。安装或切换前先查[基线及安全复核](compatibility-matrix.md#工具链版本基线)，只有项目兼容且获准的组合才能使用。

| 这次要做什么 | 从哪里开始 |
|---|---|
| 安装纯指令技能、由 Host 执行的技能或自包含包 | [检查工作站](#1-部署前检查)后直接[验收](#4-工作站环境验收) |
| 准备本地运行时 | 先检查已有环境，再按需选[Python](#2-python-环境安装与配置)、[Node.js](#3-nodejs-环境安装与配置)或两者 |
| 更新或修复已有安装 | 先看[升级与回退](#5-日常升级与版本切换)或[故障排查](#6-故障排查)，保留原入口和数据 |

## 1. 部署前检查

### 确认账号和已有工具

在可信空目录新开 PowerShell，逐段执行。外部命令失败时立即查看 `$LASTEXITCODE`，查明原因后再继续。仅在确需且获授权时提权，完成后回到员工账号。

```powershell
whoami
Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber, OSArchitecture
Get-PSDrive -PSProvider FileSystem | Select-Object Name, Free
Get-Command uv, python, py, nvm, node, npm, pnpm, pwsh -All -ErrorAction SilentlyContinue |
    Select-Object Name, CommandType, Source, Path
```

- 核对 Windows 支持期、补丁、架构、Host 版本和写入权限。脚本若在远程或宿主沙箱执行，先核对那里的能力，不在员工电脑上补装运行时。磁盘须能同时容纳新旧版本、临时文件和备份。
- 找到多个入口时，先查 Host 配置、WindowsApps 别名和 PATH 顺序。未列出时再查已知安装目录。已有环境满足项目声明且来源可信时，直接验证入口并跳到第 4 节。不要覆盖其他项目的安装。
- 确认项目要访问的下载站、包源和代理。断网交付须提前备齐已验证的应用、运行时、依赖及恢复材料。缺件时停止，不临时换源或关闭 TLS 校验。

### 核对下载文件

从正式发布页、受控共享目录或维护者处取得同批原件。先从独立可信的发行记录确认版本、文件名、发布资格和预期 SHA-256，再检查收到的文件。

```powershell
$File = Read-Host '输入文件的完整路径，不带引号'
Get-FileHash -LiteralPath $File -Algorithm SHA256
```

摘要必须一致。ZIP 核对原包后再按指定方式解压，复核实际入口。包管理器下载沿用其内建校验和获准来源。签名要求见[附录 B](#附录-b-windows-安全与执行策略)。来源不明、签名异常或结果不符时暂停，保留原安装。下文命令中的路径均需先核实，换窗口后重新设置所需变量。

## 2. Python 环境安装与配置

### 2.1 准备 uv

已有兼容的 `uv.exe` 时直接复用。新装从 [uv 0.14.0 官方发行页](https://github.com/astral-sh/uv/releases/tag/0.14.0)选择 `uv-x86_64-pc-windows-msvc.zip`（x64）或 `uv-aarch64-pc-windows-msvc.zip`（ARM64）。按第 1 节核验后解压到员工账号专用的固定目录，例如 `%LOCALAPPDATA%\Programs\uv`。找到实际的 `uv.exe`，无需改系统 PATH。

```powershell
$UvExe = Read-Host '输入已核验的 uv.exe 完整路径'
& $UvExe --version
& $UvExe python dir
& $UvExe python find --system --managed-python --no-python-downloads 3.12.14
```

按默认基线新装时应显示 `uv 0.14.0`。若最后一条返回已安装的目标解释器路径，直接跳到 2.3。仅确认缺少该版本时进入 2.2。出现权限、路径或参数错误时先排错。

升级到 uv 0.14.0 时保留原缓存。内容寻址仅对新缓存的 wheel 去重，来自不同包源的相同 wheel 只存一份。文件系统支持硬链接时，不同 wheel 还可共享相同文件。用 `& $UvExe cache dir` 查看缓存位置。缓存与项目环境跨盘时，安装可能回退到复制，升级不会自动回收旧缓存空间。

### 2.2 安装缺少的 Python

先确认当前 uv 的内置清单有目标架构的 CPython 构建。确认来源和下载权限后才执行安装。

```powershell
& $UvExe python list 3.12.14 --only-downloads --offline
```

```powershell
& $UvExe python install 3.12.14
if ($LASTEXITCODE -ne 0) { throw 'Python 安装失败，请核对构建清单和下载来源。' }
& $UvExe python find --system --managed-python --no-python-downloads 3.12.14
```

### 2.3 验证 Python

```powershell
$PythonExe = Read-Host '输入上一步找到的 python.exe 完整路径'
& $PythonExe -I -B -c "import sys,struct; print(sys.executable, sys.version.split()[0], struct.calcsize('P')*8, sys.base_prefix)"
```

确认显示 `3.12.14`，路径和位数符合项目要求。让项目按 `uv.lock` 准备独立虚拟环境。核对实际入口使用的基础解释器。多个项目可复用 uv 和基础解释器，不共用可写虚拟环境。

## 3. Node.js 环境安装与配置

### 3.1 准备 NVM for Windows

已有兼容入口时跳过安装。否则在 [NVM for Windows 2.0.1 官方发行页](https://github.com/nvm-windows/nvm/releases/tag/v2.0.1)按架构选 `nvm-2.0.1-x64-setup.exe` 或 `nvm-2.0.1-arm64-setup.exe`。核对摘要及签名后在员工账号安装社区版，使用该用户的 LocalAppData。重开 PowerShell。

```powershell
$NvmExe = Read-Host '输入已核验的 nvm.exe 完整路径'
& $NvmExe --version
& $NvmExe list
```

核对版本 `2.0.1` 和已安装清单。已有其他 Node.js 安装或项目依赖旧版时，先按[第 5 节](#5-日常升级与版本切换)确认能恢复。

### 3.2 安装并选择 Node.js

已装目标版本可跳过第一段，当前已选用时也跳过第二段。

```powershell
& $NvmExe install 24.24.0
```

```powershell
& $NvmExe use 24.24.0
```

重新打开终端，核实 `node` 和与它配套的 `npm`。确认解析到的文件可信后再运行。

```powershell
Get-Command node, npm -All | Select-Object Name, Source, Path
```

```powershell
node -p "JSON.stringify([process.execPath,process.version,process.arch,process.versions.modules])"
```

应显示 `v24.24.0` 和预期架构。分别在项目目录与 Host 实际工作目录核实版本，排除目录选版或旧路径干扰。

### 3.3 按需安装普通版 pnpm

仅运行依赖齐备的构建产物时跳过本节。需要 pnpm 时先核对配套 npm、全局安装位置和包源。

```powershell
npm --version
npm prefix --global
npm config get registry
Get-Command pnpm -All -ErrorAction SilentlyContinue | Select-Object Name, Source, Path
```

已有符合要求的普通版 pnpm 时跳过安装命令，直接验证。遇到其他版本管理器、独立版 pnpm 或 Corepack 占用入口，先排查，不强行覆盖。确认缺少且允许安装时才执行下列命令。

```powershell
npm install --global pnpm@11.25.0
```

确认 pnpm 指向刚核对的 npm 全局目录后，再验证版本与存储路径。

```powershell
Get-Command pnpm -All | Select-Object Name, Source, Path
```

```powershell
pnpm --version
pnpm store path
```

期望 `11.25.0`。由项目按 `pnpm-lock.yaml` 冻结安装，已有 npm 项目保留 `package-lock.json` 和 `npm ci`。不让 pnpm 接管 Node.js 选版，不让员工安装编译器。

## 4. 工作站环境验收

退出并重新打开员工日常使用的 Host，使用普通账号按项目手册安装或启动。按适用项目完成下面的检查，在[工作站部署检查表](compatibility-matrix.md#工作站部署检查表)记下结果。

- **Agent Skills**　确认加载的是目标版本。执行一次代表性任务，检查输出与实际脚本路径。纯指令技能只验 Host 中的行为。
- **MCP Server**　确认初始化、能力发现和一次安全调用成功，配置、状态和产物位置正确。避免真实收费或不可逆操作。
- **共用环境**　复测受影响的旧项目和原生扩展。重开 Host 后仍能调用，无额外登录、隐式下载或意外切换。公开固定版本维护无需 Git、GitHub 账号、令牌或 GitHub API。

同一支持组合可先在一台干净工作站验证真实接收、安装、更新、断网恢复、卸载和拒绝路径。其余同配置电脑复用该记录，逐台核对版本、入口及实际调用。新架构、Host、渠道、签名或策略变化时补验差异。故障注入只在隔离副本进行。

## 5. 日常升级与版本切换

1. **先留退路。** 记录当前准确版本、实际路径、npm 全局前缀和受影响项目。保留原包、锁定依赖、配置、必要数据及可信离线恢复材料。确认现行策略仍允许原版恢复。无可行退路时暂停切换。
2. **查安全状态。** 对照[工具链版本基线](compatibility-matrix.md#工具链版本基线)和项目声明，优先处理安全修复。发现已撤销、失去支持或未解决的风险时暂停相关部署和回退，必要时隔离现用版本。用经验证的精确版本，禁止自动追踪 `latest` 或 `lts`。
3. **一次改一组。** 退出相关 Host，停止写入。Python 用 uv 并存安装，按锁重建项目环境。Node.js 用 nvm 选版，复查 npm 前缀、pnpm、Host 路径及原生模块。随包组件须由项目单独更新。按第 4 节复验。
4. **失败就停止。** 保留现场和新增数据。恢复仍获准的实际原版本、入口及依赖，再验证调用。不能安全恢复时停用受影响功能并安排修复，不反复覆盖安装。

技能默认无状态整包替换，保留定制和原包。MCP 维护 L1 保留原包和入口，L2 另保护配置和受影响的数据，L3 使用目标版本提供或绑定的自包含独立维护工具。按项目支持的升级路径验证离线恢复和数据一致性。工具链切换不能替代项目迁移或回滚。

## 6. 故障排查

| 现象 | 先查什么 | 如何处理 |
|---|---|---|
| 终端可用，Host 找不到命令 | 运行账号、工作目录、WindowsApps 别名和重名入口 | 指定已核验的稳定路径，重开 Host 后复测 |
| uv 找不到目标 Python | 用户目录、清单、架构、代理和下载权限 | 按 2.1 和 2.2 复查。没有匹配构建时暂停，保留现用版本 |
| uv 0.14.0 访问 HTTPS 时证书校验失败 | Windows 默认使用系统证书库。核对包源、代理及其根证书是否已获准并受系统信任 | 若目标站点受内置根证书信任，可在当次命令加 `--tls-ca-store bundled`，或仅为该进程设置 `UV_TLS_CA_STORE=bundled`。内置证书库通常不含企业私有根证书，禁止关闭校验 |
| 切换 Node.js 后 pnpm 消失或版本不符 | 配套 npm、全局前缀、目录选版、旧启动器 | 按 3.2 和 3.3 复查，在正确作用域恢复普通版 |
| 提示未签名、禁止执行或信誉警告 | 入口文件、签名、有效策略和来源标记 | 按[附录 B](#附录-b-windows-安全与执行策略)核验。未解决时停止执行 |
| 下载失败或离线回退受阻 | 软件源、TLS、代理、本地依赖、旧版信任材料 | 补齐已核验材料后重测，不能绕过验证或擅自联网 |

排查只记录版本、失败步骤、错误码及脱敏路径。不要转发凭据、完整环境变量或业务数据。

## 7. 卸载与环境清理

先停用 Host 中的项目，按项目手册卸载，仅移除该项目拥有的文件。保留或移交业务数据，按授权撤销不再使用的凭据。

确认其他项目、账号和回退流程均不再需要后，才可在原作用域退役共用组件。用 uv 按精确版本移除 Python，用配套 npm 移除不用的 pnpm，再用 nvm 移除不用的 Node.js。最后按需卸载管理工具。保留可用的恢复来源，勿整目录清空共享缓存。复查剩余项目及 Host。

## 附录 A 工具链版本基线

[ADR-001](ADR-001-runtime-toolchain.md)规定默认选型。[兼容矩阵](compatibility-matrix.md#工具链版本基线)列出版本、复核依据和适用条件。默认版本仍需安全复核和实测。工具链版本与项目维护等级分别判断。

## 附录 B Windows 安全与执行策略

不要求建立证书服务或采购商业证书。静态内容核对可信记录和包摘要。成员使用的 PowerShell 脚本、公开发行的 EXE 和 MSI 优先签名，未签名须有政策允许的替代信任依据和实测结果。策略、平台或发行承诺要求签名时必须满足。应用、维护与恢复入口分别检查。

在实际使用的 PowerShell 中检查下载包及解压后的入口。末条只查询支持 Authenticode 的文件。

```powershell
$File = Read-Host '输入待检查文件的完整路径，不带引号'
Get-ExecutionPolicy
Get-ExecutionPolicy -List
Get-Item -LiteralPath $File -Stream Zone.Identifier
Get-AuthenticodeSignature -LiteralPath $File | Select-Object Status, SignerCertificate, TimeStamperCertificate
```

- `Zone.Identifier` 是常见下载来源标记。区分存在、未找到和无法读取。缺少标记不能证明可信。
- `RemoteSigned` 检查来自 Internet 的脚本，`AllSigned` 也要求本地脚本签名，`Restricted` 禁止脚本执行。核对实际调用的包装脚本。
- 对签名文件确认 `Valid`、预期发布者、代码签名用途、证书链及适用的时间戳和吊销状态。签名异常时停止。断网恢复缺少必要信任材料时保留现状。
- 签名有效仍可能遇到 SmartScreen、Defender 或应用控制拦截。使用获准且实测的入口，禁止强行运行、降低策略、关闭防护、批量解除标记或要求成员自行信任证书。

## 附录 C 集中管理（可选）

已有集中管理平台时，可复用软件中心或 Intune。按供应商许可选择部署介质，确认设备与用户作用域、代理、可信来源和证书配置。限制设备级工具目录的写权限，私钥留在受控签名环境。

先小范围试点，分别验证部署身份和员工会话，按第 4 节验收后分批推广。策略阻断、关键调用或恢复失败时暂停后续批次。独立工作站可跳过本附录。

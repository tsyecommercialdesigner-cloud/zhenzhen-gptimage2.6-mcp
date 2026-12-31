# zhenzhen-imagegen-mcp 安装与使用（v0.2.1 源码版）

以 [v0.2.1 正式发行页](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/tag/v0.2.1) 为准。页面不可用或仍为预发布时请停止。v0.1.9 请使用[原版手册](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/blob/v0.1.9/MANUAL.md)。此页仅供维护者核对 Git 源码安装和 CLI 兼容性。Windows 单文件交付请使用[根手册](../MANUAL.md)。严禁在 v0.2.0 EXE 安装目录执行源码升级或覆盖文件。GitHub 仓库已更名，已有安装保留原目录及 Host 别名。由维护者协助安装与恢复，成员不需自行处理备份或安全策略。遇发布者不符、策略阻止、文件冲突或版本不一致，请停止并联系维护者。

## 1. 环境准备

本服务运行在本机，通过 stdio 连接 Agent；不需要另行部署 HTTP 服务。准备 Windows、Git、uv（开发验证使用 0.14.0）、Python 3.12.14、可访问 GitHub 和 PyPI 的网络，以及 选定图像服务的有效密钥。uv 可按项目 `.python-version` 下载精确 Python。Claude / Codex / DSH 的登录或对话模型渠道与本服务的图像供应商密钥分别配置。

| 项目 | 值 |
| --- | --- |
| 项目目录 | `D:/MCP/zhenzhen-imagegen-mcp` |
| 仓库 | [zhenzhen-imagegen-mcp](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp) |
| 包名 / Python 模块 | `zhenzhen-imagegen-mcp` / `zhenzhen_imagegen` |
| 命令 / Host 别名 | `zhenzhen-imagegen` / `zhenzhen-imagegen-mcp` |
| 服务名称 / 传输 | `zhenzhen-imagegen-mcp` / 本地 stdio |
| 默认 apiSeedanceNz | `https://api.seedance.nz` / `ZHENZHEN_IMAGE_API_KEY` |
| 兼容 aiT8starOrg | `https://ai.t8star.org` / `ZHENZHEN_GPTIMAGEGEN_API_KEY` |
| 运行依赖 | FastMCP 2.14.7、MCP SDK 1.30.0；以锁文件为准 |

先在 PowerShell 检查工具；若 `uv` 无法发现，请安装 uv 并确保 Desktop 进程的 PATH 可以找到它：

```powershell
Get-Command git, uv -ErrorAction Stop | Select-Object Name, Source
uv --version
git --version
```

## 2. 项目初始化

### 首次安装

以下可从任意 PowerShell 目录执行；若目标目录已存在，命令会停止，请使用第 5 节升级步骤。不会覆盖已有文件或配置。

```powershell
$ErrorActionPreference = 'Stop'
$ProjectDir = 'D:/MCP/zhenzhen-imagegen-mcp'
$Release = Invoke-RestMethod 'https://api.github.com/repos/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/tags/v0.2.1'
if ($Release.draft -or $Release.prerelease -or $Release.tag_name -cne 'v0.2.1' -or $Release.target_commitish -notmatch '^[0-9a-f]{40}$') { throw '正式 Release 或完整提交不可用。' }
$ExpectedCommit = $Release.target_commitish
if (Test-Path -LiteralPath $ProjectDir) { throw '安装目录已存在，请使用升级步骤。' }
New-Item -ItemType Directory -Path (Split-Path -Parent $ProjectDir) -Force | Out-Null
git clone --branch v0.2.1 --single-branch 'https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp.git' $ProjectDir
if ($LASTEXITCODE -ne 0) { throw '克隆失败。' }
$ActualCommit = git -C $ProjectDir rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $ActualCommit -cne $ExpectedCommit) { throw '标签提交不匹配，停止安装。' }
uv --directory $ProjectDir sync --locked --no-dev
if ($LASTEXITCODE -ne 0) { throw '安装依赖失败。' }
```

独立 `.venv` 由 uv 创建；日常启动使用 `--no-sync`。项目通过 GitHub Releases 发布，不需要成员下载 ZIP。

### 设置密钥

下面仅在 `.env` 不存在时复制空模板，然后打开编辑器；不会读取或打印密钥。

```powershell
$ProjectDir = 'D:/MCP/zhenzhen-imagegen-mcp'
$EnvPath = Join-Path $ProjectDir '.env'
if (-not (Test-Path -LiteralPath $EnvPath)) {
  [IO.File]::Copy((Join-Path $ProjectDir '.env.example'), $EnvPath, $false)
}
notepad.exe $EnvPath
```

默认使用 apiSeedanceNz，在文件中填写 `ZHENZHEN_IMAGE_API_KEY=你的密钥`。仅沿用 aiT8starOrg 时保留 `ZHENZHEN_GPTIMAGEGEN_API_KEY` 并设置 `ZHENZHEN_DEFAULT_PROVIDER=aiT8starOrg`。两种服务的密钥独立，不自动改投，以 UTF-8 保存；请勿把真实密钥放进配置示例、聊天、日志或 Git。`.env` 是私有文件，确保只有运行服务的用户和必要管理员可读写。已有 `.env` 保留并仅合并字段。

密钥按项目 `.env`、进程环境、Windows 用户级环境的顺序读取；只有文件或字段缺失才回退。若要使用用户级环境变量，删除 `.env` 中的密钥字段，不能保留空值。已定义为空、重复或非法时配置检查报错，不会回退。修改后须重启共享后台。

## 3. 可用性测试

在 PowerShell 检查已安装入口：

```powershell
uv --directory 'D:/MCP/zhenzhen-imagegen-mcp' run --no-sync zhenzhen-imagegen --help
if ($LASTEXITCODE -ne 0) { throw '入口检查失败。' }
```

输出应包含 `--config-dir`、`--env-file`、`--data-dir`。此命令不生图，也不验证 Host 或供应商。完成第 4 节后，在 Codex Desktop 的新会话中请 Agent 调用 `get_capabilities`；这是本地能力查询，不提交供应商生图。然后可调用 `list_tasks`、`get_task` 或 `get_image` 查询已有任务。图像生成可能收费，只有用户需要并授权时才提交。



## 4. 客户端配置

以下三种配置使用相同的 `runtime-data/shared`，因此共享任务、幂等记录、模板和队列；配置目录、密钥、限制和版本也须一致。如果需要不同历史，可分别改成不同数据目录。示例目录用于新安装；已有用户应保留实际数据目录，避免误以为旧历史丢失。所有路径均为 **运行 MCP 的本机路径**，不是 Agent 的虚拟沙箱路径。

先备份待编辑的 Host 配置，只合并本服务，保留其他服务和登录信息。示例中的 `uv` 需能从 Host 的 PATH 找到；如果客户端找不到命令，使用 `Get-Command uv | Select-Object -ExpandProperty Source` 查询绝对路径并替换 `command`。修改后完全重启对应 Desktop，在会话中检查工具发现和 `get_capabilities`。

本项目当前仅验收 Codex Desktop。其他客户端的示例供已有用户参考，无需同时配置或启动。

### Codex Desktop

在用户配置 `C:/Users/<用户名>/.codex/config.toml`（也可使用项目 `.codex/config.toml`）合并下面的表；已有同名表则修改该表，不要重复添加。

```toml
[mcp_servers.zhenzhen-imagegen-mcp]
command = "uv"
args = [
  "--directory", "D:/MCP/zhenzhen-imagegen-mcp",
  "run", "--no-sync", "zhenzhen-imagegen",
  "--config-dir", "D:/MCP/zhenzhen-imagegen-mcp",
  "--data-dir", "D:/MCP/zhenzhen-imagegen-mcp/runtime-data/shared"
]
startup_timeout_sec = 30
tool_timeout_sec = 630
```

保存后重启 Codex Desktop；CLI 可查询注册状态：

```powershell
codex mcp get zhenzhen-imagegen-mcp
```



### Claude Desktop Cowork

本机已验证的配置位置是 `%LOCALAPPDATA%/Claude-3p/claude_desktop_config.json`。在已有 JSON 的 `mcpServers` 对象中合并以下**单个服务条目**，保留其他键；如果该对象当前为空，下方完整 JSON 可直接作为文件内容。实际客户端版本的配置位置以其设置界面为准。不要用此完整示例覆盖已有其他服务。

```json
{
  "mcpServers": {
    "zhenzhen-imagegen-mcp": {
      "command": "uv",
      "args": [
        "--directory", "D:/MCP/zhenzhen-imagegen-mcp",
        "run", "--no-sync", "zhenzhen-imagegen",
        "--config-dir", "D:/MCP/zhenzhen-imagegen-mcp",
        "--data-dir", "D:/MCP/zhenzhen-imagegen-mcp/runtime-data/shared"
      ]
    }
  }
}
```

用下面命令打开当前用户的文件；文件不存在时先在 Claude Desktop 中初始化设置，不要覆盖其他配置：

```powershell
$ClaudeConfig = Join-Path $env:LOCALAPPDATA 'Claude-3p/claude_desktop_config.json'
if (-not (Test-Path -LiteralPath $ClaudeConfig -PathType Leaf)) { throw "找不到配置文件：$ClaudeConfig" }
notepad.exe $ClaudeConfig
```





### DeepSeek Harness Desktop

本机 Desktop 的配置位于 `C:/Users/<用户名>/.dsh/profiles/desktop/cordis.patch.yml`；若设置了 `DSH_HOME`，以其为根目录。文件为 YAML 顶层列表：已有其他 patch 时将下面的 `- insert:` 条目合并到同一列表；若已有同 ID 服务则修改该条目，勿重复。仅当文件内容为 `[]` 时可用下面完整示例替换。

```yaml
- insert:
    - id: mcp-zhenzhen-imagegen-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: zhenzhen-imagegen-mcp
        transport: stdio
        command: uv
        env:
          NO_PROXY: "localhost,127.0.0.1,::1"
          no_proxy: "localhost,127.0.0.1,::1"
        args:
          - --directory
          - D:/MCP/zhenzhen-imagegen-mcp
          - run
          - --no-sync
          - zhenzhen-imagegen
          - --config-dir
          - D:/MCP/zhenzhen-imagegen-mcp
          - --data-dir
          - D:/MCP/zhenzhen-imagegen-mcp/runtime-data/shared
        toolCallTimeoutMs: 630000
        failOnStartupError: true
```

打开实际 Desktop patch：

```powershell
$DshRoot = if ([string]::IsNullOrWhiteSpace($env:DSH_HOME)) { Join-Path $env:USERPROFILE '.dsh' } else { $env:DSH_HOME }
$DshConfig = Join-Path $DshRoot 'profiles/desktop/cordis.patch.yml'
if (-not (Test-Path -LiteralPath $DshConfig -PathType Leaf)) { throw "找不到配置文件：$DshConfig" }
notepad.exe $DshConfig
```



仅在使用 DeepSeek Harness Desktop 时，保存后重启该客户端，使用实际 desktop profile 确认插件运行中。DSH 的两个代理绕过字段都要保留已有其他条目，将独立的 `[::1]` 换成 `::1`，无需修改系统代理。配置、服务连接、会话调用和图片显示分别核对。新会话应能查到 30 个工具，若只看到旧工具请核对启动路径与后台版本。

## 5. 启动排障、升级与回滚

### 日常启动与后台状态

Host 通常自动启动服务。手工启动后等待 stdio 请求是正常现象，标准输出用于协议；不要把日志写入 stdout。

```powershell
uv --directory 'D:/MCP/zhenzhen-imagegen-mcp' run --no-sync zhenzhen-imagegen --config-dir 'D:/MCP/zhenzhen-imagegen-mcp' --data-dir 'D:/MCP/zhenzhen-imagegen-mcp/runtime-data/shared'
```

下面查询后台；先停止全部使用该目录的 Host 接入进程，再运行停止命令。`stopping` 表示请求已接收，必要的持久化和资源关闭可能继续；等待完成后才能升级。不同数据目录需分别检查。

```powershell
uv --directory 'D:/MCP/zhenzhen-imagegen-mcp' run --no-sync zhenzhen-imagegen status --config-dir 'D:/MCP/zhenzhen-imagegen-mcp' --data-dir 'D:/MCP/zhenzhen-imagegen-mcp/runtime-data/shared'
uv --directory 'D:/MCP/zhenzhen-imagegen-mcp' run --no-sync zhenzhen-imagegen stop --config-dir 'D:/MCP/zhenzhen-imagegen-mcp' --data-dir 'D:/MCP/zhenzhen-imagegen-mcp/runtime-data/shared'
```

`ready` 为可连接，`absent` 为未发现后台，`incompatible` 表示版本或配置不一致。Windows 后台通过 WMI 启动，并要求私有运行目录的所有者和 ACL 正确；失败时检查日志与权限，不要删除数据库或放宽访问控制。

### 升级到 v0.2.1

保留旧服务别名 `zhenzhen-gptimage2-6`、命令 `zhenzhen-gptimage`、配置目录和数据目录。多个 Host 保持同一配置。下方升级和回退示例按旧目录执行，其他安装请改为原路径。请先确认旧版队列已排空，保留配置、原件与同批 SQLite 备份。

先记录并查询未完成任务，停止所有使用安装目录和数据目录的 MCP 接入与后台；不要因停止而重发结果未知的收费请求。备份 `.env`、其权限、全部数据目录、图片及 SQLite 数据；对数据库使用 [SQLite backup API](database-maintenance.md)，保留备份及恢复所需文件。以下步骤不会替你执行备份；完成备份和停止后运行。工作树有已跟踪改动时停止，不覆盖私有文件。

```powershell
$ErrorActionPreference = 'Stop'
$ProjectDir = 'D:/MCP/zhenzhen-gptimage2.6-mcp'
$Release = Invoke-RestMethod 'https://api.github.com/repos/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/tags/v0.2.1'
if ($Release.draft -or $Release.prerelease -or $Release.tag_name -cne 'v0.2.1' -or $Release.target_commitish -notmatch '^[0-9a-f]{40}$') { throw '正式 Release 或完整提交不可用。' }
$ExpectedCommit = $Release.target_commitish
$Changes = git -C $ProjectDir status --porcelain
if ($LASTEXITCODE -ne 0 -or $Changes) { throw '工作树不干净或无法读取，请先处理。' }
$PreviousCommit = git -C $ProjectDir rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw '无法读取当前版本。' }
Write-Host "升级前提交：$PreviousCommit（请保存用于回滚）"
git -C $ProjectDir fetch origin tag v0.2.1
if ($LASTEXITCODE -ne 0) { throw '获取标签失败。' }
$TargetCommit = git -C $ProjectDir rev-parse 'refs/tags/v0.2.1^{commit}'
if ($LASTEXITCODE -ne 0 -or $TargetCommit -cne $ExpectedCommit) { throw '标签提交不匹配。' }
git -C $ProjectDir switch --detach --no-overwrite-ignore $TargetCommit
if ($LASTEXITCODE -ne 0) { throw '切换失败，请保留数据并检查。' }
uv --directory $ProjectDir sync --locked --no-dev
if ($LASTEXITCODE -ne 0) { throw '依赖安装失败，请先检查或回滚。' }
uv --directory $ProjectDir run --no-sync zhenzhen-imagegen --help
if ($LASTEXITCODE -ne 0) { throw '入口复验失败。' }
uv --directory $ProjectDir run --no-sync zhenzhen-imagegen upgrade-check --config-dir $ProjectDir --data-dir "$ProjectDir/runtime-data/shared" --json
if ($LASTEXITCODE -ne 0) { throw '预检失败，保持停机并核对备份。' }
```

重新启动 Host 并分别调用 `get_capabilities` 和已有任务查询。数据库可能跨版本迁移：v1→v2、v2→v3、v3→v4、v4→v5 时会建立相应备份；旧版不能直接读取较新的 schema。回滚前先保存升级后的数据库和图片，只有确认旧版兼容或具备经过验证的迁移前备份时，才切换回先前记录的提交并重新 `uv sync --locked --no-dev`；恢复旧备份不会带回备份之后的任务。不要使用 `git reset --hard`、`git clean -fdx` 或删除数据库绕过检查。

确认上述数据库兼容或完成经过验证的恢复后，可在服务停止状态下执行以下代码回退程序；它不会自动恢复数据库：

```powershell
$ErrorActionPreference = 'Stop'
$ProjectDir = 'D:/MCP/zhenzhen-gptimage2.6-mcp'
$RollbackCommit = Read-Host '输入升级前记录的完整提交 SHA'
if ($RollbackCommit -notmatch '^[0-9a-fA-F]{40}$') { throw '需要完整的 40 位提交 SHA。' }
$Changes = git -C $ProjectDir status --porcelain
if ($LASTEXITCODE -ne 0 -or $Changes) { throw '工作树不干净或无法读取，请先处理。' }
git -C $ProjectDir switch --detach --no-overwrite-ignore $RollbackCommit
if ($LASTEXITCODE -ne 0) { throw '代码回滚失败。' }
uv --directory $ProjectDir sync --locked --no-dev
if ($LASTEXITCODE -ne 0) { throw '回滚依赖安装失败。' }
uv --directory $ProjectDir run --no-sync zhenzhen-gptimage --help
if ($LASTEXITCODE -ne 0) { throw '回滚入口检查失败。' }
```




## 6. 状态与维护

配置目录可选 `config.toml`。以下示例限制并发和预览，修改后重启，不会授予清理或生成权限。

```toml
[concurrency]
max_generation = 4
max_unfinished = 16
[preview]
enabled = true
max_long_edge = 768
max_bytes = 524288
```

维护者可从本机核对。以下命令不请求绘图服务，空间分类为估算，深度扫描才逐件核对摘要。

```powershell
$ProjectDir = 'D:/MCP/zhenzhen-imagegen-mcp'
$Scope = @('--config-dir', $ProjectDir, '--data-dir', "$ProjectDir/runtime-data/shared")
uv --directory $ProjectDir run --no-sync zhenzhen-imagegen config-check @Scope --json
uv --directory $ProjectDir run --no-sync zhenzhen-imagegen status @Scope --json
uv --directory $ProjectDir run --no-sync zhenzhen-imagegen storage @Scope --json
uv --directory $ProjectDir run --no-sync zhenzhen-imagegen doctor @Scope --deep --json
```

`doctor` 仅在附加 `--report --output D:/MCP/imagegen-diagnostic.json` 时写入本机报告，目录须存在且不覆盖。日志在数据目录的 `logs/imagegen.log`。不要分享原始配置、凭据或数据库。

## 7. 会话使用

先请 Agent 调用 `list_providers` 核对配置，再以 `get_capabilities` 和 `get_model_info` 查看型号及例子。工具可直接调用。以下内容可复制到会话。

> 仅查询 apiSeedanceNz 的 zhenzhen-image-g-v2.6-flare，按示例说明如何生成一张蓝色杯子主图，不提交、不上传。列出我的已有任务，按原任务 ID 调用 get_image 预览第一张可用原件。

`imagegen://providers`、`imagegen://models`、`imagegen://capabilities` 提供发现信息。提示词、费用、恢复、示例分别见 `imagegen://prompt-guide`、`imagegen://cost-guide`、`imagegen://recovery-guide`、`imagegen://tool-examples`。可用 `optimize_ecommerce_prompt` 整理商品事实，或保存、列出、读取和渲染提示模板。

以下为可能收费的 `generate_image` 参数示例。每项新需求使用独立幂等键。先估价并确认上传及生成范围，明确授权后才提交。本地参考图会先上传到 apiSeedanceNz 换取临时公网链接，也可提供有效直链。估价涉及上传也需确认。

```json
{"request":{"provider":"apiSeedanceNz","model":"zhenzhen-image-g-v2.6-flare","prompt":"白底蓝色杯子主图","idempotency_key":"cup-001"},"wait":false}
```

批量用 `generate_batch` 的 `requests` 数组。用 `wait_image_tasks` 按批次或任务等待，超时可原样续查。`get_task` 可传任务 ID 或幂等键，遵循 `next_action`。超时、取消等待或状态未知均不能重发。缺少交互能力时按工具提示在同一配置和数据目录办理本机确认，仅批准已核对的计划。结案不取消上游，释放未决占用另行确认。

请先让 Agent 用 `get_model_info` 核对型号限制。apiSeedanceNz 的 NB3 低价拆层已验证 2K 三层、四层，推荐显式指定 `num_layers=4`。五层未实测，六层有两次超时记录。标准版 2K 六层已有成功样本。Seedance SVG 生成未实测，Flare 三次估价均无报价，有预算要求时请停止。aiT8starOrg 仅保留历史兼容，新版只做离线回归。

静态图 `SIZE_MISMATCH` 提醒不阻塞导出。GIF 仅预览首帧，SVG 可能无预览。原件保留动画或矢量内容。请 Agent 用 `export_image` 复制到本机绝对路径，用 `export_images` 导出同一任务整组，跨任务使用 `export_artifacts`。副本存在不代表 Cowork 已挂载该目录。已结案任务用 `inspect_closed_artifact` 检查候选，核对摘要并确认后用 `export_closed_artifact` 另存。

清理前调用 `preview_cleanup`，按日期或保留最新数量预览，再由用户确认 `authorize_cleanup` 并执行 `execute_cleanup`。删除不可撤销。`get_retention_policy` 查看 90 天清理策略，默认关闭，`set_retention_policy` 启用须授权，撤销后停止新删除。

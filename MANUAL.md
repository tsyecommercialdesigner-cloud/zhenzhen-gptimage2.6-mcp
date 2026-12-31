# zhenzhen-imagegen-mcp Windows 使用手册

适用于 Windows x64 的 v0.2.1。先确认 [v0.2.1 发行页](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/tag/v0.2.1) 已公开且未标记为预发布。若尚不可用，请停止并查看[现有正式版本](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/latest)。

## 1. 下载

下载 [zhenzhen-imagegen-mcp-0.2.1-win-x64.exe](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/releases/download/v0.2.1/zhenzhen-imagegen-mcp-0.2.1-win-x64.exe)，或从维护者领取已核验的同一文件。下载和使用图像服务需要联网。安装程序内含 Python 和依赖，无需另装 Git、uv 或 Python。此版 EXE 未签名，仅在组织策略允许且维护者核实来源后使用。维护者按正式发行记录检查来源、附件摘要及签名状态。遇来源不明、系统拦截或发布者不符时停止，请维护者核实，不要解除系统保护。

## 2. 安装

1. 新建自己可写的空文件夹 `D:\MCP\zhenzhen-imagegen-mcp`。已有旧版请直接看第 4 节。
2. 双击下载件，选择这个空文件夹，选择“安装”，核对路径后确认。出现“本地操作完成”后再配置客户端。请保留目录中的 `.imagegen-maintenance` 和 `runtime-data`。

### 打开或创建 .env

首次安装成功后，安装器会准备只含注释的 `.env` 模板。选“打开 .env”用记事本编辑，选“查看使用手册”打开本版说明，或选“稍后配置”退出。关闭窗口等同稍后配置。**已用环境变量提供密钥的成员可以跳过文件配置**，请先确认原文件中没有同名设置。

如果已打开记事本，直接按代码块下方说明填写。稍后配置或无法打开时，无需重装。用运行服务的 Windows 账户打开 PowerShell，在任意目录复制执行整段。自定义安装或原地升级时，只改 `$ProjectDir` 为实际安装根目录。命令只在文件缺失时新建 UTF-8 注释模板，已有文件直接用记事本打开。

```powershell
& {
    $ProjectDir = 'D:\MCP\zhenzhen-imagegen-mcp'
    $ErrorActionPreference = 'Stop'
    if ($ProjectDir -notmatch '^[A-Za-z]:[\\/]' -or
        !(Test-Path -LiteralPath "$ProjectDir\imagegen-app\python.exe" -PathType Leaf)) {
        throw '请核对安装根目录。'
    }
    $dir = Get-Item -LiteralPath $ProjectDir -Force
    while ($dir) {
        if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw '请使用实际目录。' }
        $dir = $dir.Parent
    }
    $file = Join-Path $ProjectDir '.env'
    if (![IO.File]::Exists($file) -and ![IO.Directory]::Exists($file)) {
        $text = "# api.seedance.nz`r`n# 使用文件配置时，去掉下一行开头的 # 和空格，在等号后填写密钥。`r`n# ZHENZHEN_IMAGE_API_KEY=`r`n"
        $bytes = [Text.Encoding]::UTF8.GetBytes($text)
        $stream = [IO.File]::Open($file, 'CreateNew', 'Write', 'None')
        try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
    }
    $item = Get-Item -LiteralPath $file -Force
    if ($item.PSIsContainer -or $item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw '.env 必须是普通文件。'
    }
    & "$([Environment]::SystemDirectory)\notepad.exe" $file
}
```

在记事本中找到 `# ZHENZHEN_IMAGE_API_KEY=`，去掉开头的 `# `，在等号后粘贴密钥。若已有该字段，只编辑原行。按 Ctrl+S 保存，文件名应为 `.env`，不要另存为 `.env.txt`。不要在 PowerShell 中粘贴密钥。遇到路径、权限或打开错误时，停止操作，核对实际安装目录和当前账户的读写权限，仍失败请联系维护者。

默认使用 apiSeedanceNz，在文件中填写 `ZHENZHEN_IMAGE_API_KEY=你的密钥`。仅沿用 aiT8starOrg 时保留 `ZHENZHEN_GPTIMAGEGEN_API_KEY` 并设置 `ZHENZHEN_DEFAULT_PROVIDER=aiT8starOrg`。两种服务的密钥独立，不自动改投，以 UTF-8 保存；请勿把真实密钥放进配置示例、聊天、日志或 Git。`.env` 是私有文件，确保只有运行服务的用户和必要管理员可读写。已有 `.env` 保留并仅合并字段。

密钥按项目 `.env`、进程环境、Windows 用户级环境的顺序读取；只有文件或字段缺失才回退。若要使用用户级环境变量，删除 `.env` 中的密钥字段，不能保留空值。已定义为空、重复或非法时配置检查报错，不会回退。修改后须重启共享后台及客户端，再按第 7 节用 `list_providers` 检查本地配置。此检查不会验证远端余额或密钥有效性。

## 3. 配置

先备份客户端配置，只合并目标服务，保留其他服务和权限。默认数据目录为 `runtime-data/shared`。使用其他目录时统一替换下列路径。保存后完全退出并重启客户端，确认能发现工具。仅 Codex Desktop 属于当前验收范围，其余示例供兼容参考。图像密钥和会话模型认证分别配置。

### Codex Desktop

在用户配置 `C:/Users/<用户名>/.codex/config.toml`（也可使用项目 `.codex/config.toml`）合并下面的表；已有同名表则修改该表，不要重复添加。

```toml
[mcp_servers.zhenzhen-imagegen-mcp]
command = "D:/MCP/zhenzhen-imagegen-mcp/imagegen-app/python.exe"
args = [
  "-I", "-B", "-m",
  "zhenzhen_imagegen.mcp_api.main",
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
      "command": "D:/MCP/zhenzhen-imagegen-mcp/imagegen-app/python.exe",
      "args": [
        "-I", "-B", "-m",
        "zhenzhen_imagegen.mcp_api.main",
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
        command: D:/MCP/zhenzhen-imagegen-mcp/imagegen-app/python.exe
        env:
          NO_PROXY: "localhost,127.0.0.1,::1"
          no_proxy: "localhost,127.0.0.1,::1"
        args:
          - -I
          - -B
          - -m
          - zhenzhen_imagegen.mcp_api.main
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

## 4. 升级

**已通过 v0.2.0 EXE 安装的用户请停止。** v0.2.1 暂不支持此类实例原地升级。请保留原程序、配置和数据，联系维护者安排迁移。不要覆盖原目录、使用“修复”跨版本更新或让新旧程序共用同一数据库。

以下步骤仅适用于原目录中完整保留了源码、虚拟环境及 `runtime-data/shared` v4 数据库的 v0.1.9 源码安装。其他版本、路径布局、未结任务或本地修改请先交维护者处理。

1. 记录未完成任务，等待在途调用结束。完全退出使用此服务的所有客户端，等共享后台退出。由维护者确认停写、一致备份及恢复材料。未知结果不能重发。
2. 双击新版安装文件，选择原根目录（默认 `D:\MCP\zhenzhen-gptimage2.6-mcp`），核对后选“升级”。程序在迁移前核验数据库备份。保留旧程序、原件和私有配置。
3. 本地操作成功后，已有 `.env` 保持原样，可选“稍后配置”。如需要补充密钥，选“打开 .env”，仅编辑目标字段。按第 3 节更换旧条目的 command 和 args，保留原服务别名、原根目录和数据路径。勿同时启用两个版本。保留旧版配置副本供回退。重启后查询一个旧任务和原件，再开始新工作。

## 5. 维护

先关闭使用此实例的客户端。双击原根目录下的 `.imagegen-maintenance\ImageGen-Maintenance.exe`，选原根目录。安装文件删除后也可离线维护。操作失败时保持停用，保存原目录及提示，联系维护者。

- **检查**核对程序、依赖、工具发现和数据库。成功后再启动客户端。
- **修复或继续**用于程序损坏或安装切换中断。用同一版本材料重建程序，保留业务数据。数据库缺失、备份异常或找不到维护入口时请勿新建空库。
- **回退升级**仅用于从受支持旧版升级的实例。确认恢复之前版本的数据库后再操作。存在新增业务记录、图片变化或原版材料不完整时停止，交维护者对账。回退中断请保持停用，由维护者检查记录。成功后恢复原 Host 配置并核对旧版、历史任务和原件。
- **卸载新版**移出新版运行目录，保留配置、数据库、原件、隔离副本及维护入口。另行移除对应 Host 条目。不要删除共享目录，彻底清理需另外确认。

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
& "$ProjectDir/imagegen-app/python.exe" -I -B -m zhenzhen_imagegen.mcp_api.main config-check @Scope --json
& "$ProjectDir/imagegen-app/python.exe" -I -B -m zhenzhen_imagegen.mcp_api.main status @Scope --json
& "$ProjectDir/imagegen-app/python.exe" -I -B -m zhenzhen_imagegen.mcp_api.main storage @Scope --json
& "$ProjectDir/imagegen-app/python.exe" -I -B -m zhenzhen_imagegen.mcp_api.main doctor @Scope --deep --json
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

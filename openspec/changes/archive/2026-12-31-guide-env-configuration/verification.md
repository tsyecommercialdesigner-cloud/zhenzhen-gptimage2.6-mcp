# Windows 隔离验收记录

2026-12-31，在本机 Windows x64 使用项目锁和本地缓存构建测试 Wheel 与 EXE。构建沿用当前包版本号，文件只供隔离测试。未覆盖 v0.2.0 正式附件，未修改真实安装、Host 或用户环境，未调用供应商。

| 检查 | 本地结论 |
|---|---|
| 手册 | `pwsh -NoProfile -File scripts/ci/check-manual.ps1` 通过。PowerShell 示例语法及 TOML、JSON、YAML 入口参数通过。 |
| `installer/check_env.py` | 3 项通过。Windows PowerShell 5.1、PowerShell 7 各运行提取的命令，替换根目录及编辑器。覆盖中文、空格、重复、入口缺失、目录、硬链接和并发创建。模板无 BOM，未输出模拟密钥。真实配置解析器对注释模板成功回退到模拟用户级密钥。 |
| 安装后的窗口 | 新建独立目录，使用本地 EXE 的无人值守入口安装，未创建 .env。加载该实例维护程序的真实 WinForms 窗口，自动点击三项并关闭。核对模拟密钥存在提示、错误提示、编辑器参数、按构建版本固定的手册地址及启动失败处理。核对重复打开前后文件摘要与访问控制。另以测试 EXE 检查目录、硬链接、符号链接均拒绝，目标未变。 |
| 维护及恢复 | `installer/check_delivery.py` 两项通过。覆盖移除下载件后修复、卸载保留数据、v0.1.9 v4 库升级和回退。单独复查原 .env 模拟内容保留。窗口门禁对错误回执、错误退出码、无人值守和非安装动作均不启用。 |
| 相关回归 | `tests/contract/test_network_policy.py` 与 `tests/unit/test_maintenance.py` 共 36 项通过。Ruff、手册全文校验和 OpenSpec 严格校验通过。 |

首次窗口测试受父进程 PowerShell 模块路径影响，修正测试环境和权限读取方式后用全新目录复验通过。测试 EXE、隔离安装和模拟文件已清理。

本次没有从双击开始人工走完向导，未实际打开记事本或浏览器，未验证线上手册可访问性、真实密钥、Desktop 会话或正式发行物。发行前按对应版本复验。

## 开发分支验收

[PR #41](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/pull/41) 的[第二层检查](https://github.com/tsyecommercialdesigner-cloud/zhenzhen-imagegen-mcp/actions/runs/52944123334)通过 93 项单元和 77 项组件测试。合入 dev 的提交为 `414d3c6972531982f4ed1bcde749209a8cfefe75`，文件树与受测候选一致。此记录仅覆盖开发分支集成，新版安装器尚未发布。

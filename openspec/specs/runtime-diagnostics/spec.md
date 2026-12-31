# runtime-diagnostics Specification

## Purpose

为本机成员提供无需调用绘图服务的运行状态、故障定位和脱敏报告，帮助区分接入、配置、生成、取件和文件交付问题，并保护隐私与恢复记录。

## Requirements

### Requirement: 本地健康与诊断
系统 SHALL 提供无参数、免费且非准入前置条件的 get_runtime_status 工具，以及本机 status、doctor、storage、config-check 和 upgrade-check，默认只读离线，支持 JSON。分别呈现 ready、degraded、maintenance_required、stopping 及磁盘压力。

#### Scenario: 查询负载
- **WHEN** 有未决生成占用时调用 status
- **THEN** 显示队列容量、生成名额和未决子集，不重复计数，不将凭据已配置当作服务可用

#### Scenario: 后台离线
- **WHEN** 调用 doctor
- **THEN** 区分通过、警告、失败、跳过并给中文建议，不修复或提交；仅显式 --deep 深度扫描，仅 --report --output 写指定本机脱敏报告，不上传

### Requirement: 结构化日志隐私
系统 SHALL 以版本化 JSON Lines 记录 UTC 时间、等级、事件、模块和经校验的调用、任务与尝试关联信息。后台统一轮转，默认 INFO、单文件 10 MiB 和五份备份。

#### Scenario: 调试与轮转
- **WHEN** 开启 DEBUG、日志写入失败或发生轮转
- **THEN** 不得暴露密钥、签名、素材、提示词、完整路径、响应原文或确认凭据，不污染 stdout，不影响业务证据及任务状态

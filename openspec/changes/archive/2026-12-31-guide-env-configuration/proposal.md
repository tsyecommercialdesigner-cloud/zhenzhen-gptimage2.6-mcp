# Proposal

## Why

v0.2.0 的 Windows 单文件安装已能独立完成，但成员仍需手动创建 .env，容易误存成 .env.txt，或因写入空密钥覆盖原本有效的环境变量。安装完成提示也没有给出可直接操作的下一步。

## What Changes

- 为当前正式版手册增加独立可复制的 PowerShell 配置命令。按实际安装目录创建注释模板或打开既有配置，支持跳过文件配置。
- 下版 Windows 安装器在交互安装成功后准备安全模板，提供打开配置、阅读手册和稍后配置。旧安装升级保护原配置。
- 将命令可执行性、配置保护及脱敏验收写入手册规范，区分已发布和待发布功能。

## Capabilities

### New Capabilities

无。

### Modified Capabilities

- `manual-writing` 规定本地配置文件命令的完整性、默认路径与重复执行行为。
- `windows-installer` 规定安装完成后的可选引导和失败边界。

## Impact

涉及根手册、两份规范及指南、Windows 启动器和离线测试。复用既有 L3 单文件交付。保持 Provider 选择、凭据查找顺序、维护回执和 Host 配置方式。无需新增外部 API、联网验密、付费验收或修改已发布附件。

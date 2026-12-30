# ADR-001　Python 与 TypeScript / JavaScript 工具链

**状态**　已采纳为项目默认选型。Windows 企业部署的安全复核、试点和批准结果单独登记在[兼容矩阵](compatibility-matrix.md)。

## 背景

项目需要复现开发和构建环境，也要让普通成员无需管理全局工具。Python 版本与依赖由 uv 统一管理。Windows 上由 nvm 切换 Node.js，项目依赖使用通过 npm 安装的普通版 pnpm，避免多个工具同时控制运行时。

## 决策

| 对象 | 默认版本 | 职责 |
|---|---|---|
| uv | `0.14.0` | 统一管理 Python 版本、虚拟环境、依赖和锁文件 |
| CPython | `3.12.14` | 项目精确锁定到补丁版本 |
| NVM for Windows | `2.0.1` | 在 Windows 上安装和选择 Node.js |
| Node.js | `24.24.0` | 运行 JavaScript 及普通版 pnpm |
| npm | 记录并核验与所选 Node.js 配套的实际版本 | 安装普通版 `pnpm@11.25.0` |
| pnpm | `11.25.0` | 按项目锁文件管理 TypeScript / JavaScript 依赖 |

Python 沿用现有版本，不因另有安全修复版本而自行更改项目声明。Node.js 的安装顺序为 NVM for Windows → Node.js → 核验 npm → `npm install --global pnpm@11.25.0`。本决策取代由独立版 pnpm 管理 Node.js 的默认方案。NVM for Windows 的版本约定仅适用于 Windows。

## 2026-12-21 修订

仅将开发、构建、CI 和发布的默认 uv 版本调整为 [0.14.0](https://github.com/astral-sh/uv/releases/tag/0.14.0)，利用内容寻址缓存减少重复存储，并在 Windows 上默认使用系统证书库。CPython 与 Node.js 工具链版本不变。成员端按实测兼容范围、锁文件格式和所需命令能力复用已有 uv，无需为匹配开发基线而升级。

## 影响与验收

- 新项目按技术栈选用默认值，已有项目依据实际版本声明及锁文件受控迁移。开发、构建、CI 和发布记录精确版本。纯 JavaScript 项目无需 TypeScript 编译器。
- IT 按[部署及维护手册](IT-MANUAL.md)实施。切换 Node.js 后复验 npm、pnpm 和 Host 的实际入口。启动依赖齐备的程序不应强制调用版本管理器或包管理器。
- 保留安全更新与批准失效时的停止规则。若默认版本存在未解决的安全风险或不满足项目要求，暂停相应部署，记录风险、处置与复核结论。后续变更通过新的决策或修订记录追溯。

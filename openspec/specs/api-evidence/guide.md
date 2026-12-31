# API 证据回流指南

涉及外部接口、素材上传、响应解析、计费、取件、失败恢复或真实验收的变更执行本流程。无关变更可跳过。OpenSpec 指引由执行者落实，CLI 不会自动运行脚本。脚本只读，不联网、不收费、不发送证据，也不执行归档。

## 立项与实施

在 proposal 说明影响和授权，在 design 对照供应商、通道、型号、操作、版本、日期、参数和省略项。先查项目的[契约索引](../../../refs/api-contracts/README.md)。在 tasks 分列验收检查及归档前检查。按 OpenSpec 返回的真实变更目录操作。授权范围不明确时仅离线核验。

本地原始资料放在受控的 `.local/api-acceptance/<run-id>/`，写入前用 `git check-ignore .local/api-acceptance/probe.json` 确认忽略，并用 `git ls-files .local/api-acceptance` 确认无已跟踪项。密钥不落盘。新增正式包在 `refs/api-contracts/<provider>/<series>/` 保留当时的 openapi.yaml 或 contract.py、manifest.yaml、VERIFIED-CONTRACT.md 和 examples/ 下的小写案例编号 JSON。按项目已有规则做基线及示例校验。记录来源版本与摘要、操作和组合、实际状态、验证日期、费用及错误行为。核对案例、清单与结论相互引用。

区分估价、受理、轮询终态、下载和实扣。缺失为未知，不能填零。保留拒绝、超时和差异。提交结果未知时只按授权复查原任务。视频区分草稿、成片和尾帧，音频区分转写、音轨及文件，3D 按格式清点模型和纹理，对话区分普通响应、流式结束和中断。项目开关不作为供应商能力依据。

## 验收记录

在变更目录写 `api-evidence.json`。下面是离线示例，按实际结果填写。

```json
{
  "change": "example-change",
  "mode": "offline_only",
  "conclusion": "本地校验通过，未调用供应商",
  "limitations": "未验证真实受理、取件和结算",
  "packages": []
}
```

无关变更若需记录可用 `not_applicable`。仅复用旧案例用 `reuse`，有新增观察用 `observed`。后两种模式必须逐项复核脱敏，填顶层 `redaction_reviewed: true`，按来源和运行批次在 packages 中列出下列对象。删除占位值并对应到真实文件。同一案例只登记一次。Protocol 包另加 `protocol: true`。

```json
{
  "provider": "example-provider",
  "series": "example-series",
  "baseline": "验收时的版本和提交或摘要",
  "run": "example-run",
  "cases": ["EX-01"],
  "feedback": "pending",
  "owner": "维护人",
  "follow_up": "可长期查找的事项编号",
  "reason": "等待共享范围确认"
}
```

仅历史扁平包可用 `legacy: true` 和 `legacy_reason` 记录旧目录、缺失项和基线。不得用该选项绕过新包要求。反馈按包选择。

| feedback | 验收及归档条件 |
|---|---|
| pending | 验收可暂存，归档前必须有 owner、follow_up、reason。后续通过该事项跟踪。 |
| local_only | reason 说明业务专属或不可共享的原因。 |
| submitted | reference 记录获准转交后的事项或 PR 编号。 |
| incorporated | revision 记录已核实中央 main 的 40 位提交。中央采纳和本项目升级分别记录。 |

回流前逐项去除认证头、账户、任务号、签名、私有文本、媒体及路径，用稳定代号和 .invalid 链接保留结构。检查结论、清单及每份 JSON。只在授权后转交基线、来源、脱敏案例与差异，保留历史失败。脚本检查路径、编号、部分敏感模式和处置字段，不能替代逐项脱敏、完整契约校验或远端核实。

## 登记新案例

按项目采用的中央契约包格式填写，案例文件名为 `examples/<小写编号>.json`。在清单登记相同编号、文件、来源、型号或操作、验证日期、关键组合、有效性和阶段预期。在 VERIFIED-CONTRACT.md 逐项链接案例并列出适用条件与未验证项。案例至少包含以下信息。

- 标识与来源包括 `schema_version`、`synthetic: false`、`case`、`provider`、`series`、`source`、`channel`、`verified_at` 和 `capability`。正式包使用稳定的服务商目录 ID，通道另记。
- `request_source` 选用 wire、request_data、snapshot_reconstruction 或 not_captured，依次表示出站体、供应商回显、快照重建和未捕获。没有请求体时保留真实响应，不用文档示例代替。
- 仅列实际发生的 upload、estimate、submit、query、download、stream 或 Protocol 的 call。HTTP 事件写明方法和路径、实际留存的参数、状态码、响应及 full 或 excerpt 范围。未捕获状态码时不补 200。
- `outcome` 区分 success、failed、rejected、partial、unknown、estimate_only、estimate_unavailable。用 `verification.notes` 说明证据边界及处理，费用与原件单独核实。归档只移动变更记录，长期包不随之移动。

## 执行与归档

在仓库根目录使用 PowerShell 7.4 或更高版本。以实际变更编号替换示例。若使用自定义存储，添加 `-ChangeDir <仓库内相对目录>`，路径用正斜杠。

```powershell
$id = 'example-change'
pwsh -NoProfile -File scripts/check-api-evidence.ps1 -Change $id -Phase acceptance
if ($LASTEXITCODE) { throw '验收检查失败' }
openspec validate $id --type change --strict --no-interactive
if ($LASTEXITCODE) { throw '变更校验失败' }
pwsh -NoProfile -File scripts/check-api-evidence.ps1 -Change $id -Phase archive
if ($LASTEXITCODE) { throw '回流条件不完整，停止归档' }
```

将命令、结果、未覆盖范围和回流处置写入验收记录。项目其余门禁仍须通过。获准归档后重跑 archive 检查，默认识别 `openspec/changes/archive/YYYY-MM-DD-<id>/`。长期索引只依赖稳定的契约目录，避免指向会移动的变更文件。

# 图片模型接口实测索引

验收机日期为 2026-12-31。先按系列查看 `VERIFIED-CONTRACT.md`，点击案例编号阅读对应的请求和响应。各目录的 `openapi.yaml` 保留供应商原文。实测结论限定于当时的账号、通道、模型和参数，不能直接作为 MCP 功能开关。

| 系列 | apiSeedanceNz 有案例的型号 / Schema 型号 | 首轮 | 第二轮 A 组 | 第二轮 B 组 | 第三轮 C 组 | 第四轮 D 组 |
|---|---:|---|---|---|---|---|
| [GPT Image 2.5](gpt-image-2.5-series/VERIFIED-CONTRACT.md) | 3 / 3 | 01、05、10 | A1、A4 | — | — | — |
| [GPT Image 2.6](gpt-image-2.6-series/VERIFIED-CONTRACT.md) | 3 / 3 | 02、08、09、11，另有 aiT8starOrg 15、16 | A2、A5、A6、A8 | — | C1 | — |
| [Nano Banana 2](nano-banana-2-series/VERIFIED-CONTRACT.md) | 7 / 7 | 03、07 | A3 | B1–B4 | — | — |
| [Nano Banana 3](nano-banana-3-series/VERIFIED-CONTRACT.md) | 4 / 4 | 04、06、12、13、14 | A7 | — | C2 | D1 |

## 四轮结果

| 记录 | 案例 | 上传 | 估价 | 生成提交 | 成功 | 明确失败或拒绝 | 仅估价 | 原件 | 已确认结算（元） |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| [首轮](../../openspec/changes/refactor-image-provider-contracts/round1.md) | 16 | 2 | 15 | 15 | 13 | 2 | 1 | 20 | 6.145506 |
| [第二轮 A 组](../../openspec/changes/refactor-image-provider-contracts/round2a-results.md) | 8 | 1 | 8 | 7 | 5 | 2 | 1 | 10 | 1.235564 |
| [第二轮 B 组](../../openspec/changes/refactor-image-provider-contracts/round2b-results.md) | 4 | 1 | 4 | 4 | 4 | 0 | 0 | 4 | 0.327500 |
| [第三轮 C 组](../../openspec/changes/refactor-image-provider-contracts/round3c-results.md) | 2 | 1 | 2 | 1 | 1 | 0 | 1 | 3 | 0.500000 |
| [第四轮 D 组](../../openspec/changes/refactor-image-provider-contracts/round4d-results.md) | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 4 | 0.500000 |
| 合计 | 31 | 6 | 30 | 28 | 24 | 4 | 3 | 41 | 8.708570 |

R1-01 首次估价在本地记录时中断，计入次数，示例保留第二次有效报价。四轮均未重发生成。[第二轮方案](../../openspec/changes/refactor-image-provider-contracts/round2.md)中的 B 组已执行，17 个型号均有真实案例，包含失败样本。已确认金额不含 R1-15、R1-16 的待对账费用和 A6 的未确认费用。A6 的 ¥0.30 仅为风险预留。

## 契约差异与处理

下列路径从供应商响应体开始计算。默认服务为 `https://api.seedance.nz`。aiT8starOrg 的同步 Images 和 Chat 使用独立路径，见 [2.6 对照](gpt-image-2.6-series/VERIFIED-CONTRACT.md#ait8starorg-单独对照)。

| 环节 | 真实观测与处理 | 案例 |
|---|---|---|
| 上传 | 本地图片通过 `POST /v1/files/upload` 的 multipart 字段 `file` 上传，返回的临时直链按原顺序填入 `images`。本轮未验证限流边界。 | [上传](gpt-image-2.5-series/examples/r1-05.json)、[双参考](nano-banana-2-series/examples/r1-07.json) |
| 估价 | `POST /v1/image/generations/estimate` 即使 HTTP 200 也可能无报价。检查 `estimate_available`，不可用时不能按零元提交。估价成功也不能证明生成接受该参数。 | [SVG 无报价](gpt-image-2.6-series/examples/a8.json)、[GIF 带图被拒](gpt-image-2.6-series/examples/a6.json) |
| 提交与查询 | `POST /v1/image/generations` 返回 queued 和同值字符串 id、task_id。以 task_id 调用 `GET /v1/image/generations/{task_id}`，核对 `data.task_id`。整数 `data.id` 与任务标识并存，不能用它替换远端 ID。 | [提交和续查](gpt-image-2.5-series/examples/r1-01.json) |
| 取件 | 先看终态。成功例外层 `data.status=SUCCESS`、内层 `data.data.status=succeeded`。多图完整列表在 `data.data.content.image_urls`。拆层另核对 layers 和 zindex。失败时 result_url 可能是错误文字，不能直接下载。 | [双图](gpt-image-2.6-series/examples/a2.json)、[拆层](nano-banana-3-series/examples/r1-13.json)、[超时](nano-banana-3-series/examples/a7.json) |
| 恢复 | 本地到期且有远端 ID 时只按原 ID 复查。R1-05、15 代理下载中断后，在隔离进程显式配置 NO_PROXY 才恢复取件。保留地址及证书校验，不自动绕过代理或重发生成。 | [R1-05](gpt-image-2.5-series/examples/r1-05.json)、[R1-15](gpt-image-2.6-series/examples/r1-15.json) |
| 结算 | apiSeedanceNz 响应币种 `¥` 映射为 CNY。按查询的 `data.usage.amount` 每个任务计一次。报价和实扣可能不同，不能再乘张数。 | [A2 估价 0.33642，结算 0.496526](gpt-image-2.6-series/examples/a2.json) |

### 供应商通过与 MCP 开放范围

- 当时已开放的普通双图仅限 2.5 Flare low、2.6 Sunburst medium 的纯文生图，固定 1:1、1k、PNG、n=2，无增强或其他附加选项。R1-10、11 为直接采样及后续离线回放。A1、A2 在 Codex Desktop 隔离服务各取回两个 JPEG 预览块，导出 PNG 与原件摘要一致，未独立确认屏幕渲染。终态成功仍残留 UNKNOWN_STATUS 诊断，中间状态原文未保留。
- A3–A5 的真实验收覆盖供应商返回。开发版已加入这三组双图，按[离线复验记录](../../openspec/changes/refactor-image-provider-contracts/round2a-results.md)回放原件并验证六份导出。A6 暴露低价 GIF 参考图约束冲突，开发版现已在上传前拒绝。三次 SVG 估价均不可用。低价六层两次超时，[C2 三层](nano-banana-3-series/examples/c2.json)和 [D1 四层](nano-banana-3-series/examples/d1.json)成功，五层未实测。T8 保留兼容实现，仅做离线回归。

## JSON 示例的证据范围

每份文件包装一个案例。仅 `request_body` 表示模型请求参数，估价与生成共用这组参数。按实际发生的步骤附上 `upload`、`estimate`、`submit`、`query`。各步骤的 `response` 是真实响应的脱敏字段节选。未保留的字段不能推断为上游缺失。查询仅列终态，直接采样的部分记录仅保存 data。

| request_source | 数量 | 来源 |
|---|---:|---|
| wire | 15 | A1–A8、B1–B4、C1、C2、D1 的出站请求体 |
| request_data | 13 | 首轮查询中供应商回显的 data.request_data，已解开 JSON 字符串 |
| snapshot_reconstruction | 3 | R1-09、15、16 按本地任务快照及参数映射重建请求，未捕获原始出站体 |

提示词已替换，任务标识已改写，链接使用不可访问的 `.invalid` 占位，同一案例保留链接相等关系及数组顺序。示例不包含凭据、签名、原件或本机路径。小数沿用本地取证记录的字符串表示，不据此推断线上数值类型。示例供离线比对，不能直接重放。

# GPT Image 2.5 实测契约

[总览与示例说明](../README.md) · [原始 OpenAPI](openapi.yaml) · 2026-12-31

## apiSeedanceNz 实测记录

点击编号查看脱敏请求与响应。金额单位为人民币。本系列每个型号都有案例。具体能力仅以表中条件为限。

| 案例 | 模型 ID | 验证路径 | 实际结果 | 估价 | 结算 |
|---|---|---|---|---:|---:|
| [R1-01](examples/r1-01.json) | `zhenzhen-image-g-v2.5-flare` | 应用 | 1024×1024 PNG，原 ID 续查 | 0.032358 | 0.034526 |
| [R1-05](examples/r1-05.json) | `zhenzhen-image-g-v2.5-lowprice` | 应用 | 1254×1254 PNG，恢复下载 | 0.044626 | 0.044624 |
| [R1-10](examples/r1-10.json) | `zhenzhen-image-g-v2.5-flare` | 直接采样 | 2 张 1024×1024 PNG | 0.064714 | 0.068756 |
| [A1](examples/a1.json) | `zhenzhen-image-g-v2.5-flare` | Codex | 2 张 1024×1024 PNG | 0.064854 | 0.068756 |
| [A4](examples/a4.json) | `zhenzhen-image-g-v2.5-sunburst` | 直接采样 | 2 张 1024×1024 PNG | 0.072066 | 0.068756 |

## 参数与取件

- Flare 的单图与双图均使用顶层 `size: "1:1"`、`resolution: "1k"`、`quality: "low"`、`output_format: "png"`，用 `n` 指定数量。R1-10 直接采样后经离线回放，A1 在 Codex Desktop 实际完成两张预览取回和导出。
- Sunburst 的 A4 沿用相同双图参数。供应商返回两件不同原件，仅验证供应商路径。两种双图都按 `data.data.content.image_urls` 保序读取，单一主图字段会遗漏第二张。
- Lowprice 编辑在 R1-05 使用一次上传返回的直链作为 `images[0]`，未显式传质量、格式和数量。1k 为档位，本例实测边长 1254。下载中断后仅恢复原任务取件，未重新生成。

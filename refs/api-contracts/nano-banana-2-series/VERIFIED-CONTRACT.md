# Nano Banana 2 实测契约

[总览与示例说明](../README.md) · [原始 OpenAPI](openapi.yaml) · 2026-12-31

## apiSeedanceNz 实测记录

点击编号查看脱敏请求与响应。金额单位为人民币。本系列七个型号均取得真实原件，证据限定于表中组合。

| 案例 | 模型 ID | 验证路径 | 实际结果 | 估价 | 结算 |
|---|---|---|---|---:|---:|
| [R1-03](examples/r1-03.json) | `zhenzhen-image-nb-2` | 应用 | 1024×1024 JPEG | 0.105 | 0.105 |
| [R1-07](examples/r1-07.json) | `zhenzhen-image-nb-pro` | 应用 | 1024×1024 JPEG，双参考 | 0.175 | 0.175 |
| [A3](examples/a3.json) | `zhenzhen-image-nb-2-lite` | 直接采样 | 2 张 1376×768 JPEG | 0.105002 | 0.105 |
| [B1](examples/b1.json) | `zhenzhen-image-nb-2.1` | 应用 | 1k，1024×1024 JPEG | 0.105 | 0.105 |
| [B2](examples/b2.json) | `zhenzhen-image-nb-2.1-lowprice` | 应用 | 2k，2048×2048 PNG，原任务恢复 | 0.08 | 0.08 |
| [B3](examples/b3.json) | `zhenzhen-image-nb-pro-lowprice` | 应用 | 1k，单参考，1024×1024 PNG | 0.09 | 0.09 |
| [B4](examples/b4.json) | `zhenzhen-image-nb-flash` | 应用 | 1k，1024×1024 PNG | 0.0525 | 0.0525 |

## 参数与取件

- 首轮和 A 组的三个型号均使用顶层 `size` 和嵌套的 `metadata.resolution: "1k"`。R1-03、R1-07 使用 `1:1`，省略数量和格式，实际均为单张 JPEG。
- R1-07 的 `images` 依次使用 [R1-05](../gpt-image-2.5-series/examples/r1-05.json) 和 [R1-06](../nano-banana-3-series/examples/r1-06.json) 的上传结果。两张输入参考图不代表请求两张输出。
- A3 请求 `size: "16:9"` 和 `n: 2`，实际两张均为 1376×768。按 `data.data.content.image_urls` 顺序保留两张不同的 JPEG。该组合供应商采样成功，开发版已离线回放。费用按任务统计，不乘以图片数。

- B1–B4 使用 size=1:1、metadata.resolution，省略数量、质量和格式。四项 data.result_url 都等于 data.data.content.image_url。B1、B4 的 content 无 image_urls，B2、B3 另带数组。单图不依赖数组，按文件签名识别格式。

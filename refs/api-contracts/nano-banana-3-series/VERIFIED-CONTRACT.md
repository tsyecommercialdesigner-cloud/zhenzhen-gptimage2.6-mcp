# Nano Banana 3 实测契约

[总览与示例说明](../README.md) · [原始 OpenAPI](openapi.yaml) · 2026-12-31

## apiSeedanceNz 实测记录

点击编号查看脱敏请求与响应。金额单位为人民币。本系列每个型号都有案例。具体能力仅以表中条件为限。

| 案例 | 模型 ID | 验证路径 | 实际结果 | 估价 | 结算 |
|---|---|---|---|---:|---:|
| [R1-04](examples/r1-04.json) | `zhenzhen-image-nb-3` | 应用 | 1024×1024 JPEG | 0.241956 | 0.223316 |
| [R1-06](examples/r1-06.json) | `zhenzhen-image-nb-3-lowprice` | 应用 | 1024×1024 PNG，单参考 | 0.0945 | 0.0945 |
| [R1-12](examples/r1-12.json) | `zhenzhen-image-nb-3` | 应用 | 8192×8192 JPEG | 2.163366 | 2.157154 |
| [R1-13](examples/r1-13.json) | `zhenzhen-image-nb-3-layer-decomposition` | 应用 | 6 层 2048×2048 PNG | 3.806328 | 2.45378 |
| [R1-14](examples/r1-14.json) | `zhenzhen-image-nb-3-layer-decomposition-lowprice` | 应用 | 远端超时，无原件 | 0.5 | 0 |
| [A7](examples/a7.json) | `zhenzhen-image-nb-3-layer-decomposition-lowprice` | 应用 | 远端超时，无原件 | 0.5 | 0 |
| [C2](examples/c2.json) | `zhenzhen-image-nb-3-layer-decomposition-lowprice` | 应用 | 3 层 2048×2048 PNG，恢复下载 | 0.5 | 0.5 |
| [D1](examples/d1.json) | `zhenzhen-image-nb-3-layer-decomposition-lowprice` | 应用 | 4 层 2048×2048 PNG | 0.5 | 0.5 |

## 普通图

R1-04、R1-06、R1-12 使用顶层 `aspect_ratio: "1:1"` 和大写档位 `resolution: "1K"` 或 `"8K"`。R1-06 通过 `images` 引用上传的海报，输出 PNG。另两次文生图输出 JPEG，未指定格式时按实际字节识别。

## 拆层与取件

- R1-13、R1-14 和 A7 使用一张海报直链与 `metadata: {"resolution":"2K","num_layers":6}`，不传 prompt。首轮复用 R1-06 上传，A7 使用 [A6](../gpt-image-2.6-series/examples/a6.json) 的新上传。
- R1-13 的 `data.data.content.layers` 包含 6 项，`zindex` 为 0 至 5。各项的 `url` 与同序 `image_urls` 对应。底图 RGB，其余五层 RGBA，透明度均覆盖 0–255。六层分别保存，费用按一个任务计算。
- R1-04、R1-12 和 R1-13 的 `data.result_url` 与 `data.data.content.image_url` 字符串不同，后者等于列表第一项。不同链接不足以证明有额外原件。
- 低价六层 R1-14 与 A7 均返回 `FAILURE`、`provider_timeout` 和零结算。R1-14 约 500 秒失败。A7 在本地 600 秒到期时为 unknown，按原 ID 续查，约 697 秒观察到失败，恢复后为 `failed / REMOTE_GENERATION_TIMEOUT`，仅尝试一次。两次 `result_url` 都是错误文字，六层仍无成功样本。
- C2 使用同一张自制海报重新上传，2K、num_layers=3，不传 prompt。低价版成功返回三层，layers 与 image_urls 顺序一致，zindex 为 0、1、2。底层 RGB，前景 RGBA，三份预览可用且导出摘要均一致。不能从三层成功推断六层超时的原因。

- D1 以同一素材重新上传，显式指定默认档位 2K、num_layers=4。四层按 zindex 0–3 与 image_urls 一一对应，背景为 RGB，三个前景为 RGBA，透明度范围均为 0–255。每件预览和导出通过。未验证省略 num_layers 时的上游行为，不外推至五层、六层或其他分辨率。

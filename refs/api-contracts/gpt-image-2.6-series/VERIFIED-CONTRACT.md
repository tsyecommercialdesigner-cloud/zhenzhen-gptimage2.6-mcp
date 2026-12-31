# GPT Image 2.6 实测契约

[总览与示例说明](../README.md) · [原始 OpenAPI](openapi.yaml) · 2026-12-31

## apiSeedanceNz 实测记录

点击编号查看脱敏请求与响应。金额单位为人民币。本系列每个型号都有案例。具体能力仅以表中条件为限。

| 案例 | 模型 ID | 验证路径 | 实际结果 | 估价 | 结算 |
|---|---|---|---|---:|---:|
| [R1-02](examples/r1-02.json) | `zhenzhen-image-g-v2.6-flare` | 应用 | 1024×1024 PNG | 0.214532 | 0.248324 |
| [R1-08](examples/r1-08.json) | `zhenzhen-image-g-v2.6-lowprice` | 应用 | 502×335 GIF，纯文本 | 0.044 | 0.044 |
| [R1-09](examples/r1-09.json) | `zhenzhen-image-g-v2.6-flare` | 仅估价 | SVG 仅估价 | 不可用 | 未提交 |
| [R1-11](examples/r1-11.json) | `zhenzhen-image-g-v2.6-sunburst` | 直接采样 | 2 张 1024×1024 PNG | 0.33642 | 0.496526 |
| [A2](examples/a2.json) | `zhenzhen-image-g-v2.6-sunburst` | Codex | 2 张 1024×1024 PNG | 0.33642 | 0.496526 |
| [A5](examples/a5.json) | `zhenzhen-image-g-v2.6-flare` | 直接采样 | 2 张 1024×1024 PNG | 0.430536 | 0.496526 |
| [A6](examples/a6.json) | `zhenzhen-image-g-v2.6-lowprice` | 应用 | 带参考图 GIF，HTTP 400 | 0.044 | 待核实 |
| [A8](examples/a8.json) | `zhenzhen-image-g-v2.6-flare` | 仅估价 | SVG 仅估价 | 不可用 | 未提交 |
| [C1](examples/c1.json) | `zhenzhen-image-g-v2.6-flare` | 仅估价 | SVG 仅估价 | 不可用 | 未提交 |

## 普通图与多图

Flare 单图 R1-02、双图 A5 和 Sunburst 双图 R1-11、A2 都使用顶层 `size: "1:1"`、`resolution: "1k"`、`quality: "medium"` 和 `output_format: "png"`。双图用 `n: 2`，按 `data.data.content.image_urls` 保序取两件。A2 在 Codex Desktop 取回两张预览并导出，A5 仅为供应商采样。

## GIF 和 SVG 的边界

- R1-08 与 A6 都使用 Lowprice、`output_format: "gif"`、`size: "auto"` 和 `metadata.resolution: "1k"`，未设置帧数和帧时长。纯文本成功，实测 502×335、9 帧、每帧 200 ms、循环播放。保留原件，不假定 auto 为 512×512。
- 原 Schema 的 `LowPriceGif` 接受参考图。A6 携带一张已上传的海报，估价成功，生成却返回 `invalid_parameter` 和 `gif requires text-only generation`，无任务 ID。按本次实测应在估价和生成前提示仅支持文生图，禁止静默去掉参考图。开发版已在读取素材前拒绝该组合，保留纯文字 GIF。
- R1-09、A8 和 C1 的 Flare SVG 均使用 `size: "1536x1024"` 与嵌套的 `svg.model: "gpt-5.4-mini"`。三次估价都返回 HTTP 200 和 `estimate_available: false`，未进入生成。没有 SVG 产物或生成响应证据。

## aiT8starOrg 单独对照

以下同步请求使用 `https://ai.t8star.org`，不适用本目录的 apiSeedanceNz Schema。两条请求都按任务快照重建，响应取自实测。费用均待对账。

- [R1-15](examples/r1-15.json) · `gpt-image-2.6-flare` 经 `POST /v1/images/generations`，指定 `1024x1024`，从 `data[0].url` 恢复下载 1024×1024 PNG。令牌用量不能换算为本单人民币扣款。
- [R1-16](examples/r1-16.json) · `gpt-image-2.6-sunburst` 经 `POST /v1/chat/completions`，传 `messages` 和 `stream: false`。HTTP 400 明确拒绝该模型在此通道使用。未改道，也不外推到其他分组或型号。

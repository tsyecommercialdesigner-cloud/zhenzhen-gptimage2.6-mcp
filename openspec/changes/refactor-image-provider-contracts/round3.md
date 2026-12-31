# 第三轮最小补测草案

以下为执行前方案。C 组后续已获授权并执行，见[实测结果](round3c-results.md)。T 组与 SVG 生成未执行。

<a id="review"></a>
## 1.3、8.4 证据复核

对照[上传记录](baseline.md)、[型号边界](p6.md#current-84)、[实测样本](../../../refs/api-contracts/README.md)和本机保留的原件。真实证据与本轮离线复验分开登记。

| 范围 | 复核结论 |
|---|---|
| 上传和双图 | 4 次上传均 200，未见真实 429。10、11、A1–A5 各有两个不同 URL，首项与两处主图字段一致。七组共 14 个文件均解码成功，每组两份摘要不同。只保留五组精确双图。 |
| GIF、8K 和标准拆层 | 08 为 502×335 九帧，A6 已证明带参考图被拒。12 为 8192×8192 JPEG。13 的 layers 与 image_urls 同序，zindex 为 0–5，2048² 底层 RGB、其余五层 RGBA。08、12、13 和 15 共九份原件与导出副本逐一同摘要。 |
| SVG、低价拆层 | 09、A8 无报价且均未生成。14、A7 为六层失败终态，均结算 0，缺成功清单，不能推断三层收费或可用性。 |
| T8 | [旧矩阵及重试](../archive/2026-11-10-add-svg-animated-gif/t8star-async-matrix-20261110.md)中 Flare 2K 首次失败，另一次成功。留存 PNG 1536×1024、1,480,298 字节，SHA-256 与记录一致。Sunburst 4K 两次无 ID，不再试。旧 Flare Chat 返回普通图片消息，不能视为异步。开发版 15 同步成功，16 Sunburst Chat 明确拒绝，均无逐单 CNY 回执。 |

离线运行 pytest，限定 tests/contract 下 test_provider_baseline、test_provider_transport、test_planning、test_artifact_pipeline、test_desktop 五个文件，筛选 test_upload_documented_shape_only、test_upload_rejection、test_double_manifest、test_verified_double_requests、test_t8_routing、test_t8_channels、test_layers、test_svg、test_gif、test_round_one_failures、test_lowprice_gif、test_double_delivery、test_sources_layers。57 通过，213 未选。另用 MCP command 规划以下六项，Seedance 编码核对本地 Schema，T8 核对 build_request 路径、模型和尺寸。替身 URL 只用于离线检查。以上均不能证明新请求会成功。

## C 组建议授权范围

仅 apiSeedanceNz。串行，关闭增强，不批量，每项均不重发。最多 2 次免费估价、1 次免费上传、1 次生成提交。仅对已受理的本轮任务按原 ID 只读查询和下载。预计支出以六层历史固定报价 ¥0.50 作规划参考，三层未报价，不按层数折算。建议预估预算 ¥0.50。X-Max-Cost 不保证最终实扣，要求硬上限则只做免费部分。

| 案例 | 精确输入 | 次数与判定 |
|---|---|---|
| C1 | zhenzhen-image-g-v2.6-flare，提示词“绘制蓝色杯子的矢量图标。”，output_format=svg，size=1536x1024，svg.model=gpt-5.4-mini，无参考 | estimate_image_cost 一次，¥0。记录可用性、币种、金额、近似性。无报价即停止此项，有报价也不自动生成。若供应商确认报价仍未恢复，可跳过。 |
| C2 | zhenzhen-image-nb-3-layer-decomposition-lowprice，沿用自制 B.png（54,043 字节），仅单参考，不传 prompt、layers 或 n。resolution=2k，num_layers=3，出站 metadata.resolution=2K。max_cost 为 CNY 0.50 | 一次新上传供估价和生成共用。一次预算估价含自动估价，满足条件才单次生成。只改变六层为三层，验证最低层数成功结构，不证明六层已恢复。 |

C2 先核对本地 B.png 的 SHA-256 为 44cf036ac935e6ff8f66cee904488780ae929fd73024c30589242876cea3f22d。仅本项可上传该素材，不复用过期链接。若已知上游仍故障则暂缓。预期 layers 与 image_urls 各三项、顺序对应、背景在前、层级唯一，逐层验证同画布、PNG、前景透明度、预览和导出摘要。缺层不记完整成功。只有实际账单和原件均核实后记录通过。

## 原暂缓项，不计入 C 组

下列 T1–T4 为历史提案，已按[第四轮决定](design.md#d1-scope)取消真实补测。

SVG 若取得可接受报价，再单独申请最多一次生成及一次必要的预算复估，核验安全 SVG、矢量内容、画布和导出。无报价不绕过预算。

T8 需先取得 15、16 逐单账单和当前令牌分组适用价目、通道支持证据。不能把 0.3 个平台计价单位当成人民币。以下为后续可独立审批的最小覆盖，各一次，合计最多四次生成，无上传、无估价，现阶段授权申请为零。提示词为白底蓝杯，GIF 加循环蒸汽。均指定 aiT8starOrg，不增强，不改道。当前单价未知，不申请盲测。

| 案例 | MCP 参数 | 核验 |
|---|---|---|
| T1 | model=gpt-image-2.6-flare-2k，size=1536x1024 | 默认 Images 同步，出站保留 -2k，核实解码尺寸 |
| T2 | family=flare，explicit_model=gpt-image-2.6-flare-4k，channel=flux，width=3840，height=2160 | 同步，出站基础 Flare 加尺寸，检查实际像素与摘要 |
| T3 | family=flare，channel=images，execution_mode=async，output_format=gif，width=512，height=512，frame_count=9，frame_duration_ms=200 | 基础 gpt-image-2.6-flare，核实任务 ID 持久化、续查、帧时序与原件 |
| T4 | family=flare，channel=chat，无尺寸 | 基础 gpt-image-2.6-flare，同步，核实图片提取和原件，纯文字不算成功 |

T2–T4 使用兼容参数，不能再混传 model。T1–T4 只覆盖代表路径，不为全部六个型号背书。已拒绝的 Sunburst Chat、未知的 Sunburst 4K 和 GIF 均不重发。

## 停止与对账

- 请求发出即占次数，未用名额不转移。明确无报价仅结束 C1。鉴权、限流、请求结果不明、疑似重复、账单不明或计数异常时暂停整轮。不得为取得 429 主动限流测试。
- C2 缺失报价、非 CNY、超预算、需要二次上传或估价、素材不一致、授权不完整均在生成前停止。无硬性实扣保障时不得声称有保证。
- 本地 600 秒到期不判远端失败。保留原任务、幂等键和已知远端 ID，不换键、不补发。结果未知只允许原 ID 对账。下载异常仅恢复原件，不自动绕过代理。明确失败或缺件停止并核查结算。
- 原件、受保护回执及脱敏账本留在忽略目录。公开结论不含签名 URL、账户或密钥。真实 429、SVG 成功、低价拆层和新版 T8 的缺口分别跟踪，未补齐前不勾选对应任务。

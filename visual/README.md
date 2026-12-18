# visual 模块

`python3 -m visual PROJECT OUTPUT_MP4` 读取 `PROJECT/timeline.json` 和相对工程根目录的本地素材，输出 1920×1080、30 fps、H.264、yuv420p 的无声 MP4。它不生成确认状态，不改时间线，不覆盖已存在的输出。

## 输入

只读取共享时间线字段 `title`、`duration_s`、`style`、`direction`、`sources`、`shots`。每镜使用：

- `id`、`start_s`、`end_s`：编号和连续区间；切点按帧取整，不能出现零帧镜头。
- `title`、`text`：全部进入画面。`\n`、`|`、`｜` 是强制换行；不截断，不用省略号，不替换字词。
- `layout`：`title`、`quote`、`evidence`、`image`、`closing`。另有 `data`、`stat`、`photo`、`outro` 等别名；未知名称回退为通用陈述页。
- `image`：相对工程根目录的本地图片路径，`image` 版式必填；其他版式提供时进入图文分栏或收束分栏。
- `source_ids`、`show_source`：`source_ids` 始终保留在计划和日志中。只有 `show_source` 为 `true` 且有来源编号时，画面底部才显示 `出处 · 编号`；为 `false` 时不显示出处文字，引文与证据正文照常完整呈现。

`voice`、`sfx`、`music` 不参与画面，但路径不合约定时会在边界校验中一并报告。时长为秒，镜头必须从 0 连续覆盖到 `duration_s`，不能靠补帧或截尾修正时间线。

## 版式与风格

| 版式 | 同屏结构 | 构图变化 |
|---|---|---|
| `title` | 大标题、引导线、说明、序号、出处 | 左对齐或居中；带图时改为图文分栏 |
| `quote` | 引文标记、说话人或上下文、正文、强调下划线 | 暖底大引号或深底舞台；带图时侧栏 |
| `evidence` | 指标或主张、证据正文、数据感圆环 | 满版强调色海报、纸面主张加右侧证据卡、深色海报、图文分栏 |
| `image` | 等比完整的锐利本地图与独立文字区 | 宽图短句用上图下说明；竖图、方图或长文案用交替侧栏，图片底为同图模糊着色垫，不裁切锐利图 |
| `closing` | 收束主张、补充句、强调线、出处 | 居中留白或左对齐立柱；带图时图文分栏 |

`style`（并参考 `direction`）中的关键词选择五套本地配色：编辑红白黑、深色科技琥珀、海雾蓝绿、森林苔绿、暖陶橙。未命中的自由风格回退到编辑配色。字体只读本机已安装字体，优先思源黑体 CN、宋体 SC 与 Inter；没有可用的中文字体时以非零退出码说明缺项。

## 节奏与运动

每个镜头的入场总预算由文字阅读量估算：

```text
reading_units = 中文及字母数字计 1，标点略计，英文按词折算
read_s = 0.4 + 0.2 * reading_units
entry_budget = min(max(0.62 + 0.032 * reading_units, 0.72), 2.6, 0.36 * duration_s)
```

标题、说明、引文与出处按顺序在预算内落定，缓存落定帧。长镜在约 38% 位置开始一条不遮挡正文的强调线或色条，结束后整帧保持稳定，不淡出成空帧，不在切点前收回内容。短镜按 36% 上限压缩入场，不把长镜动画硬塞进短镜。

## 模块边界

- `timeline.py` 拥有输入校验、相对路径边界、镜头模型与帧区间。
- `themes.py` 拥有配色和风格关键词，不读外部配置。
- `text.py` 拥有分词、中文避头尾、引文按分句换行、标题短语平衡和紧凑文字层。
- `primitives.py` 拥有渐变纸面、抗锯齿同心圆、柔影卡片和图片等比嵌入。
- `layouts.py` 只产出带最终坐标、入场时刻、出处文字和图片记录的场景计划，不运行渲染循环。
- `renderer.py` 按镜头内秒数求值图层并写 RGB 帧；`encoder.py` 只负责 FFmpeg 管道、成片探测与不覆盖发布。

## 失败与编辑

失败返回非零并在 stderr 写 `visual: 原因`。常见原因包括缺少 `timeline.json`、字段或数值无效、切点不连续、首尾未覆盖片长、来源编号不存在、路径越出工程目录、图片缺失或不可读、FFmpeg 或字体不可用、输出路径已存在。

改文字、换图或调整时长时，编辑 `timeline.json` 与工程内素材后重新渲染到新路径即可；改版式时在 `visual/layouts.py` 新增 `build_*` 并在 `resolve_layout_name`、`plan_project` 接入，保留 `ScenePlan` 的最终框和来源字段。`OUTPUT_MP4` 已存在时 visual 拒绝覆盖，既有成片不受影响。

## 验证

```sh
python3 -m unittest discover -s tests/visual -p 'test_*.py' -v
python3 tests/visual/acceptance.py
```

`tests/visual/acceptance.py` 每次要求一个新的输出目录（`--evidence-dir NEW_DIR`），生成自制工程、调用公开 CLI 渲染、解码全部帧并写 `report.json`、`report.md` 和实帧对照图。样例、图片、文案均为自制非私有材料。成片合成、确认状态与跨模块联调由 `motionstory` CLI 负责；本模块测试只验证无声画面输出。测试需要本机 `numpy`、`Pillow`、可用的中文字体和 FFmpeg。

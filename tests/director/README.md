# director 模块

范围：`director/` 与 `tests/director/`。职责是把助手编排的 `PROJECT/brief.json` 变成 visual、audio 都可独立读取的可编辑 `timeline.json`。

## 边界

- director 只读 `brief.json` 与工程内素材，不改 brief、不写确认、不自动确认。需求与方向的确认版本由 CLI 管理；`plan`、`render` 调用前的确认校验由 CLI 负责。
- `sources` 是完整出处索引，原样写进时间线；每镜 `source_ids` 原样保留，`show_source` 单独决定是否在画面显示出处，二者互不推导。
- `voice` 是工程内存在的相对音频文件路径：边界读取真实音频时长（标准 PCM WAV 取采样帧/采样率，其他本地 FFmpeg 可读格式用 ffprobe）参与旁白下限，并原样写入时间线；缺失或读不出音频的路径可修正地报错，不当作朗读文稿。`image` 校验工程内相对文件后原样传递；`sfx`、`music` 只校验类型并原样传递，`music` 对 director 是不透明字符串。没有素材生成或语音合成。
- 版式已知 `title`、`quote`、`evidence`、`image`、`closing`；其他非空版式名按扩展接受，用默认节奏档。

## 命令

```sh
python3 -m director PROJECT OUTPUT_JSON
```

- 成功：UTF-8 JSON（`ensure_ascii=False`）原子写入 `OUTPUT_JSON`，stdout 一行摘要，退出码 0。
- 校验或时长不可行：stderr 逐条给出可修正字段与原因，退出码 1；已有输出文件不被破坏，新输出不会留下半成品。
- 用法错误：stderr 给用法，退出码 2。

## 时间分配

阅读量按屏幕文字估算（标题 + 正文，中文按字、英文数字按词）。下限取四项最大值：版式最短停留、阅读所需秒数、旁白实测（真实音频文件时长 + 0.45s 前导 + 0.60s 尾音）、音效槽 1.20s；有音效再加 0.60s 呼吸。

每镜先锁下限；剩余时间先按版式第一段呼吸带乘权重（相对权重中位数）分配，不够再进入第二段长呼吸带。低于下限或高于舒适容量时拒绝出片并列出各段下限，要求增时/删减压缩内容或补充真实内容/拆分段落，不硬裁、不补空白、不机械拉伸。

| 版式 | 最短停留 s | 呼吸带一 s | 呼吸带二 s |
|---|---:|---:|---:|
| title | 1.8 | 2.4 | 10.8 |
| quote | 2.0 | 1.2 | 5.4 |
| evidence | 2.0 | 1.4 | 6.5 |
| image | 2.2 | 3.0 | 16.2 |
| closing | 2.0 | 2.4 | 10.8 |
| 扩展版式默认 | 1.8 | 1.8 | 7.6 |

时长以毫秒整数分配并用最大余数法凑整；相邻镜头首尾相接，首镜从 0 开始，末镜 `end_s` 等于用户指定总长。

## 校验要点

- 顶层 `title/goal/duration_s/style/requirements/direction/sources/beats`；`duration_s` 为正有限数值，`weight` 为正有限数值，`show_source` 必须是布尔。
- `sources` 非空、id 唯一、`path` 为工程内存在的相对文件路径（拒绝绝对路径、`~`、目录、越出工程根或失效文件）。
- `beats` 非空；每镜必需字段齐全，`source_ids` 非空且每个 id 都在 `sources`；`image` 存在有效；`layout=image` 必须有 `image`。
- 一次汇总多条可修正问题，不在第一个错误处停下。

## 自测

```sh
python3 -m unittest discover -s tests/director -p 'test_*.py' -v
python3 tests/director/acceptance_check.py OUT_DIR
```

测试只用标准库 `unittest` 和自制的合成 brief。`support.py` 中两个故事（夜间自习室 14 段、社区维修角 11 段）为隔离验证虚构，占位图片/原料为本地生成的 SVG/文本，旁白为运行时在临时工程写入的标准 PCM WAV；非 WAV 格式回归用本机 `ffmpeg` 生成，缺该工具时仅跳过该条。测试不依赖二进制素材或本机个人路径。

## 模块边界

- 本模块只把 `brief.json` 排成 `timeline.json`。与 CLI、visual、audio 的联调和成片由 `motionstory` CLI 负责。
- 确认失效与需求变更拦截在 CLI；director 不读取、不推断确认状态。

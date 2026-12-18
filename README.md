# motionstory

motionstory 让你和 AI 助手一起把笔记、图片和音频做成短视频。你来决定讲给谁听、讲多久、怎么讲。助手负责安排镜头、排版和声音，最后交给你一支 MP4 和一份可以继续修改的工程。

## 试着这样跟助手说

> 我想把这份手冲咖啡笔记和示意图做成 20 秒的短片，给第一次冲咖啡的人看。重点讲清楚闷蒸、两段注水和等滴完这三个步骤。先给我两种讲法，等我选好再做。

把仓库和你准备的材料交给一个能在本机运行命令的 AI 助手，请它先读 [导演协作指南](skills/motionstory/SKILL.md)。助手会先读原料，复述它理解的目标，只问原料和对话里没有定下的选择，再给出有依据的创意建议。等你明确确认需求和方向后，它才编排镜头、生成时间线并渲染成片。

成片和工程一起交付。分镜、时间线、确认记录和成片版本都保存在工程目录的文件里，换一个助手也能接着改。比如想把三分钟的片子重排成 90 秒，改时长属于修改需求，助手要重新向你确认后再排。只改画面文字、镜头顺序或节奏时，可以编辑时间线后重新导出。仓库里的 [20 秒手冲咖啡示例](skills/motionstory/examples/minimal/README.md) 包含笔记、示意图和完整草案，可以按说明跑一遍。

motionstory 用的是你放在工程里的本地素材，处理过程在本机完成。它不会自动生成配音、音乐或音效，声音部分只编排和混合已有素材。画面文案也要由助手先读原料再写。

## 技术说明

motionstory 首版命令行包，面向能执行本地命令的任意助手。它用工程目录里的 UTF-8 JSON 文件和相对工程根目录的素材路径保存草案、用户确认、可编辑时间线与成片版本，不依赖某个助手的会话。任意本地助手都可以读取这些文件并接着制作。

CLI 负责草案、确认版本、计划绑定、调用模块、FFmpeg 合成与发布。`director`、`visual`、`audio` 是同仓库的本地生产模块，由 `plan` 和 `render` 调用，也可以分别独立运行。

### 环境与入口

- Python 3.10 或更新版本。`motionstory` 命令行与 `director` 的 Python 代码只使用标准库。`plan` 读取标准 PCM WAV 语音时不需要外部工具，其他语音格式需要 PATH 中有 `ffprobe`。
- `render` 需要 PATH 中有 `ffmpeg` 和 `ffprobe`。渲染还用到仓库之外的 Python 包和本机字体。`visual` 需要 `numpy`、`Pillow` 和本机可用的中文字体，`audio` 需要 `numpy` 和 `scipy`。仓库不附带字体和这些包。
- 在本仓库根目录运行 `python3 -m motionstory COMMAND PROJECT`。在其他目录运行时，把仓库根目录加入 `PYTHONPATH`。

```sh
python3 -m motionstory brief  PROJECT
python3 -m motionstory status PROJECT
python3 -m motionstory confirm PROJECT --user-statement '用户在对话中的明确确认原话'
python3 -m motionstory plan   PROJECT
python3 -m motionstory render PROJECT
```

成功时 stdout 是一份 UTF-8 JSON，退出码为 0。失败时退出码非 0，stderr 以 `motionstory: ` 开头说明原因和可修正的缺项。`brief`、`status`、`confirm` 不加载任何媒体模块；`plan` 缺少 `director` 或 `render` 缺少 `visual`、`audio` 时，只在调用该命令时提示模块未就绪。

### 任意助手的工作顺序

1. 先读本地原料。运行 `brief PROJECT`，工程不存在时命令会创建目录和空的 `brief.json` 草案。助手编辑 `PROJECT/brief.json`，填写标题、目标、时长、风格、要求、方向，并把工程内素材按相对路径登记到 `sources`。`beats` 是助手编排的叙事段落，确认前可以留空。再次运行 `brief PROJECT` 读取 `valid`、`missing` 与 `pending_questions`，只向用户追问缺失的取舍，不替用户决定。
2. 得到用户对需求与方向的明确确认后，运行 `confirm PROJECT --user-statement '<用户原话>'`。没有 `--user-statement`、原话为空白或 brief 有缺项时命令拒绝写入。助手不得猜测、代填或自动运行确认。
3. 确认后按已批准方案填写 brief 的 `beats`，运行 `plan PROJECT`。CLI 调用 `director` 生成 `PROJECT/timeline.json`，校验通过后把时间线绑定到当前确认版本。也可以直接手调 `timeline.json`，见下文。
4. 运行 `status PROJECT` 核对确认、时间线、缺项和已有输出。`can_plan`、`can_render` 与 `blocking_plan`、`blocking_render` 给出下一步能否执行以及原因。
5. 运行 `render PROJECT`。CLI 调用 `visual` 生成无声画面、`audio` 生成混音，用 `ffprobe` 校验后经 FFmpeg 合成 MP4，并发布为新的 `output/<slug>-vNN.mp4`。
6. 换一个助手接续时，读取 `PROJECT/brief.json`、`PROJECT/timeline.json`、`.motionstory/` 状态文件或 `status PROJECT` 的输出即可，不需要原会话。

用户修改需求或方向后，先改 `brief.json`，再向用户重新确认并运行 `confirm` 得到新版本。旧确认随即失效，`plan` 和 `render` 会拒绝沿用。再次 `plan` 后旧时间线归档到 `.motionstory/timeline-history/`。

### 数据结构

#### brief.json

```json
{
  "title": "示例片",
  "goal": "用一段短片说明一个本地协作流程",
  "duration_s": 90,
  "style": "简洁信息卡",
  "requirements": "只用工程内自制素材；无配乐要求",
  "direction": "先提出问题，再给出步骤与结论",
  "sources": [
    {"id": "notes", "path": "materials/notes.md"}
  ],
  "beats": [
    {
      "purpose": "开场",
      "title": "问题",
      "text": "先说明要解决的问题",
      "source_ids": ["notes"],
      "show_source": false,
      "layout": "title",
      "weight": 1
    }
  ]
}
```

- 必填字段是 `title`、`goal`、`duration_s`、`style`、`requirements`、`direction`、`sources`、`beats`。`music` 可选，存在时是工程内音频的相对路径。
- `title`、`goal`、`style`、`requirements`、`direction` 是非空字符串。`duration_s` 是大于 0 的数值秒，字符串、`null` 和布尔值都无效。`sources` 是非空数组，每项只含字符串 `id` 与相对路径 `path`，路径必须指向工程根目录内的现有普通文件。
- `beats` 的每项必填 `purpose`、`title`、`text`、`source_ids`、`show_source`、`layout`、`weight`；`image`、`voice`、`sfx` 可选，存在时是工程内现有文件的相对路径。`source_ids` 是引用 `sources` 中 `id` 的字符串数组，`show_source` 是布尔值，`weight` 是大于 0 的数值。
- 可选字段省略，不写 `null`。`layout` 的常用值是 `title`、`quote`、`evidence`、`image`、`closing`，也可以用其他非空字符串扩展。
- 来源与出处分开保存。`sources`、`source_ids` 记录内容依据，`show_source` 单独控制是否显示出处，CLI 不根据来源推断或改写 `show_source`。

#### timeline.json

```json
{
  "title": "示例片",
  "duration_s": 90,
  "style": "简洁信息卡",
  "direction": "先提出问题，再给出步骤与结论",
  "sources": [
    {"id": "notes", "path": "materials/notes.md"}
  ],
  "shots": [
    {
      "id": "s01",
      "start_s": 0,
      "end_s": 30,
      "purpose": "开场",
      "title": "问题",
      "text": "先说明要解决的问题",
      "source_ids": ["notes"],
      "show_source": false,
      "layout": "title"
    }
  ]
}
```

- `title`、`duration_s`、`style`、`direction`、`sources`、`shots` 必填，`music` 可选。`sources` 结构与 `brief.json` 相同，`shots` 每项比 `beats` 多 `id`、`start_s`、`end_s`，不含 `weight`。`image`、`voice`、`sfx` 可选。
- `id` 是非空字符串且不能重复。`start_s`、`end_s` 是数值秒，`start_s < end_s`，从 0 开始，相邻镜头首尾相接，最后一镜结束于 `duration_s`。十进制舍入误差最多 1 毫秒。变长时重排镜头，不能用硬裁或补空白规避校验。
- 时间线不能包含约定以外的字段。

### 确认、绑定与发布

CLI 管理的工程状态都在 `PROJECT/.motionstory/` 与 `PROJECT/output/`。

| 路径 | 写入者 | 作用 |
|---|---|---|
| `brief.json` | 助手编辑，`brief` 仅在缺失时建模板 | 创作草案与待问项 |
| `timeline.json` | `plan` 写入，助手可手调，`render` 只读 | 可编辑时间线 |
| `.motionstory/confirmations/vNNNN.json` | `confirm` 独占 | 不可覆盖的确认版本 |
| `.motionstory/plan.json` | `plan` 写入 | 时间线生成时的确认版本摘要与时间线摘要 |
| `.motionstory/timeline-history/` | `plan` 归档 | 被替换的时间线原始字节 |
| `.motionstory/staging/` | `plan`、`render` 临时使用 | 成功或失败后清空本次临时目录 |
| `output/<slug>-vNN.mp4` | `render` 发布 | 成片，新版本号，不覆盖旧文件 |

确认版本采用独立编号 JSON 文件。文件内容包括 `version`、`confirmed_at`、`user_statement`、`snapshot` 与 `digest`。`snapshot` 只包含 `title`、`goal`、`duration_s`、`style`、`requirements`、`direction`、`sources` 以及存在时的 `music`，不包含后填的 `beats`。`digest` 是规范化快照的 SHA-256。

- 同一快照重复 `confirm` 不新增版本，返回已有的当前版本和当时的 `user_statement`。
- 任一可确认字段变化都会让旧确认失效。只修改 `beats` 不会让确认失效。
- 新版本使用下一个编号写新文件，旧版本字节保持不变。读取时跳过损坏或摘要不匹配的记录。版本文件是普通 UTF-8 JSON，可以直接读取或单独导出某一版。
- `plan.json` 记录 `confirmation_version`、`confirmation_digest`、`planned_at`、`timeline_sha256` 与 `brief_beats_sha256`。`plan` 和 `render` 都要求存在与当前 brief 匹配的最新确认。
- `render` 要求 `plan.json` 对应最新确认版本，避免确认变化后沿用旧时间线。手调 `timeline.json` 只改变 `timeline_sha256` 时仍允许合成，返回 `hand_edited_timeline: true`，`status` 中显示 `hand_edited_since_plan: true`。
- 手调必须保持 `title`、`duration_s`、`style`、`direction`、`sources`、`music` 与当前已确认 brief 一致，可以改镜头文字、顺序、节奏、`layout`、`show_source`、`source_ids` 与可选素材路径，只要时间线仍符合上节规则。修改时长、标题、方向、来源或配乐时，先改 `brief.json`，重新 `confirm`，再 `plan`。旧片长时间线、超界时间线和与 brief 不一致的时间线都会被拒绝，既有输出不受影响。
- `render` 先校验 `visual` 输出含视频流、`audio` 输出含音频流，且容器时长与 `timeline.duration_s` 相差不超过 0.15 秒。随后 FFmpeg 复制视频流、把音频编码为 AAC 192k 并写入 faststart MP4，再对成片复检视频流、音频流与时长。全部通过后才发布新的 `vNN` 文件。任一步失败都不会改动已有输出、时间线、确认或绑定记录。

### 模块调用约定

CLI 在仓库根目录下按下面的方式调用同级模块，工程与输出路径都传绝对路径，输出先写入 staging 临时目录。

```sh
python3 -m director PROJECT OUTPUT_JSON
python3 -m visual   PROJECT OUTPUT_MP4
python3 -m audio    PROJECT OUTPUT_WAV
```

`plan` 读取 `director` 写出的时间线，校验结构、连续时间、来源引用以及与已确认 brief 的一致性，通过后原子替换 `timeline.json` 并写绑定记录。`render` 让 `visual` 与 `audio` 读取同一份 `PROJECT/timeline.json`，再合成 MP4。模块不存在时不会在 `brief`、`status`、`confirm` 中报错。

### 测试

CLI 测试只用标准库和本机 FFmpeg、`ffprobe`：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/cli -v
```

CLI 测试只复制 `motionstory/` 到隔离临时目录，不依赖其他模块。`tests/cli/doubles/` 是测试替身，不是生产模块。这些替身用本机 FFmpeg 生成真实的 H.264 MP4 和 48 kHz 双声道 PCM WAV，让 CLI 走真实命令、真实 FFmpeg 合成和 `ffprobe` 核对。测试覆盖草案与待问项、确认版本与失效、计划绑定、手调时间线、旧片长拒绝、模块未就绪提示、异常不破坏既有工程与输出、工程搬迁后的接续。

各模块和技能包的测试命令：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/director -p 'test_*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/audio -p 'test_*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/visual -p 'test_*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s skills/motionstory/tests -v
```

`director` 测试只用标准库。`audio` 测试需要 `numpy`、`scipy` 和 FFmpeg。`visual` 测试需要 `numpy`、`Pillow`、本机可用的中文字体和 FFmpeg。依赖说明见各模块 README。

### 首版边界

- 只支持单机顺序调用，没有并发写锁。不要同时对同一工程运行多个写入命令。
- 确认摘要是本地完整性校验，不是数字签名。能改文件的人可以重写整个确认和摘要。
- CLI 的隔离测试用测试替身验证模块调用边界与 FFmpeg 合成。真实模块各自有测试，说明见对应模块 README；技能包另有 `skills/motionstory/tests/verify_handoff_flow.py`，用真实 CLI 与 `director` 复验接续、确认失效和重新计划。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。

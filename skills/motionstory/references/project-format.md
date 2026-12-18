# 工程约定与交接

所有文件都在本地。JSON 用 UTF-8，素材路径相对工程根目录，不写绝对路径，不回退到工程目录之外。除秒数和正权重是数值，`show_source` 是布尔值，数组外，其余字段都是非空字符串。可选字段省略，不要写 `null` 或空字符串占位。

## 工程目录

```text
PROJECT/
  brief.json                  助手编写的创作草案与叙事段落
  assets/                     原料、图片、本地音轨等，可自定目录名
  timeline.json               plan 生成的可编辑时间线，可手调
  .motionstory/               CLI 管理的确认版本、计划绑定与旧时间线归档
  output/                     render 发布的 MP4，新版本不覆盖旧文件
```

各文件的写权限：

| 文件 | 谁写 | 说明 |
|---|---|---|
| `brief.json` | 助手 | 用户已说清的内容和助手编排的 beats。确认前 beats 可为空数组。 |
| `.motionstory/confirmations/vNNNN.json` | 仅 CLI | 不可变确认版本。保存确认时快照、用户原话、时间和摘要。助手不得手写或修改。 |
| `timeline.json` | `director`，或助手 | 由 `plan` 生成。可手调镜头内容与节奏；确认字段由 CLI 对照 `brief.json` 检查。 |
| `.motionstory/plan.json` | 仅 CLI | 记录本次时间线绑定的确认版本与摘要。助手不得手改。 |
| `output/` | 仅 `render` | 每次成功渲染发布一个新版本文件，旧输出保留。 |

## brief.json

```json
{
  "title": "片名",
  "goal": "这支片要达成的目标",
  "duration_s": 20,
  "style": "风格",
  "requirements": "必须满足的要求；没有额外要求时写“无”",
  "direction": "内容方向与叙事结构",
  "sources": [{"id": "notes", "path": "assets/notes.md"}],
  "beats": [],
  "music": "可选，工程内音频相对路径"
}
```

| 字段 | 类型 | 要求 |
|---|---|---|
| `title` | 字符串 | 必填，非空 |
| `goal` | 字符串 | 必填，非空 |
| `duration_s` | 数值 | 必填，大于 0 的目标秒数。支持用户指定的任意秒数，包括 180 秒。 |
| `style` | 字符串 | 必填，非空 |
| `requirements` | 字符串 | 必填，非空。确无额外要求时写“无”。 |
| `direction` | 字符串 | 必填，非空 |
| `sources` | 数组 | 必填，至少一项。每项仅有 `id`（唯一非空字符串）和 `path`（工程内存在的普通文件相对路径）。 |
| `beats` | 数组 | 必填。确认前可为空。`plan` 要求至少一段。 |
| `music` | 字符串 | 可选。工程内存在的本地音频相对路径。 |

`beats` 每项：

| 字段 | 类型 | 要求 |
|---|---|---|
| `purpose` | 字符串 | 必填，这一段承担的叙事任务 |
| `title` | 字符串 | 必填，屏幕标题 |
| `text` | 字符串 | 必填，这一段的主文案或口播句 |
| `source_ids` | 字符串数组 | 必填，元素必须是 `sources` 中已有的 `id` |
| `show_source` | 布尔 | 必填，只控制屏上是否显示出处 |
| `layout` | 字符串 | 必填，基础版式 `title`、`quote`、`evidence`、`image`、`closing`，或运行环境确认支持的扩展 |
| `weight` | 数值 | 必填，大于 0 的相对权重，不是秒数 |
| `image` | 字符串 | 可选，工程内存在的图片相对路径 |
| `voice` | 字符串 | 可选，工程内存在的本地语音音频相对路径 |
| `sfx` | 字符串 | 可选，工程内存在的音效相对路径 |

`beats` 是助手编排的叙事段落。确认前留空数组，用户确认需求与方向后再填写。确认版本由 CLI 管理，不包含后填的 `beats`；确认后改 `beats` 不会让确认失效。改动 `title`、`goal`、`duration_s`、`style`、`requirements`、`direction`、`sources` 或 `music`（添加、修改或删除）会让当前确认失效。

## timeline.json

`timeline.json` 是统一模块交换文件。`director` 读 `brief.json` 生成它，`visual` 和 `audio` 各自读同一份 `timeline.json`，互不直接调用。

```json
{
  "title": "片名",
  "duration_s": 20,
  "style": "风格",
  "direction": "内容方向",
  "sources": [{"id": "notes", "path": "assets/notes.md"}],
  "music": "可选",
  "shots": [
    {
      "id": "s01",
      "start_s": 0,
      "end_s": 4.2,
      "purpose": "开场提问",
      "title": "屏幕标题",
      "text": "这一段的主文案",
      "source_ids": ["notes"],
      "show_source": false,
      "layout": "title",
      "image": "可选",
      "voice": "可选",
      "sfx": "可选"
    }
  ]
}
```

`shots` 每个元素都是必填字段加同样的可选字段。`id` 是非空且不重复的字符串，`start_s` 和 `end_s` 是数值秒，`end_s` 大于 `start_s`。镜头从 0 秒开始，相邻镜头首尾连续，不重叠不留空，最后一镜结束于 `duration_s`。`sources` 结构与 `brief.json` 相同。`title`、`duration_s`、`style`、`direction`、`sources`、`music` 要与当前 `brief.json` 一致，否则 `render` 拒绝旧时间线。

变长时重排内容并重新 `plan`，不能通过硬裁尾部、拉伸音轨或补空白凑时长。`plan` 会在替换前归档旧时间线，`render` 保留既有成片。

## 命令

在 motionstory 仓库根目录执行，确保 `python3 -m motionstory` 与 `director`、`visual`、`audio` 模块可导入。失败时返回非零退出码，原因写到 stderr。成功时向 stdout 输出 UTF-8 JSON。

| 命令 | 作用 |
|---|---|
| `python3 -m motionstory brief PROJECT` | 创建或读取 `brief.json`，返回 `valid`、`draft`、`missing`、`pending_questions`。不确认任何事。 |
| `python3 -m motionstory status PROJECT` | 只读查看草案缺项、确认版本、时间线、可计划与可渲染状态、阻塞项和已有输出。 |
| `python3 -m motionstory confirm PROJECT --user-statement '用户原话'` | 仅在用户明确确认需求与方向后记录。缺少原话或草案无效时失败。同一摘要重复确认不新增版本。 |
| `python3 -m motionstory plan PROJECT` | 校验当前确认与 beats，调用 `director PROJECT OUTPUT_JSON` 生成并校验时间线，绑定当前确认版本。 |
| `python3 -m motionstory render PROJECT` | 校验当前确认、时间线兼容与绑定，调用 `visual PROJECT OUTPUT_MP4` 得到无声画面，调用 `audio PROJECT OUTPUT_WAV` 得到混音，用 FFmpeg 合成并发布到 `output/`。 |

模块也可单独调用，均读同一工程的 `timeline.json`：

```sh
python3 -m director PROJECT TIMELINE_OUTPUT.json
python3 -m visual PROJECT PICTURE_OUTPUT.mp4
python3 -m audio PROJECT MIX_OUTPUT.wav
```

`director` 读 `brief.json` 产出可编辑 `timeline.json`。`visual` 产出无声画面，`audio` 产出混音，最终 MP4 只由 `motionstory render` 合成。缺少可导入的模块时，会在被调用时提示未就绪；`brief`、`status`、`confirm` 不依赖它们，仍可单独使用。

## status 里看什么

- `brief.issues` 和 `brief.pending_questions`：草案缺项和待问项。
- `confirmation.current_version`、`confirmation.matches_brief`、`confirmation.changed_fields`：确认是否存在、是否仍匹配当前草案、哪些确认字段变了。
- `timeline.valid`、`timeline.compatible_with_brief`、`timeline.hand_edited_since_plan`：时间线结构、与草案的兼容性、是否手调过。
- `can_plan`、`blocking_plan`、`can_render`、`blocking_render`：下一步能不能走，以及全部阻塞原因。
- `outputs`：已经发布的成片版本。

## 接续步骤

新助手接手时不依赖上一个助手的聊天记忆：

1. 运行 `status PROJECT`，读 `brief.json`、原料和已有 `timeline.json`、输出列表。
2. 确认存在且 `matches_brief` 为 true 时，把它当作已确认事实，不重复问用户已在草案里确认的内容。
3. 确认失效时，把 `changed_fields` 用用户能懂的话说明。更新草案后取得新的明确确认，再运行 `confirm`。不要删改确认文件来恢复旧状态。
4. 在需求与方向不变的前提下更新 beats，运行 `brief` 和 `status`，然后 `plan`、检查时间线、`render`。改过 `brief.json` 的 beats 后重新 `plan`，不沿用旧时间线。`render` 会生成新输出文件，不覆盖旧片。
5. 如果 `status` 显示旧时间线与当前草案不兼容，重新 `plan`，不要手改时间线的已确认字段来绕过检查。

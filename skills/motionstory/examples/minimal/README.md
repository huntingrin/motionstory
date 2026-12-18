# 最小可用示例：手冲咖啡的三段节奏

这是一个可以复制为真实工程起点的最小工作样例，20 秒，全部素材自制，不含私有材料。

## 目录内容

| 文件 | 内容 |
|---|---|
| `assets/notes.md` | 唯一文字原料，写清闷蒸、两段注水、等滴完三段。 |
| `assets/three-stage-card.png` | 自制 1600×900 说明图，和笔记内容一致。 |
| `brief.json` | 已按方案填好 beats 的完整草案样例。 |

样例演示这些约定：

- `sources` 使用相对工程根目录的路径。
- 四个 beats 使用 `title`、`quote`、`image`、`closing` 四种基础版式。
- `show_source` 在开场和收尾为 false，在引语和证据处为 true。`source_ids` 两处都保留。
- 可选字段 `music`、`voice`、`sfx` 全部省略，示例保持最小。
- 目录里没有确认记录。真实工程里的 `.motionstory/` 只能由 CLI 写入。

## 怎么运行

在仓库根目录执行下面的命令即可使用本仓库的 `motionstory`、`director`、`visual`、`audio` 模块。`render` 需要 PATH 中有 `ffmpeg`、`ffprobe`，本机有可用中文字体。

1. 把本目录复制到一个全新的 `PROJECT` 路径，保留 `assets/` 和相对结构。
2. 把 `brief.json` 的 `beats` 改回 `[]` 作为确认前草案，运行 `python3 -m motionstory brief PROJECT` 阅读待问项。
3. 向真实用户展示确认摘要。只有用户明确确认当前需求和方向后，才运行 `python3 -m motionstory confirm PROJECT --user-statement '用户原话'`。示例里的任何文字都不能当成真实用户的确认。
4. 把本目录已填好的 `beats` 写回 `brief.json`。确认快照不包含 beats，所以这一步不会使确认失效。若改了 `title`、`goal`、`duration_s`、`style`、`requirements`、`direction`、`sources` 或 `music`（添加、修改或删除），要重新取得用户确认。
5. 运行 `python3 -m motionstory status PROJECT`，确认 `can_plan` 为 true。依次运行 `python3 -m motionstory plan PROJECT` 和 `python3 -m motionstory render PROJECT`。
6. 检查 `output/` 下新生成的 MP4，并把成片路径与整个工程目录交给用户。`timeline.json` 里每个镜头的实际起止以 `director` 输出为准，可以用它调整画面和节奏后重新 `render`。

## 应核对的结果

- `status` 确认版本存在且 `matches_brief` 为 true，`compatible_with_brief` 为 true。
- `plan` 生成 `timeline.json`，镜头从 0 秒连续覆盖到 20 秒，至少包含四个 beat 对应的内容。
- `render` 在 `output/` 下生成新的 MP4，再次渲染不覆盖旧文件，工程文件仍可读可改。
- 用 `ffprobe` 核对容器时长约 20 秒，有视频流和音频流。抽查开场、闷蒸引语、说明图和收尾四屏，确认文字可读、图片完整、来源标签只出现在预期的两屏。

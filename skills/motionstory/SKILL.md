---
name: motionstory
description: 把用户已确认的内容方向制作成带出处的 MP4 和可编辑工程。用于任何能执行本地命令的助手接到视频制作请求，或接手、修改已有 motionstory 工程时。
---

# motionstory

交付物是成片 MP4 和整个可编辑工程目录。状态保存在本地工程文件里，换助手也能从文件接续。助手负责读原料、和用户定方向、编排 beats、检查结果。`python3 -m motionstory` 负责记录确认、校验、调用导演与视听模块并合成。

开工前读 `references/directing.md`。查命令、字段和交接规则时读 `references/project-format.md`。

## 硬规则

- 先读工程文件和原料，再向用户回话。只把用户明确说过的决定写进确认。
- `brief.json` 由助手编辑。`timeline.json` 由 `plan` 生成，也允许手调。`.motionstory/` 只由 CLI 写。`output/` 只由 `render` 写。
- 素材路径一律相对工程根目录，文件放在工程内；JSON 用 UTF-8。私有原料、文字、画面和音频只在本机处理，不发往外部服务。
- 命令失败时读 stderr，修正后再试。提示模块未就绪时，说明卡在哪一步，不伪造时间线或成片。

## 1. 先读材料和已有状态

新工程执行 `python3 -m motionstory brief PROJECT`，生成或读取创作草案。已有工程先执行 `python3 -m motionstory status PROJECT`，再读 `brief.json`、`timeline.json` 与已有输出。不要重复问文件或对话里已答过的事。

亲自读原始材料：原稿、原图、表格、已有音轨、旧工程。本地能验证的先用实验看清，例如图片会不会被裁掉头部、小字在成片尺寸下能否读、字体有没有缺字、语音实际从哪里起落。实验能定的不问用户。

对用户复述你的理解，用几句话说明受众、目标、核心信息、时长、风格和限制，并把假设标出来。随后给出有证据的创意建议，每条说明建议改什么、依据哪份原料、为什么适合这个目标。只问原料和用户原话都没给出、也无法靠实验确定的取舍，例如口径、优先级、是否露出出处。每题给出推荐项和理由，一次问清。

用户说“你定”或“按你推荐的来”时，只代表这项授权你决定。把决定写进草案，并在确认摘要里展示。

## 2. 写 brief.json

编辑 `PROJECT/brief.json`，字段和类型见 `references/project-format.md`。把用户给的素材放进工程，登记为 `sources`，每项有字符串 `id` 和相对路径 `path`。

把用户已经说清或明确交给你的内容写进 `title`、`goal`、`duration_s`、`style`、`requirements`、`direction`。用户没定过的偏好不要写成用户决定，留到第 1 步的取舍问题里。`requirements` 没有额外要求时写“无”，不能留空。`beats` 在确认前保持 `[]`，叙事方案可以先用聊天说明。只有本地确实存在音轨时才填可选 `music`。

再次运行 `python3 -m motionstory brief PROJECT`。输出里的 `missing` 和 `pending_questions` 是待办和待问项。有真正的缺项就问用户或修文件。只剩“尚未确认”时进入下一关。

## 3. 等用户明确确认

运行 `brief` 后，把当前草案压成一页确认摘要发给用户：片名、目标、时长、风格、必须满足的要求、内容方向、原料清单。说明 beats 还没定稿，确认需求与方向后再编排。

直接问：“以上需求与方向是否确认？确认后我再安排 beats 并开始制作。”

只有用户针对当前视频方案和需求的明确肯定才算确认，例如对已展示方案的“确认”“可以，按这个做”“先按 B 制作”。其他任务里说的“按 B 做”不算。含糊回应、只提问题、只让你先出方案，都不算。用户选择 B 方案时，先把 B 写进草案并展示，再以用户对 B 的明确肯定为准。需求被改动时重新展示摘要。

拿到明确确认后，用用户原话记录：

```sh
python3 -m motionstory confirm PROJECT --user-statement '用户明确确认需求与方向的原始表述'
```

再运行 `python3 -m motionstory status PROJECT`，确认已有当前版本且 `matches_brief` 为 true。不要替用户编造确认语，也不要写 `.motionstory/` 里的文件。

确认后如果用户改动 `title`、`goal`、`duration_s`、`style`、`requirements`、`direction`、`sources` 或 `music`（添加、修改或删除），旧确认就失效。`status` 会列出 `changed_fields`。向用户说明变化，取得新的明确确认后再运行 `confirm`，不能把旧时间线或旧成片当作改版结果。

## 4. 编排 beats

确认后把叙事段落写入 `brief.json` 的 `beats`。每段包含 `purpose`、`title`、`text`、`source_ids`、`show_source`、`layout`、`weight`。可选 `image`、`voice`、`sfx` 只在本地文件存在时填写。具体写法按 `references/directing.md`。

- 先定叙事主线，再给每段一个叙事任务。一段讲清一件事。
- `weight` 是正数相对权重，不是固定秒数。长片或改时长时，按新时长重新分配权重，必要时增删或重排段落。不拉伸原语音，不硬裁画面，不用空白补时。
- 每条事实性文字由 `source_ids` 指向能支持它的原料。`show_source` 只决定画面上是否显示出处标签，不改变来源记录。
- `layout` 用当前运行环境支持的版式：`title`、`quote`、`evidence`、`image`、`closing`，或已确认可用的扩展。最小示例只用这五种基础版式。
- `title` 短，`text` 一屏只放一条主信息。取景、字体覆盖、分屏标注和低清截图的可读性要在方案里考虑，并在实际画面核对。
- 有本地语音时，按实测起落安排段落。让主体画面先出现再进人声，说完后再换主体。读数或动作段落留出无声或纯音乐时间。没有本地音轨时，按阅读速度预留每屏时间。

更新 beats 后运行 `brief PROJECT` 校验，再运行 `status PROJECT` 看 `can_plan`。

## 5. 生成、检查、交付

1. 运行 `python3 -m motionstory plan PROJECT`。它校验当前确认和 beats，调用 `director` 生成 `timeline.json`。失败时按 stderr 修草案或补齐缺项。
2. 读 `timeline.json`。镜头从 0 秒连续排到 `duration_s`，每镜有字符串 `id`、起止秒数、版式、来源引用和画面文案。需要修正构图、措辞或节奏时可直接编辑镜头。不要手改 `title`、`duration_s`、`style`、`direction`、`sources`、`music` 来绕过确认。确认字段要变就回到第 3 步。改动 `brief.json` 的 beats 后重新运行 `plan`，不沿用旧时间线。
3. 运行 `python3 -m motionstory status PROJECT` 查看 `compatible_with_brief` 与阻塞项，再运行 `python3 -m motionstory render PROJECT`。它调用 `visual`、`audio` 并合成新 MP4。CLI 保留工程和已有输出，新文件写入 `output/`。
4. 用真实产物验收。核对 `output/` 里的 MP4 时长、视频流和音频流。抽取开头、文字密集处、切点和结尾的画面检查可读性。实际听语音与音乐。对照来源核事实与范围。不要只说“渲染成功”。
5. 交付 MP4 路径和整个工程目录。说明改哪里可以重做：改需求或方向回到 `brief.json` 并重新确认，改镜头或节奏编辑 `timeline.json` 后重新 `render`。

## 接续与演练

换助手接手时先跑 `status PROJECT`，以工程文件为准。确认仍有效就不重复问用户。确认失效就先解释 `changed_fields`。不要手改确认或计划绑定记录。

`cases/` 里有两份演练。一例用户尚未确认，是案头演练。一例换助手接续并把已确认时长改为 180 秒，可用 `tests/verify_handoff_flow.py` 在隔离临时工程调用真实 CLI 与 `director` 复验确认失效、模拟用户重新确认和 `plan`。演练不是真实跨助手会话；按 `examples/minimal/README.md` 可在当前仓库真实执行完整流程，以真实输出和成片为准。

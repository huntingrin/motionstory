# 案头演练 B：换助手接续并把已确认时长改为 3 分钟

## 性质

本案例用于演练换助手接续、时长变更、确认失效、模拟用户重新确认和 `plan`。可重跑复验脚本是 `tests/verify_handoff_flow.py`，可在隔离临时工程做真实复验：调用真实 `motionstory` CLI 与 `director` 执行这些步骤。这不是真实跨助手会话，`render` 未执行，也没有生成 MP4。

`brief.v1.json` 和 `brief.v2.json` 是演练中的两个草案状态。目录里没有 `.motionstory/`、`output/` 或生成的时间线，因为真实确认记录和成片只能由 CLI 在具体工程里生成。复验脚本需要 `--ctx` 指向包含 `motionstory/` 与 `director/` 的目录，`--workdir` 指向一个尚不存在的新路径。

```sh
python3 skills/motionstory/tests/verify_handoff_flow.py --ctx . --workdir handoff-verify-run
```

## 已交接的现场

助手 A 已和用户确认 20 秒方案。`brief.v1.json` 是 A 填好的草案，包含四个 beats。真实工程里 A 已用用户原话执行 `confirm`，CLI 会生成确认版本 v1。现在 A 结束，助手 B 接手，尚未运行 `plan`。本案例只用 v1 验证接续时的确认状态，不把 v1 当作已通过 `plan` 的 20 秒成片方案。

接续只靠本地文件：`brief.json`、原料、`status` 和 CLI 管理的 `.motionstory/`。B 不需要看到 A 的聊天记录。

## 接续过程

1. B 先运行 `python3 -m motionstory status PROJECT`，再读 `brief.json`、`assets/notes.md` 和确认信息。隔离复验中模拟用户对 v1 的确认语是“按这个方案做，确认 20 秒版本。”，只用于这份自制案例。实测 `status` 显示确认存在，`current_version` 为 1，`matches_brief` 为 true，`can_plan` 为 true。
2. B 对用户复述当前状态：工程已确认 20 秒方案，动线是带什么、登记领券、交换、剩余物品处理，原料是一份活动说明。B 不重新问已经确认的受众、风格、要求和方向。
3. 用户说：“我想把时长改成 3 分钟，方向不变。先看看影响。”
4. B 说明影响：当前确认只覆盖 20 秒。直接拉长会让每屏停留过久，旧时间线也不能沿用。若改 180 秒，需要按原说明已有的规则细节重新编排足够多的独立段落，包括可带标准、衣物和书籍的准备、不收清单、入口登记、领券与记券、分区交换、当天失效和剩余物品的两种去处。不会重复画面、拖长语音或用空白补时。B 问：“是否按 180 秒、其他需求和方向不变制作？”
5. B 把 `duration_s` 改为 180，并把 beats 改写为十六段，即 `brief.v2.json`。此时它仍是草案，等待用户确认。隔离复验中 `status` 显示确认仍停在 v1，`matches_brief` 为 false，`changed_fields` 包含 `duration_s`，`can_plan` 为 false，阻塞项提示确认已失效。此时运行 `plan` 会以退出码 1 失败，stderr 说明确认已失效，不生成也不替换时间线。B 不手改 `.motionstory/`，不运行 `plan` 或 `render`。若工程里已有旧时间线，也会因 `duration_s` 不一致被拒绝沿用。
6. 用户说：“可以，按三分钟的改版做。”这是自制案例中模拟用户对 180 秒改版的明确确认。B 运行：

   ```sh
   python3 -m motionstory confirm PROJECT --user-statement '可以，按三分钟的改版做。'
   ```

   隔离复验中 CLI 记录 v2。确认快照包含 180 秒和其余需求与方向，不包含 beats。`status` 显示 `current_version` 为 2，`matches_brief` 为 true，`changed_fields` 为空，`can_plan` 为 true。
7. B 运行 `python3 -m motionstory plan PROJECT`。隔离复验中 `director` 按 180 秒和十六个 beats 生成新的 `timeline.json`，十六镜首尾连续覆盖 0 到 180 秒，所有镜头只引用有效的 `event-notes`。之后 `render` 生成新版本 MP4，旧输出保留；`render` 本次未执行。

## 不重复问什么

`title`、`goal`、`style`、`requirements`、`direction`、`sources` 用户已确认且这次未变，B 不再问。B 只解释 `duration_s` 变化的影响并取得新的明确确认。

## 改时长如何重排

`director` 会按每段的阅读量、版式和权重计算下限与舒适容量，权重只分配剩余时间，不能把内容不足的分镜硬拉到三分钟。原七段草案在 180 秒下会被真实 `director` 拒绝，实测舒适容量只有 102.830 秒，差 77.170 秒。缩短时长或放宽校验都不符合用户要求，根因是七段承载的独立信息量不够。

十六段版本只使用 `assets/notes.md` 的原说明，不增加原料、不改已确认的需求和方向，把其中本来就分开的规则拆成十六个各自有意义的段落：

- 开场与动线：活动时间地点，随后总览带来、登记领券、分区交换、处理剩余物品四步。
- 带什么：可带总标准，衣物洗净，书籍无缺页，不收清单。
- 怎么登记换取：入口登记，领取等值交换券，每件合格物品记 1 张券，放到对应分区，用券换走喜欢物品，券只在当天有效。
- 剩余怎么处理：活动结束仍未被换走的物品，主人可决定带回，也可同意放入社区共享架。
- 收尾：回到活动时间地点。

权重按信息重要性分配。开场和收尾表达较轻，核心规则较高，衣物和书籍准备等支持细节适中。真实 `director` 校验结果为十六段下限 83.410 秒、舒适容量 204.655 秒，180 秒落在舒适范围内。实测时间线十六镜，最短约 9.34 秒，最长约 14.35 秒，没有用硬裁、拉伸或补空白凑时长。

## 本演练检查什么

已在隔离临时工程用真实 CLI 与 `director` 验证：

- 从 v1 已确认状态接续，改 `duration_s` 后旧确认失效，`plan` 被拒绝。
- 模拟用户明确重新确认后记录 v2，确认快照不含 beats，`status` 恢复匹配。
- `plan` 生成 180 秒时间线，十六镜起止连续，引用来源均有效。

未验证：真实跨助手会话和聊天交接、真实用户确认、`visual` 与 `audio` 模块、`render` 合成、MP4 成片、实际画面与声音质量。这些要在真实工程另行实测，不能用本演练冒充成片验收。

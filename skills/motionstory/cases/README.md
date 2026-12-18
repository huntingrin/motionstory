# 案头演练

这两份演练按 `SKILL.md` 的步骤逐步走一遍，用来检查助手的话术、文件顺序和确认边界。第一份是案头演练，未执行 CLI。第二份可用 `tests/verify_handoff_flow.py` 在隔离临时工程用真实 `motionstory` CLI 与 `director` 复验接续改时长、确认失效、模拟用户重新确认和 `plan`，仍不是真实跨助手会话，也没有执行 `render` 或生成 MP4。

| 案例 | 检验什么 | 文件 |
|---|---|---|
| 用户尚未确认 | 只问缺失取舍，不重复问已知内容，不自动确认，不越过确认去 plan 或 render。案头演练，未执行 CLI。 | `unconfirmed/README.md`、`unconfirmed/brief.json` |
| 换助手接续并改时长 | 新助手只靠工程文件和 `status` 接续，不重复已确认内容。已确认时长改为 180 秒后旧确认失效，重新确认后 `plan` 生成十六镜 180 秒时间线。不涉及真实跨助手会话、`render` 与成片。 | `handoff/README.md`、`handoff/brief.v1.json`、`handoff/brief.v2.json` |

演练目录不包含 `.motionstory/` 或 `output/`。不要用它们冒充真实确认记录或成片。静态校验只证明草案和文档结构合规。第二份的可重跑复验脚本是 `tests/verify_handoff_flow.py`。

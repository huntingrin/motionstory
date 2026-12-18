# motionstory audio 模块

命令入口：`python3 -m audio PROJECT OUTPUT_WAV [--report REPORT_JSON] [--force]`

读取 `PROJECT/timeline.json`，把其中登记的本地 `voice`、`music`、`sfx` 素材编排为一条与时间线等长的 WAV。只依赖本机 `ffmpeg`、Python 3.10+、`numpy`、`scipy`，不联网、不转写、不生成新语音。

## 输入语义

- `timeline.music`（可选）：相对工程根目录的音频文件路径，作为全片音乐床。
- `shots[i].voice`（可选）：相对工程根目录的人声片段，从该镜头 `start_s` 开始播放。
  - 人声必须完整落在本镜头 `[start_s, end_s]` 内（允许 2 ms 采样舍入容差），否则报错退出，不截断、不拉伸、不改速。
  - 同一文件可以被多个镜头再次引用，每次引用都是一个独立落点。
- `shots[i].sfx`（可选）：相对工程根目录的音效片段，从该镜头 `start_s` 开始播放。
  - 音效自然尾音可以延续到后面的镜头；只要结束于 `duration_s` 内就完整保留。
  - 超出片尾（2 ms 容差外）直接报错，不静默截断。
- `duration_s`：输出长度由其决定，精确到 `round(duration_s * 48000)` 个采样。变长时按新时间线的镜头位置重新排布声音，不沿用旧片长。
- 路径必须是工程内的相对路径；绝对路径、`~` 或越出工程根目录的路径都会被拒绝。缺素材会一次列出全部缺项并返回非零，不生成输出。

## 混音处理

| 项目 | 处理 |
|---|---|
| 输出 | 48 kHz、双声道、16-bit PCM WAV，与 `duration_s` 等长 |
| 人声 | 解码时 70 Hz 高通 + 轻度压缩；每句首尾平滑淡入淡出；逐句归一化到约 -17 LUFS（最多调整 ±6 dB，超限会在报告 warnings 说明） |
| 音乐 | 整轨归一化到约 -20 LUFS；短于时间线时用等功率交叉淡化循环扩展；长于时间线时取前段并在片尾淡出 1.5 s；开头 20 ms 淡入 |
| 侧链避让 | 按实际人声区间生成平滑包络：人声前 0.22 s 开始下压，发声时音乐 -8 dB，收声后 0.35 s 恢复；发声时音乐 500–3900 Hz 再让出 0.21 幅度（中频挖空） |
| 音效 | 每个音效峰值归一到 -9 dBFS；人声存在时再避让 -3 dB；不截断自然尾音（超片尾另行报错） |
| 总混音 | 整体调到约 -16 LUFS，再用共享平滑峰值限幅器压到样本峰值 -2 dBFS；写出后实测真峰值，若仍高于 -1 dBTP 会额外整体衰减并复测 |
| 保护 | 先写同目录临时 WAV，校验头部、采样数、真峰值后才原子替换到输出路径；失败不会留下半成品或改动既有输出 |

没有 `music`、`voice`、`sfx` 的时间线仍会生成等长静音 WAV，并在报告 `warnings` 明示。

## 输出与报告

- 默认保留既有输出：`OUTPUT_WAV` 已存在时失败退出；只有显式 `--force` 才覆盖。`--report` 默认同样不覆盖。
- `--report REPORT_JSON` 写出实测报告，包含：素材与时间线长度、音乐循环/截取信息、每个人声/音效落点采样与时长、逐句 `voice_over_music_rms_db`、母带增益与限幅量、对最终 WAV 文件实测的综合响度/真峰值/LRA、warnings。
- 失败返回退出码 1，原因写到 stderr；参数错误由 argparse 返回 2。

## 自测

在仓库根目录运行：

```sh
python3 -m unittest discover -s tests/audio -p 'test_*.py' -v
```

测试在临时工程里用 Python 合成人声、音乐和音效素材，不依赖外部作品或私有材料；需要本机 `ffmpeg`、`ffprobe`、`numpy` 和 `scipy`。

## 与其他模块的边界

- 本模块在仓库顶层 `audio/`，`python3 -m audio PROJECT OUTPUT_WAV` 供 CLI/render 按约定调用；内部不导入其他模块，也不读取 `brief.json`。
- 成片合成、确认状态与跨模块联调由 `motionstory` CLI 负责；本模块测试只验证混音输出。

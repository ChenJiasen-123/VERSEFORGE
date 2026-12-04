# 声音是怎么清晰播放出来的

> 记录时间：2026-12-05
> 机器：EII61 B1（Jetson Orin NX）＋ `nezhahal-nx` 容器（ROS 2 Humble，`ROS_DOMAIN_ID=100`）
> 本次对象：`/home/robot/workspace/recitation_audio/20261205-014722/full.wav`

---

## 0. 一句话结论

这次「清晰出声」走的是**本机直放**：

```text
full.wav (22050 Hz / 16 bit / mono)
   └─ paplay ─► PulseAudio（重采样到 48 kHz）─► ALSA hw:APE ─► 功放/喇叭
```

它不经过 ROS、不经过 HAL、不经过云端，链路最短，所以最稳。

机器人自带的 HAL 流式链路（`/hal/unified/cmd` 或 `/dgrobot/dialogue_ctrl` → `hal_audio_player_node`）是生产路径，可以带 Audio2Face 口型；但本次日志显示长流存在**采样率/分块不匹配导致的 underrun（断音）风险**。要口型、要表情就走 HAL；只要「把声音清楚地放出来」，优先用直放。

---

## 1. 本次实际发生了什么（时间线）

| 时间 | 事件 | 证据 |
|---|---|---|
| 01:46:53 | HAL 播放器开启会话 `vf-f50891f1…`，播放 32.95 s 后被 INTERRUPT | `/data/program/b1/nezhahal/audio/log/20261205.log` |
| 01:47:22 | 上传音频落到 `recitation_audio/20261205-014722/`（`full.wav`、`full_lufs.wav`） | 文件 mtime |
| 01:47:26 | 上述 HAL 会话结束，`play=32.950s chunks=332 bytes=1062400` | 同上日志 |
| 01:53:18 | 本机 `paplay full.wav` 开始，55.58 s 后自然结束，无报错 | `paplay` 退出码 0；`pactl list sink-inputs` 可见 `media.name="full.wav"` |

HAL 日志里该会话持续出现：

```text
[WARN] [AlsaPlayer] underrun occurred, recovering... (repeated 48~49 times in last 5000ms)
```

也就是说：**那次 HAL 会话并不干净**，只推了 33 秒就被打断，并且一直报 underrun；随后没有再走 HAL 重放，而是改用本机直放，完整播完、无告警。

---

## 2. 两条播放通道对比

| | A. 本机直放（本次采用） | B. 机器人 HAL 流式（生产链路） |
|---|---|---|
| 入口 | `paplay` 命令 | `/hal/unified/cmd`（`audio_play`）或 `/dgrobot/dialogue_ctrl` |
| 经过 ROS | ❌ | ✅ |
| 经过 HAL / 网关 | ❌ | ✅ |
| 口型 / 表情 | ❌ | ✅（Audio2Face 驱动头节点） |
| 停 / 续 | 杀掉 `paplay`，从切片续播 | `play_state=4` 打断，重新 START 续播 |
| 音量 | 系统混音器（`pactl`） | 同样落到系统混音器 |
| 适用 | 比赛现场最稳、只要求出声 | 需要机器人「边说话边动嘴」 |
| 本次结果 | ✅ 55.58 s 完整播完 | ⚠ 有 underrun，且被中断 |

---

## 3. 通道 A：本机直放（本次验证通过）

### 3.1 实际命令

```bash
# 1) 确认默认输出是机器人板载声卡（不是 HDMI）
pactl info | grep 'Default Sink'
# → alsa_output.platform-sound.HiFi__hw_APE__sink

# 2) 取消静音、音量 80%
pactl set-sink-mute   @DEFAULT_SINK@ 0
pactl set-sink-volume @DEFAULT_SINK@ 80%

# 3) 播放（默认 sink）
paplay /home/robot/workspace/recitation_audio/20261205-014722/full.wav

# 也可以显式指定 sink，避免默认设备被切到 HDMI
paplay --device=alsa_output.platform-sound.HiFi__hw_APE__sink full.wav
```

### 3.2 链路拆解

```text
WAV 文件
  │  22050 Hz / 16 bit / 单声道
  ▼
paplay（PulseAudio 客户端，读取 WAV 头，按 22050 Hz 提交 PCM）
  ▼
PulseAudio 15.99
  │  sink 工作格式：s16le 2ch 48000 Hz
  │  自动重采样 22050 → 48000（resample-method = auto）
  │  volume: 80% = -5.81 dB，mute = no
  ▼
ALSA  card 1 / device 0：NVIDIA Jetson Orin NX APE
      tegra-dlink-0 XBAR-ADMAIF1-0
  ▼
板载 codec / 功放 → Speaker（PulseAudio 当前激活端口显示 Headphones）
```

关键点：

- **paplay 认 WAV 头里的 22050 Hz**，PulseAudio 负责升到声卡原生的 48 kHz，所以音高、语速正确。
- 声卡不是 HDMI（card 0），而是 APE（card 1）。默认 sink 一旦被切成 HDMI，就会「命令成功但没声音」。
- 80% 音量对应 -5.81 dB，留了动态余量；100% 反而容易让板载功放失真。

### 3.3 为什么这次听起来「清晰」

| 因素 | 本次数值 | 作用 |
|---|---|---|
| 采样率正确 | 22050 Hz 由 paplay 识别，PulseAudio 升到 48000 Hz | 不变调、不加速 |
| 位深/声道 | 16 bit、单声道 | 无二次量化、无声道错位 |
| 峰值余量 | 0.936 FS（-0.57 dBFS） | 不削波，留 0.57 dB 余量 |
| 直流偏置 | 均值 -0.000093 | 基本无 DC，不占动态范围 |
| RMS | 0.1477（-16.6 dBFS） | 对白/朗诵的常见响度，不炸不虚 |
| 系统音量 | 80%（-5.81 dB），未静音 | 功放工作在线性区 |
| 缓冲 | sink 实测延迟 34.9 ms（配置 42.7 ms） | 连续输出，无断音 |
| 播放进程 | 混音器里只有这一路 `paplay` | 没有被别的 TTS/对话混入或抢占 |

### 3.4 怎么证明它真的在响

```bash
# 播放中：能看到 paplay 的 sink-input
pactl list sink-inputs | grep -E 'Sink Input|application.name|media.name'
#   application.name = "paplay"
#   media.name = "full.wav"

# sink 状态应为 RUNNING
pactl list short sinks
# 0  alsa_output.platform-sound.HiFi__hw_APE__sink  ...  s16le 2ch 48000Hz  RUNNING

# 音量/静音
pactl get-sink-volume @DEFAULT_SINK@
pactl get-sink-mute   @DEFAULT_SINK@
```

> 注意：这些只能证明「PCM 已进入声卡且播放器在跑」，**是否真的听得见仍要人耳确认**（见第 10 节）。

---

## 4. 通道 B：机器人 HAL / 对话链路（生产路径）

### 4.1 三个可用入口

| 入口 | 消息类型 | 谁发布 | 特点 |
|---|---|---|---|
| `/dgrobot/dialogue_ctrl` | `dgrobot_msgs/DialogueCtrl` | `dialogue_service_node`（云端 TTS） | 业务完整链路：**声音 + 口型** |
| `/hal/audio_player/stream` | `hal_interfaces/HalAudioPlay` | `hal_unified_gateway` | HAL 原生流式，只有声音 |
| `/hal/unified/cmd` | `hal_interfaces/HalUnifiedMsg`（`msg_type="audio_play"`） | 外部客户端（`vrctl`、VerseForge 等） | 对外唯一入口，网关再拆到上面两个话题 |

`/hal/unified/cmd` 的音频段字段：

```text
msg_type     = "audio_play"
session_id   = "一次播报的唯一 ID"      # 同一句所有块必须一致
play_state   = 1 START / 2 PROCESSING / 3 END / 4 INTERRUPT
sample_rate  = 16000 或 24000           # 0 = 沿用节点默认
audio_bytes  = PCM S16LE 小端字节流
stamp_ms     = 发送时刻（诊断用）
```

### 4.2 完整数据流

同一条 `DialogueCtrl` 被两个订阅者分别消费，**音频与口型同源**：

```text
【声音】
/dgrobot/dialogue_ctrl
   └─► s1_control_center_node
          └─► /s1/gateway/audio_sync_data (DialogueCtrl)
                 └─► hal_audio_player_node (alsa_device="pulse", 24 kHz, mono)
                        └─► PulseAudio (48 kHz)
                               └─► ALSA hw:APE
                                      └─► 功放 / 喇叭

【口型】
/dgrobot/dialogue_ctrl
   └─► audio2face_stream（A2F 容器，30 fps）
          ├─► /dgrobot/dialogue_ctrl_audio2face
          │      └─► s1_control_center_node
          │             └─► /head_node/gateway/audio_face_clip
          │                    └─► head_node
          └─► /head_node/audio_face_clip（调试/直连消费者）
```

外部客户端走网关时：

```text
/hal/unified/cmd (audio_play)
      └─► hal_unified_gateway
              └─► /hal/audio_player/stream (HalAudioPlay)
                      └─► hal_audio_player_node ─► PulseAudio ─► ALSA ─► 喇叭
```

> 两条音频入口最终都汇到 `hal_audio_player_node`；它订阅：
> - `/hal/audio_player/stream`（`HalAudioPlay`）
> - `/s1/gateway/audio_sync_data`（`DialogueCtrl`）

### 4.3 `hal_audio_player_node` 的关键参数

实测 `ros2 param dump /hal_audio_player_node`：

```yaml
/hal_audio_player_node:
  ros__parameters:
    alsa_device: pulse          # 走 ALSA 的 pulse 插件，而不是直接 hw:APE
    channels: 1                 # 单声道
    sample_rate: 24000          # 固定 24 kHz，节点内部不做重采样
    close_on_session_end: false # 一句话播完不关设备
```

内部 `AlsaPlayer`：

```text
period_size = 1024 frames   → 24 kHz 下 42.7 ms
buffer_size = 4096 frames   → 24 kHz 下 170.7 ms
```

`close_on_session_end: false` 很重要：句与句之间保留 ALSA/Pulse 句柄，省掉约 200 ms 的重新 open，避免下一句开头被吞掉。

### 4.4 口型是怎么对上的

- `audio2face_stream` 订阅同一份 `/dgrobot/dialogue_ctrl`，把 PCM 转成 30 fps 的 32 通道面部帧；
- 每帧通过 `AudioFaceClip` 发到 `/head_node/audio_face_clip`；
- `s1_control_center` 再转到 `/head_node/gateway/audio_face_clip`，由 `head_node` 消费；
- 音频和口型来自**同一段 PCM**，所以天然同源；`AudioFaceClip.header.stamp` 可用于约定未来起播时刻，保证「先开口、后出声」不抢拍。

本次 5.53 s 测试音频的实测结果（`lipsync_capture.log`）：

```text
WAV: 24000Hz 1ch 16bit 5.54s
face_clips=12
A2F frames=166 5.53s
mouth_runs=['0.00-0.57s', '0.73-2.40s', '2.60-4.20s', '4.30-5.50s']
RESULT: PASS
```

166 帧 ÷ 30 fps = 5.53 s，与音频时长完全一致。

### 4.5 一个最小发送示例

用对外网关（推荐给外部程序）：

```python
import time
import rclpy
from rclpy.node import Node
from hal_interfaces.msg import HalUnifiedMsg

CHUNK_MS = 100  # 与 vsrecite / VerseForge 一致

def play_wav(path, rate=24000, session="demo-001"):
    rclpy.init()
    node = Node("audio_player_demo")
    pub = node.create_publisher(HalUnifiedMsg, "/hal/unified/cmd", 50)

    # 等网关订阅者出现
    deadline = time.monotonic() + 5
    while pub.get_subscription_count() == 0 and time.monotonic() < deadline:
        rclpy.spin_once(node, timeout_sec=0.05)

    import wave
    with wave.open(path, "rb") as w:
        assert w.getframerate() == rate and w.getnchannels() == 1
        assert w.getsampwidth() == 2, "必须是 16 bit PCM"
        data = w.readframes(w.getnframes())
    size = rate * 2 * CHUNK_MS // 1000

    def send(state, payload=b""):
        m = HalUnifiedMsg()
        m.msg_type = "audio_play"
        m.session_id = session
        m.sample_rate = rate
        m.play_state = state
        m.stamp_ms = int(time.time() * 1000)
        m.audio_bytes = list(payload)
        pub.publish(m)

    send(1)                                  # START：打断旧会话
    rclpy.spin_once(node, timeout_sec=0.1)   # 给 START 一点传播时间
    t0 = time.monotonic()
    for i in range(0, len(data), size):
        send(2, data[i:i + size])            # PROCESSING
        due = t0 + (i + size) / (rate * 2)   # 按实时节奏推
        while time.monotonic() < due:
            rclpy.spin_once(node, timeout_sec=0.01)
    send(3)                                  # END
    rclpy.spin_once(node, timeout_sec=0.2)
    node.destroy_node()
    rclpy.shutdown()
```

如果走 `/dgrobot/dialogue_ctrl`（带口型），把消息换成 `DialogueCtrl`：

```python
m.dialogue_id = "poemtest-001"
m.state = DialogueCtrl.FREME_START       # 1
# 中间: FREME_PROCESSING (2), m.audio_data = list(pcm_chunk)
# 结束: FREME_END (3)
# 打断: INTERRUPT (4)
```

`test_tts_pipeline.py` 就是这条路径的验证脚本：按 0.1 s 一块推 24 kHz PCM，同时统计 `AudioFaceClip` 和 `/head_node/head_status`。

---

## 5. 「清晰播放」的 7 个硬条件

按重要性排序，任何一条不满足都会出现「能播但不好听」：

### ① 格式契约：16 k 或 24 k、单声道、16 bit PCM

`VERSEFORGE/poetry_agent/audio_pcm.py` 和 `vsrecite.py` 都会拒绝其他格式：

```text
rate ∈ {16000, 24000}
channels = 1
sample_width = 2
comptype = NONE
时长 ≤ 180 s
```

### ② 采样率必须与播放器一致（最容易翻车）

- `hal_audio_player_node` 当前固定 `sample_rate: 24000`；
- 机器人内部**不重采样**（`HalAudioPlay.msg` 注释明确写了）；
- 把 22050 Hz 的 `full.wav` 直接塞给 HAL，会变调、变速；
- 把 16 kHz 数据塞给 24 kHz 播放器，会 1.5 倍速 + 持续 underrun。

本次 HAL 日志形态与此吻合：每块 3200 B = 0.1 s @16 kHz，播放期间持续 underrun。**复现 HAL 播放前，先用 `soxi` 核对 WAV 采样率，并统一到 24000。**

### ③ 增益与峰值余量

`convert_wav()` 的规则：

```python
gain = min(requested_gain, 0.9 * 32767 / peak)
```

即无论请求多少增益，峰值最多到 90% 满刻度，防止削波。TTS 输出再统一压到 24 k/单声道。

### ④ 分块与实时节奏

- 每块 40~100 ms（`vsrecite` 用 100 ms，VerseForge 默认 40 ms）；
- 按「已发送字节 / 采样率」计算下一个发送时刻，不要一口气全推；
- 播放器缓冲只有 170 ms，推太慢会 underrun，推太快会堆积延迟。

### ⑤ 设备常开，避免开头吞字

`close_on_session_end: false`，并在 START 后留 100~150 ms 再发第一块 PCM，让会话切换先完成。

### ⑥ 会话隔离与抢占

- 同一句用同一个 `session_id`；
- 新 START 会打断当前会话；
- `play_state=4` / `DialogueCtrl.INTERRUPT` 会清空待播队列；
- 不做这件事，两段音频会叠在一起，听起来「糊」。

### ⑦ 系统音量与端口

```bash
pactl get-sink-mute   @DEFAULT_SINK@     # no
pactl get-sink-volume @DEFAULT_SINK@     # 80%
```

PulseAudio 当前激活端口是 `Headphones`（板载 Headphones + Speaker 二合一）。如果现场没声，先查端口/接线，再查音量。

---

## 6. 实测数据（本次文件）

### 6.1 `full.wav`

| 项目 | 数值 |
|---|---|
| 采样率 | 22050 Hz |
| 声道 / 位深 | 1 / 16 bit |
| 时长 | 55.580 s（1,225,547 samples） |
| 文件大小 | 2,451,138 B |
| 峰值 | 0.936127（-0.57 dBFS） |
| 谷值 | -0.907227 |
| RMS | 0.147654（-16.62 dBFS） |
| 直流均值 | -0.000093 |
| 播放方式 | `paplay` → PulseAudio → ALSA APE |
| 结果 | 完整播完，无报错 |

### 6.2 `full_lufs.wav`（同目录，响度归一版）

| 项目 | 数值 |
|---|---|
| 时长 / 格式 | 55.580 s / 22050 Hz / mono / 16 bit |
| 峰值 | 0.418304（-7.57 dBFS） |
| RMS | 0.065980（-23.61 dBFS） |
| 相对原版 | 约低 7 dB |

> 这份明显是按较低目标响度（接近 -23 LUFS）归一过的，听起来会「轻」很多。如果目标是现场更响，用原版 `full.wav`，或重新用 `loudnorm=I=-16:TP=-1.5` 生成，而不是直接用这份 `_lufs`。

### 6.3 系统侧快照

```text
Default Sink : alsa_output.platform-sound.HiFi__hw_APE__sink
Sample Spec  : s16le 2ch 48000Hz
Volume       : 80% / -5.81 dB（左右一致）
Mute         : no
Latency      : 34913 usec（配置 42666 usec）
Active Port  : [Out] Headphones
ALSA         : card 1 = NVIDIA Jetson Orin NX APE, device 0
```

### 6.4 HAL 链路日志（对照）

```text
00:36:37  session=vf-09430537…  START
00:38:28  session=vf-09430537…  END   play=110.492s chunks=1102 bytes=3524528
          ↳ 全程每 5 s 约 48~50 次 underrun

01:46:53  session=vf-f50891f1…  START
01:47:26  session=vf-f50891f1…  INTERRUPT  play=32.950s chunks=332 bytes=1062400
          ↳ 同样持续 underrun
```

同一份日志里，短的 24 kHz 测试会话（`session_1796403720588_31`，2.57 s）没有 underrun。说明问题更可能出在**长流 + 采样率/分块不匹配**，而不是声卡本身不能播。

---

## 7. 复现步骤

### A. 只想立刻听到（比赛保底）

```bash
cd /home/robot/workspace/recitation_audio/20261205-014722

pactl set-sink-mute   @DEFAULT_SINK@ 0
pactl set-sink-volume @DEFAULT_SINK@ 80%

paplay full.wav          # 55.58 s
```

### B. 走机器人 HAL（需要口型/统一入口）

1) 先统一音频格式（机器人不重采样）：

```bash
soxi your.wav            # 必须是 16000 或 24000 Hz、1 ch、16 bit
# 不是的话先重采样，例如 22050 -> 24000
# sox your.wav -r 24000 -c 1 -b 16 hal24.wav
```

2) 用 `vrctl`（`/home/robot/vsrecite`）：

```bash
cd /home/robot/vsrecite
./vrctl doctor
./vrctl start --audio build/qiuye-youji.wav --text works/qiuye-youji.txt
```

3) 或直接用第 4.5 节的 `HalUnifiedMsg` 示例发 `audio_play`。

4) 验证：

```bash
docker exec -it nezhahal-nx bash -lc '
  source /opt/nezhahal/install/setup.bash
  export ROS_DOMAIN_ID=100
  ros2 topic hz /hal/audio_player/stream
  ros2 topic echo /head_node/head_status --once
'
tail -f /data/program/b1/nezhahal/audio/log/$(date +%Y%m%d).log
```

期望日志：

```text
[AudioPlayer] session='...' playback START | queued_wait≈0
[AudioPlayer] session='...' playback END   | play≈音频时长 | chunks≈时长/0.1
```

若 `play` 明显大于音频时长，或出现连续 `underrun`，就是采样率/推流节奏不对。

---

## 8. 排障表

| 症状 | 最可能原因 | 处理 |
|---|---|---|
| 命令成功但完全没声 | 默认 sink 跑到 HDMI；静音；音量为 0 | `pactl info` 看 Default Sink；`pactl set-sink-mute 0`；音量 80% |
| 声音变快、变尖 | 22050/16000 Hz 数据送进 24 kHz 播放器 | 先重采样到 24000，再走 HAL |
| 断断续续、像卡带 | underrun：推流慢于设备消费 / 采样率不匹配 | 按实时节奏推；核对 WAV 与 `sample_rate`；看 HAL 日志 |
| 开头吞字 | 会话刚 START 就推 PCM；设备重新 open | 保留 `close_on_session_end=false`；START 后等 100~150 ms |
| 声音小 | 用了 `_lufs` 低响度版；音量低；峰值低 | 用原版；音量 80%；必要时 `loudnorm=I=-16:TP=-1.5` |
| 爆音/破音 | 峰值超过 0 dBFS；音量 100% | 增益钳到 0.9 满刻度；音量降到 80% |
| 播到一半被抢 | 另一个对话/播放会话 START 了 | 用唯一 `session_id`；停旧会话；避免并发 |
| 有声音但没口型 | 只走了 `/hal/audio_player/stream` | 走 `/dgrobot/dialogue_ctrl`，或另发 `head_command` 口型帧 |
| 口型对不上 | 音频与口型不同源 / 起播时刻不一致 | 用同一份 PCM 生成 A2F；用 `AudioFaceClip.header.stamp` 对齐 |

---

## 9. 关键文件索引

| 路径 | 作用 |
|---|---|
| `recitation_audio/20261205-014722/full.wav` | 本次播放的原始音频（55.58 s / 22050 Hz） |
| `recitation_audio/20261205-014722/full_lufs.wav` | 响度归一版（约低 7 dB） |
| `vsrecite/vsrecite.py` | `vrctl`：`LocalPlayer` 直放、`run_stream` HAL 推流、`cmd_say` TTS |
| `vsrecite/README.md` | 三条播放通道与比赛操作说明 |
| `poem_action_package/runtime/poem_body_head_gallery.py` | 诗歌动作 + `paplay` 播放，音量固定 80% |
| `test_tts_pipeline.py` | `/dgrobot/dialogue_ctrl` → A2F → 头节点全链路验证 |
| `lipsync_capture.log` | 5.53 s 音频的 166 帧口型 PASS 记录 |
| `VERSEFORGE/poetry_agent/audio_pcm.py` | WAV 校验、重采样、增益钳位、PCM 分块 |
| `VERSEFORGE/var/audio-update-02/robot_read.py` | 直放 / HAL 流式两种后端的参考实现 |
| `/data/program/b1/nezhahal/audio/log/YYYYMMDD.log` | `hal_audio_player` 会话 START/END/INTERRUPT 与 underrun 日志 |
| `/data/program/b1/nezhahal/audio/config/audioConfig.yaml` | 音频日志目录与轮转配置 |

---

## 10. 边界与待办

1. **「能听清」最终要人耳确认**：程序只能证明 PCM 进了声卡、会话正常结束，不能证明现场响度/清晰度。VerseForge 的播放报告里也明确写着 `speaker_audibility_verified: false`。
2. **HAL 长流 underrun 仍需收口**：本次只做了对照分析（采样率/分块不匹配），没有改 HAL 代码。建议下一步：
   - 在 `hal_audio_player` 入口打印实际 `sample_rate` 与配置值；
   - 对 16 k 输入做一次显式重采样或直接拒绝；
   - 复核 `alsa_device=pulse` 下的 period/buffer 协商。
3. **`full_lufs.wav` 的用途要确认**：它比原版低 7 dB；如果目标是「更响」，不应默认选它。
4. **默认 sink 可能被切到 HDMI**：赛前 `vrctl doctor` / `pactl info` 各查一次，比现场排障便宜。

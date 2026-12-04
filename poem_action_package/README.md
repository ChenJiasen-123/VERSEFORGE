# 诗歌朗诵动作集 · Agent 调用模板

版本：`1.0`  
机器人：`EII61 B1` 人形机器人  
运行环境：`nezhahal-nx` 容器 + ROS 2 Humble + `ROS_DOMAIN_ID=100`

这套模板把 22 式诗歌朗诵动作的参数、编排、语音和头部控制固定下来，并提供：

- 机器可读的动作清单 `manifest/actions.json`
- 可直接执行的动作 runtime
- 供 Agent 调用的 JSON CLI
- 头部“自主控制 + 编排偏移”补丁
- 安装、验证、恢复脚本

---

## 1. 快速开始

```bash
cd ~/workspace/poem_action_package

# 1) 安装 runtime / manifest / 音频到容器
./scripts/install.sh nezhahal-nx

# 2) 如果机器人还没打头部补丁，执行一次（会重启容器）
./scripts/install.sh nezhahal-nx --patch
# 或单独执行：
# ./scripts/apply_head_patch.sh nezhahal-nx

# 3) 查看动作表
python3 agent/poem_agent.py list

# 4) 播放全部 22 式（阻塞约 162 秒）
python3 agent/poem_agent.py play --all

# 5) 只播放单式
python3 agent/poem_agent.py play --form 20
```

当前这台机器人已经打过头部补丁；通常只需要执行第 1 步。

---

## 2. 目录结构

```
poem_action_package/
├── agent/
│   └── poem_agent.py              # Agent CLI / JSON 入口
├── manifest/
│   └── actions.json               # 22 式完整参数与编排
├── runtime/
│   ├── poem_action_set.py         # 动作姿态、关键帧、参数
│   ├── poem_body_head_gallery.py  # 身体+头部执行器
│   └── cleanup.py                 # 停止后复位
├── audio/                         # 22 式念白 + 开场提示
├── head_node_patch/
│   ├── original/                  # 原版 head_node 文件
│   └── patched/                   # 自主控制 + 编排偏移补丁
├── scripts/
│   ├── install.sh
│   ├── apply_head_patch.sh
│   ├── restore_head_node.sh
│   └── verify.sh
├── examples/
│   ├── list.json
│   ├── play_all.json
│   ├── play_forms.json
│   ├── stop.json
│   └── python_client.py
├── logs/                          # 每次 play 的完整日志
└── var/state.json                 # Agent 最近一次执行状态
```

---

## 3. Agent 调用接口

### 3.1 CLI

```bash
python3 agent/poem_agent.py list
python3 agent/poem_agent.py list --details
python3 agent/poem_agent.py play --all
python3 agent/poem_agent.py play --form 20
python3 agent/poem_agent.py play --forms 1,2,3,20,21,22
python3 agent/poem_agent.py play --form 11 --dry-run
python3 agent/poem_agent.py status
python3 agent/poem_agent.py stop
```

所有命令只向 stdout 输出 JSON，方便 Agent 直接解析。

### 3.2 JSON 命令模式

```bash
python3 agent/poem_agent.py command --json '{"action":"play","forms":[1,2,3]}'
python3 agent/poem_agent.py command --file examples/play_all.json
```

支持的命令：

```json
{"action":"list"}
{"action":"list","details":true}
{"action":"play","all":true}
{"action":"play","forms":[1,2,3,20,21,22]}
{"action":"play","forms":[20],"dry_run":true}
{"action":"status"}
{"action":"stop"}
```

### 3.3 play 返回示例

```json
{
  "action": "play",
  "result": {
    "status": "completed",
    "forms": [20],
    "expected_duration_sec": 7.0,
    "actual_duration_sec": 11.89,
    "exit_code": 0,
    "started_at": "2026-12-04T22:06:25+08:00",
    "finished_at": "2026-12-04T22:06:37+08:00",
    "log": ".../logs/play_20261204-220625.log",
    "container": "nezhahal-nx"
  }
}
```

`actual_duration_sec` 包含启动、收尾和进程开销，通常比 `expected_duration_sec` 多 2–5 秒。

### 3.4 Python Agent 示例

见 `examples/python_client.py`：

```python
proc = subprocess.run(
    ["python3", "agent/poem_agent.py", "play", "--forms", "1,2,3"],
    text=True, capture_output=True, timeout=120,
)
result = json.loads(proc.stdout)
```

### 3.5 状态与日志

- 状态文件：`var/state.json`
- 运行日志：`logs/play_YYYYMMDD-HHMMSS.log`
- `status` 会返回最近一次 `play` 的状态、编号、耗时和日志路径
- `stop` 会杀掉当前演示并把身体/头部复位

---

## 4. 22 式动作清单

| ID | key | 名称 | handler | 时长 | 音频 |
|---|---|---|---|---|---|
| 1 | `READY` | 第一式 · 垂手定乾坤 | `static_global_head` | 7.0s | `poem_epic_01.wav` |
| 2 | `CROSS` | 第二式 · 双臂锁山河 | `static_global_head` | 7.0s | `poem_epic_02.wav` |
| 3 | `RAISE_R` | 第三式 · 一柱擎天裂苍穹 | `static_global_head` | 7.0s | `poem_epic_03.wav` |
| 4 | `OPEN` | 第四式 · 双翼开天吞万里 | `static_global_head` | 7.0s | `poem_epic_04.wav` |
| 5 | `SIDE` | 第五式 · 回眸一笑倾九州 | `static_global_head` | 7.0s | `poem_epic_05.wav` |
| 6 | `SPEAK` | 第六式 · 一言既出震山河 | `static_global_head` | 7.0s | `poem_epic_06.wav` |
| 7 | `RAISE_L` | 第七式 · 左臂托起日和月 | `static_global_head` | 7.0s | `poem_epic_07.wav` |
| 8 | `PALMS` | 第八式 · 双手捧起满天星 | `static_global_head` | 7.0s | `poem_epic_08.wav` |
| 9 | `PRESS` | 第九式 · 抚胸一腔热血燃 | `static_global_head` | 7.0s | `poem_epic_09.wav` |
| 10 | `GONG` | 第十式 · 拱手礼敬八方雄 | `static_global_head` | 7.0s | `poem_epic_10.wav` |
| 11 | `SWEEP` | 第十一式 · 云手横扫千军阵，收势定乾坤 | `sweep_full` | 14.0s | `poem_epic_11.wav` |
| 12 | `DEFAULT_FORM` | 第十二式 · 收势归元定乾坤 | `static_global_head` | 7.0s | `poem_epic_12.wav` |
| 13 | `NOD` | 第十三式 · 颔首定乾坤 | `nod` | 7.0s | `poem_epic_13.wav` |
| 14 | `TURN_LEFT` | 第十四式 · 左转撼山河 | `turn_left` | 7.0s | `poem_epic_14.wav` |
| 15 | `TURN_RIGHT` | 第十五式 · 右转扫六合 | `turn_right` | 7.0s | `poem_epic_15.wav` |
| 16 | `SIDE_FACE_NOD` | 第十六式 · 左右回眸动九州 | `side_face_nod` | 7.0s | `poem_epic_16.wav` |
| 17 | `RAISE_LEFT_FAST_RETURN` | 第十七式 · 左臂擎天缓落 | `raise_fast_return_left` | 7.0s | `poem_epic_17.wav` |
| 18 | `RAISE_RIGHT_FAST_RETURN` | 第十八式 · 右臂擎天缓落 | `raise_fast_return_right` | 7.0s | `poem_epic_18.wav` |
| 19 | `RAISE_BOTH_FAST_RETURN` | 第十九式 · 双臂擎天缓落 | `raise_fast_return_both` | 7.0s | `poem_epic_19.wav` |
| 20 | `WAVE_OUT` | 第二十式 · 双手自内向外摆 | `wave_out` | 7.0s | `poem_normal_20.wav` |
| 21 | `QUICK_LEFT_FACE` | 第二十一式 · 疾转左顾定乾坤 | `quick_left_face` | 7.0s | `poem_epic_21.wav` |
| 22 | `QUICK_RIGHT_FACE` | 第二十二式 · 疾转右盼定乾坤 | `quick_right_face` | 7.0s | `poem_epic_22.wav` |

总时长：**161 秒**（第十一式 14 秒，其余各 7 秒）。

---

## 5. Manifest 字段说明

`manifest/actions.json` 顶层：

| 字段 | 含义 |
|---|---|
| `schema_version` | manifest 版本 |
| `robot` | 目标机器人 |
| `ros_domain_id` | 固定 100 |
| `body` | 身体 10 路定义、话题、默认姿态、滤波参数 |
| `head` | 头部偏移话题、维度、范围、自主控制说明 |
| `audio` | 音频目录、音量、音色 |
| `default_sequence` | 默认 1–22 顺序 |
| `total_duration_sec` | 动作总时长 |
| `forms` | 22 式的完整参数 |
| `runtime` | runtime 入口和 ROS 环境 |
| `agent` | Agent CLI 信息 |
| `safety` | 身体/头部安全边界 |

单个 form：

| 字段 | 含义 |
|---|---|
| `id` | 编号 1–22 |
| `key` | 内部动作键 |
| `title` | 带编号的展示名 |
| `normal_name` | 普通动作名 |
| `description` | 动作说明 |
| `handler` | runtime 的专用处理器 |
| `duration_sec` | 7 或 14 |
| `audio_file` | 念白文件 |
| `head_profile` | `[trend_yaw, pitch_start, trend_pitch]` |
| `body.mode` | `enter_hold_return` / `hold_no_return` / `keyframes` |
| `body.pose` | 静态目标 10 维姿态 |
| `body.keys` | 动态关键帧 `[[t, vec], ...]` |
| `head.controller` | 头部控制器类型 |
| `head.*` | 点头/侧倾/扫视等专用参数 |

### handler 对照

| handler | 说明 |
|---|---|
| `static_global_head` | 身体进入姿态并保持，头部走全局连续曲线 |
| `sweep_full` | 第十一式云手横扫 14 秒，含慢收和快速落回 |
| `nod` | 第十三式连续缓慢点头两次 |
| `turn_left` / `turn_right` | 腰与身体颈轴同向转，头部留一点延迟，两次点头 |
| `side_face_nod` | 身体颈轴左右回眸 + 两次点头 + 侧倾 |
| `raise_fast_return_left/right/both` | 0.8 秒快速抬手，缓慢回落 |
| `wave_out` | 身前小幅外摆两次，头部连续正弦点头 3 次 |
| `quick_left_face` / `quick_right_face` | 快速转腰/颈到极限，微侧头，缓慢回正 |

---

## 6. 运行时架构

### 身体

- 话题：`/body_action`
- 类型：`em_msgs/msg/MotorAction`
- `convert=false`
- 10 路归一化：`L1 L2 L3 L4 neck waist R1 R2 R3 R4`
- 30 Hz 下发
- 默认姿态：

```text
[0.00, 0.11, 1.00, 0.23, 0.50, 0.50, 0.00, 0.01, 1.00, 0.06]
```

- 身体颈轴额外做低通（`alpha=0.22`），避免快速转头出现台阶。

### 头部

- 头部节点保持 `activate_control=True` 自主运行
- 编排只发送偏移：`/head_node/choreo_offset`
- 类型：`std_msgs/msg/Float32MultiArray`
- 布局：`[yaw, pitch, tilt]`
- 范围：`[-0.45, 0.45]`
- 偏移叠加在自主融合帧上，因此保留：
  - 眨眼
  - 眼球微动
  - 眼球追踪
  - 颈部细微跟随
- 头部偏移也做低通（`alpha=0.18`）

### 音频

- 目录：`/tmp/epic_tts`
- 音量：80%
- 音色：`zh-CN-YunjianNeural`
- 第 20 式使用普通名字音频 `poem_normal_20.wav`
- 其余使用各自念白文件

### 安全边界

- 身体舵机：`0.0 ~ 1.0`
- 头部舵机：`0.05 ~ 0.95`
- 头部偏移：`-0.45 ~ 0.45`
- 快速转头的侧倾：`0.30`
- 普通左右转的侧倾：`0.14`
- 第十六式侧倾：`0.10`

---

## 7. head_node 补丁

补丁内容：

- 新增 `/head_node/choreo_offset` 订阅
- 在 `HeadManager._apply_frame` 的自主融合帧上叠加 `[yaw, pitch, tilt]`
- 不改变 `activate_control`，不关闭自主行为

安装：

```bash
./scripts/apply_head_patch.sh nezhahal-nx
```

恢复原版：

```bash
./scripts/restore_head_node.sh nezhahal-nx
```

补丁文件：

- `head_node_patch/patched/manager.py`
- `head_node_patch/patched/head_node_main.py`
- 原版备份：`head_node_patch/original/`

应用补丁会重启容器，头部中断约 20–30 秒。

---

## 8. 安装与验证

```bash
./scripts/install.sh nezhahal-nx
./scripts/verify.sh nezhahal-nx
```

验证内容：

- `head_node`、`s1_control_center`、`hand_servo`、`motor_controller`、`hal_audio_player` 是否在
- `/head_node/choreo_offset` 是否有订阅者
- runtime 和 manifest 是否存在
- 音频文件数量

手动验证头部偏移：

```bash
docker exec nezhahal-nx bash -lc '
source /opt/ros/humble/setup.bash
source /opt/nezhahal/install/setup.bash
export ROS_DOMAIN_ID=100
ros2 topic pub --once /head_node/choreo_offset std_msgs/msg/Float32MultiArray "{data: [0.2, 0.0, 0.0]}"
'
```

---

## 9. 修改动作

动作参数在 `runtime/poem_action_set.py`，执行顺序和专用逻辑在 `runtime/poem_body_head_gallery.py`。

修改后至少同步：

1. `runtime/poem_action_set.py`
2. `runtime/poem_body_head_gallery.py` 的 `ORDER` / `HEAD_PROFILE` / handler
3. `manifest/actions.json`
4. 如新增念白，放到 `audio/` 并更新 `audio_file`

然后重新执行：

```bash
./scripts/install.sh nezhahal-nx
```

---

## 10. 常见问题

**Q: 头部不动？**  
检查 `/head_node/choreo_offset` 是否有订阅者，以及是否打了 head_node 补丁。当前机器人已打过补丁。

**Q: 头部很僵？**  
确认没有把 `activate_control` 设成 `False`；runtime 使用偏移模式，不应再发 `servo_command` 接管。

**Q: 播放没声音？**  
检查 `/tmp/epic_tts` 是否包含音频，系统音量是否为 80%，以及 `paplay` 是否可用。

**Q: 播放被中断后如何恢复？**  
执行：

```bash
python3 agent/poem_agent.py stop
```

**Q: 容器重建后？**  
重新执行 `./scripts/install.sh nezhahal-nx`；如果镜像里没有补丁，再执行 `--patch`。

---

## 11. 已知约束

- 单次 `play` 是阻塞调用，1–22 全量约 162 秒
- 播放期间不要同时运行其他动作/对话，否则可能抢占音频或头部状态
- 头部自主微动会让编排位置有几度自然漂移，这是预期行为
- 恢复原版 head_node 后，`/head_node/choreo_offset` 不再生效，runtime 的头部编排会失效

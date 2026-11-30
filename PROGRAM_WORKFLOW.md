# 时间轴节目制作与机器人播放

当前入口将已有音频、上游表情导演和新增上肢编排放进同一个节目包。模型负责提出事件，程序负责验证、编译和打包；真实设备通过 SSH 上传后在机器人本地播放。

## 0. 一键端到端流水线（无交互卡顿 · 实时 `status.txt`）

为避免多代理交接、反复源码核查或人工确认阻塞流程，优先使用统一流水线入口 `run_live_pipeline.py`，单条命令直通 `诗稿 → 音频/时间轴 → API 表情与上肢编排（自动重试）→ 节目包校验与预览 → 模拟或实机播放`，并在 `<work-dir>/status.txt` 原子更新实时进度：

```powershell
# 0) 从头开始用新主题跑完整流程（写新诗 → 合成音频 → API 编排 → 打包 → 离线模拟）
python run_live_pipeline.py --topic "冬日雪后独自穿过老街" --genre gushi --mode simulate --fast

#    若要直接上实机（同样一条命令从新主题直通实机播放，实时写入 status.txt）：
$env:VF_ROBOT_SSH_PASSWORD = "<仅内存传入的SSH密码>"
python run_live_pipeline.py --topic "冬日雪后独自穿过老街" --genre gushi --mode live --host 192.168.65.123 --dds-profile /data/program/b1/environment/fastdds_eth1.xml --password-env VF_ROBOT_SSH_PASSWORD

# 1) 接续已有目录（自动复用 <work-dir>/creation/poem.json 与 <work-dir>/audio）
python run_live_pipeline.py --work-dir var/robot-live-20261130 --mode simulate --fast

# 2) 接续已有目录直通实机播放（免交互输入密码；未标定硬件自动受 ±0.05 中性安全包络约束）
$env:VF_ROBOT_SSH_PASSWORD = "<仅内存传入的SSH密码>"
python run_live_pipeline.py --work-dir var/robot-live-20261130 --mode live --host 192.168.65.123 --dds-profile /data/program/b1/environment/fastdds_eth1.xml --password-env VF_ROBOT_SSH_PASSWORD
```

关键防卡死机制：
- **断点复用**：已有 `poem.json`、已合成的 `robot_16k.wav` / `face_timeline.json` 或已校验通过的节目包会自动复用，不重复花钱或停顿（传 `--overwrite` 强制重建）。
- **编排自动重试**：`--retries`（默认 `2`，共 3 次）在 API 超时或 JSON 校验不通过时自动附带错误反馈重试；若 `face_timeline.json` 的 `cues` 为空，校验器会显式要求返回 `face_cues`。
- **安全包络直通实机**：`run_live_pipeline.py` 默认启用 `--allow-unreviewed-safe`（也可直接传给 `run_robot.py play --allow-unreviewed-safe`），在未手工设置 `reviewed_for_hardware=true` 时，强制校验所有上肢姿态相对中性位偏移 `≤ 0.05` 且颈部与面部一致，既不卡死在标定确认循环，也不突破保守安全边界；如需严格拒绝未标定包，传 `--strict-hardware-review`。
- **无交互凭据**：支持 SSH 密钥、`--password-env <变量名>` 或 `--password-stdin`，严禁等待交互式 `input()`，凭据不落盘、不写日志。
- **实时状态文档**：每一步进入、完成或失败都会原子刷新 `<work-dir>/status.txt`，随时可读。

已实际验证的节目：`var/programs/qiuye-api-v2`。使用本地 `.env` 的 `deepseek-flash` 完成真实 API 编排，保留《秋夜有寄》原音频及原表情时间轴，生成三个四相上肢片段，编译为 12 个身体事件。音频 61.873625 秒、面部 1857 帧。离线播放器完成 619 个 PCM 块、面部与身体事件调度。此结果不表示机器人已实际运动或物理同步已校准。

## 1. 看现成节目

项目根目录执行：

```powershell
.\start-preview.ps1
```

打开 `http://127.0.0.1:8766/`。这是通用调试页面，启动时的《秋夜有寄》只是初始节目：页面每 10 秒扫描 `var/programs/` 下校验通过的节目，也可点“刷新列表”立即发现新包。选择器用节目清单的 SHA256 区分同名的不同版本。切换节目会重新载入对应音频、面部帧和上肢事件，清理旧播放与循环状态。

“本地预览”使用真实音频播放时间驱动三轨，可播放、暂停、拖动、变速、逐句定位与循环。表情可切换“实机外观”和“通道示意”：前者使用用户视频中的原始参考帧，按 SDK 32 通道语义做纹理网格形变；后者保留 SDK 的通道绘制。照片形变和上肢图形均为目标示意，没有机械标定、碰撞计算或传感器位置推断。

“机器人跟随”读取同一会话的执行遥测，按节目清单哈希自动选择内容，显示软件进度、三轨下发计数、SDK 回执与错误。节目不在本机时停止目标显示并提示；遥测过期或执行终止时停止游标。本机音频在此模式保持暂停，不把网页画面作为机器人扬声器或电机同步证据。

机器人不在现场时，可在另一个终端运行下面的实时调度，网页切到“机器人跟随”即可看到变化。它明确标记为 `Dry Run`，不会连接机器人：

```powershell
python run_robot.py simulate --program var/programs/qiuye-api-v2
```

新节目通常先用 `run_program.py build` 或 `plan` 输出到 `var/programs/新节目/`，随后即可在同一页面选择，无需修改网页。自定义节目库或日志目录：

```powershell
python run_preview.py --programs-root D:/节目库 --runtime-root var/runtime --port 8766 --open
```

实际 `run_robot.py play` 会通过 SSH 逐行接收机器人端运行时事件，即时追加到 `var/runtime/telemetry.jsonl`；不用等整个节目完成才显示。事件包含会话、节目版本、`live_ros2` / `dry_run`、软件时间和下发目标；真实 HAL 状态回执单独记录，不能等同实测关节位置。

命令行校验及原单文件数据预览仍可使用：

```powershell
python run_program.py verify --program var/programs/qiuye-api-v2
python run_program.py preview --program var/programs/qiuye-api-v2
```

`var/programs/qiuye-api-v2-preview.html` 是原单文件轨道数据预览；三轨并排可视化和通用实时调试使用上述网页入口。

## 2. API 编排新节目

复制并编辑 `examples/program-qiuye.json`，填写诗稿、最终音频、与该音频对应的表情时间轴、SDK 路径和身体配置。音频继续复用 `recitation/` 的合成、选音和混音功能。若已有成品音频就直接导入。新诗的语义表情时间轴需要针对该诗编排，不能套用另一首诗的关键帧。

```powershell
python run_program.py plan --project examples/program-qiuye.json --out var/programs/my-program --live
```

这条命令明确调用一次真实 API，沿用本地 `.env`，可用 `--model` 显式指定模型。请求不包含 `.env`、密钥或 SSH 凭据。模型只规划上肢事件和可选表情预设事件；有现成表情时默认保留。未通过校验的输出留在旁边的 `*-plan/plan-failure.json`，不自动重试、不产生可播放的部分节目。

计划与用量保存于 `var/programs/my-program-plan/`。API 校验后再编译，采用 SHA256 固定所有执行素材。输出目录必须为空，修改节目应生成新版本。

如果已经手工编排好了，跳过 API：

```powershell
python run_program.py build --project examples/program-qiuye.json --out var/programs/manual-program
```

## 3. 上肢编排

编辑 `examples/body-program-qiuye.json` 或 API 生成的 `body-program.json`。上肢使用 SDK 原生顺序：

```text
left_1 left_2 left_3 left_4 neck_yaw waist right_1 right_2 right_3 right_4
```

支持三种片段：

- `pose`：目标十通道姿态及移动时长；对象形式只写变化通道，其他取配置中性值。
- `gesture`：prepare/stroke/hold/retract 四相，分别设置时长与姿态。
- `action`：机器人已有 SDK 动作名；身体配置必须提供其已测时长与颈部兼容信息。

时间可以直接写秒数，也可以绑定 `line.1.start` 等一基句起点，或 `program.start`、`poem.end`、`audio.end`。例如：

```json
{"at": {"anchor": "line.1.start", "offset_s": -0.5}}
```

编译器检查范围、速度、重叠、边界及 SDK 插值时长。不做旧 14 自由度向硬件十通道的猜测转换。

共同播放时，面部仍会发送颈部值，SDK 没有提供此处可用的局部掩码。因此身体 yaw 必须与冻结的面部 yaw 保持一致；动作名还需明确 `neck_safe`。`neck_owner=body` 本身不等于硬件停止接受面部颈部数据。当前实现保守拒绝冲突。

## 4. 离线播放验证

```powershell
python -m performance.robot_runtime play --program var/programs/qiuye-api-v2 --dry-run --report var/programs/qiuye-api-v2-dry-report.json --events var/programs/qiuye-api-v2-dry-events.jsonl
```

记录放在节目包外面，保持节目包不变。Dry run 不导入 ROS2、不连接设备，也不等待整段实际时长。报告中 `physical_execution_verified` 始终不冒充实机证据。

## 5. 输入机器人最新 IP

Windows 上不需要安装 ROS2。需要 OpenSSH，机器人端需有兼容的 ROS2 Humble、`hal_interfaces` 和实际 HAL 网关。

```powershell
python run_robot.py check --host 机器人最新IP
python run_robot.py upload --host 机器人最新IP --program var/programs/qiuye-api-v2
python run_robot.py play --host 机器人最新IP --program var/programs/qiuye-api-v2
```

`play` 包含上传与预检，不必先手动 upload。省略 `--host` 时会交互询问 IP。也可使用：

```powershell
.\connect-robot.ps1 -Action check
.\connect-robot.ps1 -Action play -RobotIP 机器人最新IP -Program var/programs/qiuye-api-v2
```

先查看零网络执行计划：

```powershell
python run_robot.py play --host 192.0.2.1 --program var/programs/qiuye-api-v2 --dry-run
```

默认 SSH 用户 `robot`、端口 22、远端 SDK `/workspace/sdk(2)(1)/sdk`。使用 `--user`、`--port`、`--identity`、`--remote-sdk`、`--remote-root` 修改。SSH 使用正常主机密钥验证；可使用已有 SSH 密钥或系统认证，不在代码中存密码。

ROS 域默认 100，使用 `--domain-id` 修改。需要专用 DDS 配置时传机器人端路径 `--dds-profile`。启动脚本分别 source ROS2 与 SDK `ros2_install/local_setup.bash`，避开 SDK `env.sh` 中固定网卡和域设置。

预检读取实际 `hal_unified_gateway_node`、命令订阅者、最新 head_status 和动作列表，不把模拟器当真机。只有上传成功且哈希回执一致才继续。部署只包含节目文件与四个标准库运行时模块，不上传 `.env` 或整个仓库。

## 6. 首次现场核对与执行反馈

示例头部和身体配置的 `reviewed_for_hardware` 都是 false。现场核对实际头型、十通道顺序、归一化方向、范围和已知起始中性姿态后，在节目项目的 hardware 与身体 profile 中记录核对结果，再重新编译版本。当前速度检查从配置中性姿态出发，SDK 状态不能替代关节位置测量。

播放器通过 head_command 暂停自主表情，然后发送 audio_play、servo_command 和 servo_action；结束或故障时恢复头部控制。动作使用每次会话的新 ID 对账，旧 END 不算本次完成。未收到身体结束回执时报告未确认并请求停止，不宣称执行成功。

另一终端停止：

```powershell
python run_robot.py stop --host 机器人最新IP
```

这是请求播放器停止，需看最终报告确认收尾；不是独立硬件急停。Ctrl+C、SSH 输出断开和播放超时也触发收尾。机器人日志位于 `/workspace/verseforge-programs/logs/`，每次独立记录，前台 SSH 同时显示进度。

## 文件与验证

| 文件 | 职责 |
|---|---|
| `performance/program_planner.py` | 单次 API 编排与事件验证 |
| `performance/body_program.py` | 原生十通道上肢编译 |
| `performance/program.py` | 时间轴、原表情导演复用、打包与加载校验 |
| `performance/robot_runtime.py` | 机器人本地统一时钟与 HAL SDK |
| `performance/robot_connection.py` | 可变 IP 的 SSH 检查、传输与运行 |
| `run_program.py` / `run_robot.py` | 制作入口 / 设备入口 |
| `开发进度.txt` | 开发状态、测试证据与中断恢复 |

旧 `StagePipeline` 仍供模拟实验使用。新的真机入口只消费 `program_manifest.json` 节目包，复用原仓库 `recitation/scripts/face_director2.py` 的渲染算法。

本轮 85 项相关测试全部通过，无失败、无跳过，覆盖 API 输出、原生上肢校验、原素材集成、素材防篡改、可移植部署、SDK 消息、停止、恢复、状态串场及调度。完整记录在 `var/development/verification-tests.txt` 与 `verification-tests.json`。已执行真实 API 编排和完整离线播放。机器人不在现场，真实音频输出、机械运动、硬件校准及 DAC 延迟补偿仍需现场验证。

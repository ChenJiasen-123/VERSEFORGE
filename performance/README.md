# VERSEFORGE 舞台展演框架（诗歌 → 编排 → 声音 / 面部表情 / 上肢动作）

**当前节目制作与真机入口见 [PROGRAM_WORKFLOW.md](../PROGRAM_WORKFLOW.md)。**
该入口复用已有音频、原表情导演与时间轴，增加 API 上肢编排、节目包、可变 IP 的 SSH 部署及机器人端 HAL 播放器。
下文 `StagePipeline` 为早期模拟骨架，内置声音适配器的时钟是估算值；不作为真实音频测时或实机执行证据。

本模块（`performance/`）为 **VF-StyleEngine / VERSEFORGE** 提供从**定稿诗歌**到**多模态舞台具身展演**的标准工作流骨架，采用 **「一谱三轨 · 声轴对齐 · 插件解耦」** 架构。

---

## 1. 总体工作流架构

核心设计原则：**总编排层只产符号化戏剧意图（不写死绝对毫秒数），由声音模块先行产出实测声学主时钟（`AcousticClock`），面部表情与上肢动作再严格吸附到声学锚点上展开轨迹**，从根源消除 TTS 语速波动引发的口型、眼神与手势错位。

```mermaid
flowchart TD
    VF["VFEngine 诗歌产物<br/>(Studio / CLI runs / Classical Agent)"] --> INTAKE

    subgraph S1["Stage 1 · 接入与上游信号提取 (intake.py)"]
        INTAKE["load_poem_packet()"]
        LOCK["原文 SHA-256 锁定 (body_sha256)<br/>现代诗空行分节解析"]
        UP["提取上游现代诗/古典参考信号 (UpstreamReference)<br/>• expand_v1 立意支点 (发话姿态/尺度/转折)<br/>• Studio 表达规划 (experience / movement)<br/>• RPE-GA 风格归属与跨行无标点/句中空格特征<br/>• 古典多音字同音映射 (不改展示正文)"]
        INTAKE --> LOCK --> UP
    end

    UP --> CHOREO

    subgraph S2["Stage 2 · 舞台总编排层 (choreographer.py)"]
        CHOREO["BaseChoreographer<br/>(RuleChoreographer / LLMChoreographer)"]
        SCORE["PerformanceScore (performance_score.json)<br/>全局基调 + 逐行三模态联合意图:<br/>VoiceIntent | FaceIntent | UpperLimbIntent"]
        CHOREO --> SCORE
    end

    SCORE --> VOICE

    subgraph S3["Stage 3 · 三大独立执行板块 (modalities/)"]
        VOICE["板块一：声音模块 (modalities/voice/)<br/>夏木 IndexTTS 原生声音（统一入口）/ Mock（旧框架）<br/>产出: 16k/24k WAV + 实测 AcousticClock"]
        CLOCK["声学对齐总线 (timeline.py)<br/>行起止锚点 onsets/ends + 30fps 语音能量包络"]
        FACE["板块二：面部表情模块 (modalities/face/)<br/>32路头部舵机五层叠加:<br/>前导眼神(-320ms) + 通道组延迟 + 呼吸眨眼 + 包络下颌"]
        LIMB["板块三：上肢动作模块 (modalities/upper_limb/)<br/>14-DOF 双臂+腰部四相协同手势:<br/>Prep(提前起势) → Stroke(重音落点) → Hold(悬停) → Retract(落停/跨行扬停)"]

        VOICE --> CLOCK
        CLOCK --> FACE
        CLOCK --> LIMB
    end

    VOICE --> GATE
    FACE --> GATE
    LIMB --> GATE

    subgraph S4["Stage 4 · 门禁校验与同步调度 (gate.py & pipeline.py)"]
        GATE["verify_stage_bundle()<br/>• 原文哈希防篡改校验<br/>• 机器人 PCM WAV 规范校验<br/>• 三轨总时长对齐校验<br/>• 舵机越界与上肢最大角速度安全限幅"]
        DISPATCH["StagePipeline.dispatch()<br/>单调时钟同步下发 Audio + FaceTransport + UpperLimbTransport"]
        GATE --> DISPATCH
    end
```

---

## 2. 上游现代诗数据如何指导编排（`UpstreamReference`）

`intake.py` 会自动从 VFEngine（特别是现代诗 `studio.py` + `rpe_v6` + `expand_v1`）的输出中提取结构化信号填入 `PoemPacket.upstream_ref`，供编排器直接读取：

| 上游数据来源 | 提取字段 | 在编排层的映射作用 |
|---|---|---|
| `expansion_output.adopted_anchor` | `stance_and_relation`（发话姿态/温度）<br/>`world_scale` / `arc_turn` | 决定全诗 `global_tone`、面部基准俯仰角（如「俯身低语」微俯、「仰望」微抬）与转折句姿态切换 |
| `brief.expression_options[selected]` | `experience` / `movement` / `present_detail` | 提供情感推进路线，注入 `LLMChoreographer` 导演提示词 |
| `style_engine.final_diagnostics` | `attribution`（如 `haizi` / `beidao` / `shuting`） | 自动推断全篇节奏型 `rhythm_profile`（`solemn` / `gentle_flow` / `low_restrained`） |
| `poetry_agent.style.stylometry` | 逐行 `unpunctuated_break`（无标点跨行）<br/>`mid_line_space`（句中空格）<br/>`first_last_return`（首尾回环） | **无标点跨行**：声音切为 `sustain`（扬停缩短句间静音），上肢 `retract_mode` 切为 `carry_over`（悬停不断势）；<br/>**首尾回环**：末句手势自动呼应起句手势 |
| `poem.lines` 中的 `""` 空行 | `SpokenLine.stanza_index` / `is_stanza_end` | 自动过滤空朗读行，同时将节末停连拉长至常规句末的 `1.45x`，上肢强制 `full_neutral` 归位 |

---

## 3. 目录与接口分层

```text
performance/
├── contracts.py                # 全链路不可变数据契约与 JSON 序列化协议
├── intake.py                   # VFEngine 多入口诗稿与现代诗特征提取器
├── choreographer.py            # 舞台总编排器接口 (BaseChoreographer / Rule / LLM)
├── timeline.py                 # 声学主时钟校验与四相时间窗解析总线
├── gate.py                     # Fail-closed 安全门禁 (哈希/PCM/时长对齐/角速度限幅)
├── pipeline.py                 # StagePipeline 编译与三轨同步下发调度器
└── modalities/
    ├── voice/                  # 【声音板块】BaseVoiceBackend + Mock / SAPI / CosyVoice2 适配
    ├── face/                   # 【面部表情板块】BaseFaceBackend + 32路舵机5层控制器 + HTTP/DryRun 传输
    └── upper_limb/             # 【上肢动作板块】BaseUpperLimbBackend + 14-DOF 手势词典 + 四相轨迹与限幅
```

---

## 4. 各板块团队扩展指南

三个执行板块均通过注册表解耦，互不依赖内部实现：

1. **扩展声音后端**：继承 `BaseVoiceBackend` 实现 `compile(score, out_dir) -> VoiceArtifact`（返回实测句起点 `AcousticClock`），调用 `register_voice_backend("my_tts", MyVoiceBackend)`。
2. **扩展面部表情后端 / 硬件传输**：继承 `BaseFaceBackend` 或 `BaseFaceTransport`（如对接实机串口或新版头部 SDK），调用 `register_face_backend(...)`。
3. **扩展上肢动作词典 / 机械臂控制**：
   - 调整姿态角度：直接修改 `performance/modalities/upper_limb/lexicon.py` 中的 `ARM_GESTURE_DELTAS`；
   - 对接 ROS2 / 机器人全身控制器：继承 `BaseUpperLimbTransport` 实现 `send_frame(t, positions)` 并传入 `pipeline.dispatch(..., upper_limb_transport=MyRosTransport())`。

---

## 5. 快速运行验证

```powershell
# 使用离线模拟声音后端编译 VFEngine 诗稿并执行三轨同步 Dry-Run
python run_performance.py --input runs/b742eef93dae4c54aea75e3ef9ed5fd9.json --out runs/stage-demo --dry-run

# 使用已认可的夏木原生音频构建完整节目（先配置 sdk_root）
python run_program.py build --project examples/program-jianggan.json --out var/programs/jianggan-native-v1
```

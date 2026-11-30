# VERSEFORGE · 诗歌朗诵与机器人表演工作链

一条从**诗稿**到**舞台音频 + 面部动作**的可复现流水线：克隆指定音色念诗，按朗诵技法设计节奏与力度，
导出机器人可播放的 16 kHz 音频，并生成和音频时间轴对齐的表情指令流。

当前产物：七律《秋夜有寄》舞台版，音色命名为 **xiamu**。原始参考、筛选片段、逐句入选音频与参数均已归档；当前合成实际使用 `prompts/line0_prompt_16k.wav`（2.8 秒、16 kHz、单声道的干净合成参考），并非直接使用整段原始录音。

完整入口见 [xiamu 复现与机器人使用说明](docs/xiamu.md)。模型权重约 3.79 GiB，按 `configs/xiamu-model.lock.json` 下载并校验，不直接提交到普通 Git。

从仓库根目录检查素材和在机器人上直接播放（无需 SDK）：

```bash
python3 recitation/scripts/check_assets.py
python3 recitation/scripts/play_robot.py --dry-run
python3 recitation/scripts/play_robot.py
```

---

## 流水线

```
诗稿(带句读与重音标记)
   │
   ├─(1) 逐句合成 + 采样筛选 ──► lines/*.wav        排除词内换气 / 词边界错误
   │        CosyVoice2 零样本克隆，固定种子，多候选择一
   │
   ├─(2) 语速与停顿设计 ─────► master_24k.wav       逐句目标时长、分级停顿、力度弧线
   │        atempo 保音高，按 dB 目标做逐句增益
   │
   ├─(3) 舞台处理 ───────────► audio/*.mp3/.wav     房间底噪、开头留白、峰值归一
   │
   ├─(4) 表情时间轴 ─────────► stage/face_timeline.json   语义关键帧
   │
   └─(5) 表情导演 ───────────► 30 fps 帧流          分层延迟、缓动、呼吸、眨眼、注视、下颌
            模拟器 HTTP 或 机器人 servo_command.positions
```

## 目录

| 路径 | 内容 |
|---|---|
| `scripts/say.py` | 单句合成：参考音色 + 自然语言语气指令 |
| `scripts/read_poem9.py` | 逐句多次采样，自动淘汰词内换气，按目标时长微调 |
| `scripts/build_stage3.py` | 逐句增益、分级停顿、房间底噪、峰值归一 |
| `scripts/gen_timeline.py` | 从成品音频实测句起点，生成表情关键帧 |
| `scripts/face_director2.py` | 把关键帧变成连续动作流（眼神、下颌、呼吸、眨眼） |
| `scripts/play_with_face.py` | 播放音频同时按时间轴驱动模拟器 |
| `configs/poem_qiuye.json` | 诗稿、读音修正、每句语速与停顿 |
| `stage/face_timeline.json` | 生成的表情关键帧（随时间轴更新） |
| `audio/` | 舞台版 16 kHz / 24 kHz 与 mp3 |
| `docs/朗诵技巧笔记.md` | 停连、重音、语速节奏、语势、吟诵规则及其可实现性 |
| `docs/design.md` | 这一版的具体参数选择与依据 |

## 快速开始

环境（CPU 即可，实测 RTF ≈ 5–13）：

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
git clone https://github.com/FunAudioLLM/CosyVoice.git vendor/CosyVoice
# 权重放到 models/CosyVoice2-0.5B/（ModelScope: iic/CosyVoice2-0.5B）
```

合成一句，验证音色：

```bash
python scripts/say.py --text "更声欲尽火微红" --instruct "低沉、克制，像深夜独坐时低声自语" \
    --prompt prompts/line0_prompt_16k.wav --out work/test.wav
```

生成表情关键帧（读 `audio/` 里的成品，实测句起点）：

```bash
python scripts/gen_timeline.py
```

驱动面部模拟器（HAL Face Studio，默认 `http://127.0.0.1:8091`）：

```bash
python scripts/face_director2.py --seconds 62 --gaze-yaw 0.03
```

## 两个可移植的接口

- **音频**：`audio/秋夜有寄-舞台版-16k.wav` 是 16 kHz 单声道 PCM，可通过 `play_robot.py` 调用 ALSA `aplay` 直接播放，不使用 SDK。
- **表情**：任何时刻都是一帧 32 维归一化数组（0–1）。模拟器走 HTTP `/api/control`，
  真机走 `servo_command.positions`，同一组数值两边行为一致。

## 已知边界

- 面部通道共 32 路，其中 7/29/30/31 是空位；13/14/16/19 虽角度标定为 0，仍是已装配唇部舵机。
- 模拟器**不接受** TTS / 口型同步包，所以下颌由音频包络驱动，不是精确音素口型。
- 眼球 yaw 的左右符号取决于镜像舵机标定，实机需核一次；若出现对眼/外斜，把单侧增量取反。
- 音高调整会改变音色（实测 ±40 Hz 时音色相关降到 0.78），因此**不要用整句移调做语调**；
  语调靠语速、停顿、力度与文本句调。
- 参考音带背景音乐会连带克隆底噪，应选干净片段或改用合成音作参考。

## 许可与来源

- 合成引擎 [CosyVoice](https://github.com/FunAudioLLM/CosyVoice)（Apache-2.0），权重遵循其原始许可。
- `docs/朗诵技巧笔记.md` 为公开教学资料的整理，正文标注了来源链接。
- `audio/` 中的音频由本流水线生成；音色原始来源记录在 `sources/xiamu/provenance.json`。录音素材与模型源码的许可分别适用，模型开源许可不替代录音素材的权利。

# 朗读（TTS）系统交接文档

本文档供其他 agent / 协作者使用朗读系统。朗读侧与文本创作侧（poetry_model）独立，共享一块 GPU。

## 一、系统概况

- 引擎：IndexTTS-2.5（`recitation/vendor/IndexTTS`，提交 `d9e41aac`，勿动）。
- 工作目录：`recitation/work/indextts25-lora/`（所有工具、脚本、产物在这里）。
- 环境：`recitation/vendor/IndexTTS/.venv`（Python 3.10，隔离环境，不动 conda base）。
- 两个音色（零样本/微调混合，见下）。

## 二、音色预设

目录 `voices/`，每个音色一个 `preset.json`：

| 音色 | 模型目录 | 音色参考 | 默认情绪 | 默认语速 | 用途 |
|---|---|---|---|---|---|
| `xiamu`（夏木） | `epoch_model_e1`（微调，已认可） | `references/speaker-low.wav` | opening | 1.65 | 柔情/郁闷诗 |
| `dongqing`（董卿） | `models/IndexTTS-2.5`（基座，零样本） | `voices/dongqing/reference.wav` | turn | 1.4 | 力量/大气诗 |

`voices/{xiamu,dongqing}/preset.json` 是完整配方，生成时按它取"模型目录+音色参考+情绪参考+语速"。

## 三、断句格式

在 `text` 里用符号控制停顿，**标记会被移除、不读出**：

| 标记 | 含义 |
|---|---|
| `/` | 提示断句（停顿由模型自定，不插固定静音） |
| `//` | 明显停顿（句间/韵段结束） |
| 换行 / 空行 | 行末 / 段落 |

**节奏规则（看词语，不套死板模式）**：
- 七言 = 4-3（前四字一般不断）：`竹杖点阶/声未停`
- 五言 = 2-3：`千山/鸟飞绝`
- 二字叶韵句（如定风波"谁佐/休问/归去"）单独短读。

**分词（不拆词）**：不写 `/` 时，系统用 jieba 分词按词边界自动切（如不把"深圳/海平面/吞吞吐吐"拆开）。写了 `/` 时以你的标记为准。

## 四、结构化请求接口

请求是一个 JSON。`voice` 与 `text` 必填，其余可省略用默认。样板见 `recitation_request.sample.json`。

```json
{
  "voice": "dongqing",
  "text": "竹杖点阶/声未停，//晒光石面/碎还明。",
  "emotion": "力量",
  "speed": "快",
  "overrides": {
    "emo_alpha": 0.8,
    "duration_factor": null,
    "spk_audio_prompt": null,
    "emo_audio_prompt": null,
    "segments": null,
    "boundary_fade_ms": 20,
    "loudness_lufs": -23.0
  }
}
```

### 字段说明

| 字段 | 取值 | 说明 |
|---|---|---|
| `voice` | `xiamu` / `dongqing` | 必填 |
| `text` | 带 `/` `//` 标记的诗稿 | 必填 |
| `emotion` | `力量`/`温柔`/`舒缓`/`明朗`/`轻快`/`自定` | 映射：力量→turn、温柔→opening、舒缓→closing、明朗/轻快→development、自定/缺省→self。**轻快 = 快语速 + 最小句间空白**（句间停顿减半，不是平均语速） |
| `speed` | `慢`/`中`/`快` | 映射：1.9 / 1.65 / 1.4 |
| `overrides.emo_alpha` | 0–1 | 情绪混合强度，默认 0.8 |
| `overrides.duration_factor` | 数值 | 覆盖 `speed` 精确控速 |
| `overrides.spk_audio_prompt` | 音频路径 | 自定义音色参考 |
| `overrides.emo_audio_prompt` | 音频路径 | 自定义情绪参考 |
| `overrides.segments` | 数组 | **覆盖 `text` 的 `/` 解析**，特殊断句用；格式 `[{"text":"竹杖点阶","gap":0.05},…]` |
| `overrides.boundary_fade_ms` | 毫秒 | 段尾淡出，默认 20 |
| `overrides.loudness_lufs` | dB | 响度统一，默认 -23 |

### 特殊断句示例（segments 覆盖）

```json
{
  "voice": "dongqing",
  "emotion": "力量",
  "speed": "快",
  "segments": [
    {"text": "竹杖点阶", "gap": 0.05},
    {"text": "声未停，", "gap": 0.2}
  ]
}
```

## 五、生成接口与工具

### 5.1 单条请求接口（供其他 agent 直接调用）

`recitation.py`：读 JSON 请求 → 生成音频 → stdout 返回结果 JSON（含音频路径）。

```bash
cd /home/cwadmin/verseforge-gpu/recitation/work/indextts25-lora
PY=/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS/.venv/bin/python

# 方式1：JSON 文件
$PY recitation.py --request req.json
# 方式2：JSON 字符串
$PY recitation.py --request-json '{"voice":"dongqing","text":"竹杖点阶/声未停，//…","emotion":"力量","speed":"快"}'
# 方式3：stdin
echo '{...}' | $PY recitation.py
```

返回 JSON 样例：
```json
{"audio":"…/full.wav", "lufs":"…/full_lufs.wav", "duration_s":63.0,
 "params":{"voice":"dongqing","emo":"…/expression-turn.wav","duration_factor":1.4},
 "out_dir":"…", "segments":["竹杖点阶","声未停，",…]}
```

调用方解析 stdout 的 `audio`/`lufs` 字段即可拿到音频路径。请求字段定义见第四节。

### 5.2 批量候选工具（比赛时多出几条挑）

`gen_batch_parallel.py`：

```bash
$PY gen_batch_parallel.py --text 诗稿.txt --time-budget 120      # 按时间预算定候选数
$PY gen_batch_parallel.py --text 诗稿.txt --preheat --time-budget 120  # 预热挂起等诗稿
```

- `--time-budget 120`：生成时间预算（秒），按诗长自动定候选数（短诗多、长诗少）。
- `--n N`：手动指定候选数；`--parallel 2`：2 路安全，3 路 OOM。
- 每个候选输出：`candNNN_full.wav`、`_full_lufs.wav`、`_timeline.json`、`_timeline.srt`、`_timeline_chars.json`。

### 5.3 逐字时间轴 + 打包取回（v2，无漂移）

`recitation.py` 生成时已保存 `manifest.json`（分段清单：每段文字 + 停顿）。

```bash
# 生成逐字时间轴（whisper 词级对齐，绝对时间与录音一致，不漂移）
$PY gen_timeline_request.py --dir work/requests/<时间戳>

# 打包成自校验 bundle（音频 + 时间轴 + 分段清单 + 哈希/时长/越界检查）
$PY bundle_audio.py --dir work/requests/<时间戳>
```

`gen_timeline_request.py` 输出 `timeline_chars.json`：
```json
{"total_s": 55.58, "segments": [...], "chars": [
  {"char":"终","start_s":0.0,"end_s":0.76,"seg":"终于看到海了，","text":"终于看到海了，"}, ...],
 "check": {"audio_sha256":"…", "audio_duration_s":55.58, "timeline_last_end_s":55.12,
            "out_of_bounds_chars":0, "out_of_bounds_ok":true}}
```

**取回方法**：整目录 `bundle.tar.gz` 下载（含 full.wav / full_lufs.wav / manifest.json / timeline_chars.json / checksums.txt / bundle.json），解压后用 `checksums.txt` 校验，用 `bundle.json` 里 `out_of_bounds_ok` 与 `audio_duration_s` 核对。

**注意**：时间轴由 whisper 词级时间戳对齐，精确到字但不等于人工逐字验收；旧版脚本累加裁尾前时长会漂移，已废弃，勿再用。

## 六、关键规则与坑（务必遵守）

1. **只用原始输出**：不要对生成音频做 trim / 长淡出，会裁掉鼻音韵尾（"向/原/字/义/日"等末字收音丢失）。
2. **只做 20ms 边界淡出**（`boundary_fade`）：压掉段尾早停阶跃/边界突发杂音。
3. **不要**加 `min_new_tokens`（补出杂音）；**不要**调低 `repetition_penalty`（默认 10.0 防重复崩溃）。
4. **duration_factor 不要 < 1.4**（太低截韵尾）。
5. 响度统一 -23 LUFS；不做变速/变调/逐字拼接/均匀慢放。
6. 生成后**必须人工听评定稿**（自动检查≠人工验收）。
7. 微调音色有"读快/截韵尾"副作用；已放弃微调董卿，董卿用零样本。

## 七、显存协调

- 朗读(TTS) 与 文本(poetry_model) 共享 32GB GPU。
- TTS 每进程 fp32 峰值约 11GB → **最多 2 路并行**；poetry_model 训练占显存时会挤 OOM，需错开或用 `--preheat` 预热。

## 八、关键文件位置

- 工具：`recitation/work/indextts25-lora/recitation.py`（主接口）、`gen_batch_parallel.py`、`gen_batch.py`、`gen_timeline_request.py`（逐字时间轴）、`bundle_audio.py`（打包取回）、`extract_codec_v25_local.py`、`train_v25_local.py`
- 音色预设：`voices/{xiamu,dongqing}/preset.json`
- 接口样板：`recitation_request.sample.json`
- 规则：`USAGE_RULES.md`
- 夏木认可检查点：`frozen/e1-approved-20261202/`
- 董卿语料：`recitation/work/dongqing-training/`（606 段 36.7 分钟，自动转写含错字）

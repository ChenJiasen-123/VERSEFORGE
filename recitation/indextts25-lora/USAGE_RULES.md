# 语音模型使用规则（IndexTTS-2.5 / e1）

本文是朗读（配音）侧的经验规则汇总，比赛与日常生成都应遵守。文本创作侧（poetry_model）另有一套，不在此范围。

---

## 1. 模型与检查点

- **唯一认可基线**：`e1`（音色微调、完整性好、用户听评通过）。
  - LoRA：`shortrun_checkpoints/epoch_1.pt`（或冻结副本 `frozen/e1-approved-20261202/checkpoints/epoch_1.pt`）
  - 合并权重：`epoch_export/e1.pth`（456 键，strict=True 0/0）
  - 可直接用的模型目录：`epoch_model_e1/`
- **引擎**：IndexTTS-2.5 @ `d9e41aac89fd00b3d71497fddb287b7f24613712`（`recitation/vendor/IndexTTS`，勿动）。
- **不要**：覆盖 e1、改用已退化的 frozen/A/B、或换成最新 main 分支。

## 2. 音色、情绪、语速（已验证配方）

### 音色（双音色）

| 音色 | 模型目录 | 音色参考 | 用途 |
|---|---|---|---|
| xiamu（夏木） | `epoch_model_e1`（微调） | `references/speaker-low.wav` | 柔情/郁闷诗 |
| dongqing（董卿） | `models/IndexTTS-2.5`（基座零样本） | `voices/dongqing/reference.wav` | 力量/大气诗 |

### 情绪方向（→ 情绪参考）

| emotion | 情绪参考 | 说明 |
|---|---|---|
| 力量 | turn（扬起） | 有力、上扬 |
| 温柔 | opening（低稳含情） | 低稳、深情 |
| 舒缓 | closing（舒缓） | 柔和、收束 |
| 明朗 / 轻快 | development（舒展） | 舒展、明快 |
| 自定 / 缺省 | self（说话人自身参考） | 让模型自己定 |

### 语速

| speed | duration_factor |
|---|---|
| 慢 | 1.9 |
| 中 | 1.65 |
| 快 | 1.4 |

### 其它固定参数

emo_alpha=0.8，text_normalization=False，max_mel_tokens=450，fp32（不用 bf16/cuda_kernel/deepspeed/accel/compile/qwen_emo）。

### "轻快"的定义（重要）

**轻快 = 快语速 + 最小句间空白**（不是靠平均语速，而是靠减停顿）。`emotion="轻快"` 时：句间停顿减半（`//` 0.18→0.06s，`///` 0.35→0.15s），`/` 仍为 0（模型自定）。

## 3. 分段与停顿标记

文本里用符号控制停顿，**标记会被移除、不读出**：

| 标记 | 含义 |
|---|---|
| `/` | 提示断句（停顿由模型自定，不插固定静音） |
| `//` | 明显停顿（句间/韵段结束） |
| `///` | 段落停顿 |
| 换行 | 行末 |
| 空行 | 段落 |

**断句节奏看词语，不套死板模式**：
- 七言 = **4-3**（前四字一般不断）：`竹杖点阶/声未停`
- 五言 = **2-3**：`千山/鸟飞绝`
- 二字叶韵句（如定风波的"谁佐/休问/归去"）单独短读。

**分词（不拆词）**：不写 `/` 时，系统用 jieba 分词按词边界自动切（不把"深圳/海平面/吞吞吐吐"等词拆开）；标点保留在段内。写了 `/` 时以标记为准。

## 4. 后处理规则（踩过的坑，务必遵守）

1. **只用原始输出**：不要对生成音频做 trim（裁剪）或长淡出，否则会**裁掉鼻音韵尾**（"向/原/字/义/日"等末字收音丢失）。
2. **边界淡出**：每段"话音结束处"做 **20ms 升余弦淡出**（压掉早停阶跃/边界突发杂音），阈值 -55dB 判定话音结束。这是唯一允许的淡出。
3. **后处理固定配方**：原始输出 + 20ms 边界淡出 + **+2 半音重采样升调**（音调+语速+音色一起升，纯插值无机械感）+ **峰值归一化到 0.99（最大）**；不做相位声码器变调/LUFS 归一化/逐字拼接/均匀慢放。
4. **不要**加 `min_new_tokens`（会补出杂音）。
5. **不要**调低 `repetition_penalty`（默认 10.0 是防重复崩溃的必要值，调低会一直重复不停）。
6. **duration_factor 不要 < 1.4**：太低（1.35）会把韵尾挤掉、语速也偏赶。

## 5. 生成接口与工具

### 5.1 单条请求接口（供其他 agent 直接调用，推荐）

`recitation.py`：读 JSON 请求 → 生成音频 → stdout 返回 JSON（含音频路径）。

```bash
cd recitation/work/indextts25-lora
PY=/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS/.venv/bin/python
$PY recitation.py --request req.json                    # JSON 文件
$PY recitation.py --request-json '{"voice":"dongqing","text":"…"}'   # JSON 字符串
echo '{...}' | $PY recitation.py                        # stdin
```

返回 JSON 含 `audio`（原始）/ `out`（最终，+2半音重采样+峰值到最大）字段（音频路径）、`duration_s`、`params`、`segments`。请求字段定义见 `recitation_request.sample.json` 与 `HANDOFF.md` §4。

### 5.2 批量候选工具（比赛时多出几条挑）

`gen_batch_parallel.py`：

```bash
cd recitation/work/indextts25-lora
# 按时间预算自动定数量（默认 120s，长诗少出短诗多出）
python gen_batch_parallel.py --text 诗稿.txt --time-budget 120

# 预热挂起：先加载模型，等诗稿文件出现自动开跑
python gen_batch_parallel.py --text 诗稿.txt --preheat --time-budget 120

# 跳过时间轴（赶时间时）
python gen_batch_parallel.py --text 诗稿.txt --n 6 --no-timeline
```

- 每个候选自动输出：`candNNN_full.wav`、`_full_lufs.wav`、`_timeline.json`（段级+字级估算）、`_timeline.srt`、`_timeline_chars.json`（精确逐字）。
- **风格变化**：`--emo` 多情绪 × `--duration-factor` 多语速组合轮换（若该功能被改动，参考 §6 恢复）。
- 候选数 = `时间预算 / (段数 × 1.8s)`；段越多越慢。

## 6. 并发 / 显存协调

- 语音(TTS) 与 文本(poetry_model) **共享同一块 32GB GPU**。
- TTS 每进程 fp32 峰值约 11GB → **最多 2 路并行安全**；3 路会 OOM。
- 文本侧训练占显存时，TTS 生成会被挤 OOM → 需错开或用 `--preheat` 预热后等显存空。

## 7. 禁止事项

- 不覆盖 e1 检查点、不覆盖原始录音/认可音频。
- 不改 conda base、不改系统服务、不写凭据进日志/源码。
- 不后期变调、逐字拼接、均匀慢放来"修"音频。
- 不把候选数据当成"已人工校对"。
- 生成后**必须人工听评**才定稿（自动检查≠人工验收）。

## 8. 比赛流程（文本→配音）

1. **出诗**（poetry_model 侧）：一道题生成多首诗，人工选一首。
2. **配音**（本侧）：把选中的诗存成文本（可按语义打 `/` 停顿标记），用 `gen_batch_parallel.py --preheat` 预热，诗稿一到 2 分钟内出多组候选。
3. **选稿**：人工听评挑一组（重点：韵尾完整、无杂音/机械伪影、断句节奏自然、力量感/语气贴合）。
4. 选中组归档：完整音频 + 逐段 + 逐字时间轴 + 参数 + 哈希。

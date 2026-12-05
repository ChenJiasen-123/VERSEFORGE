# 朗读接口包（IndexTTS-2.5 双音色）

供其他 agent 调用音频模型生成诗歌朗诵，并取回逐字时间轴 + 长断句标识。

## 快速开始（生成音频）

```bash
cd <本目录>
PY=/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS/.venv/bin/python
export INDEX_TTS_ROOT=/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS

$PY recitation.py --request-json '{"voice":"dongqing","text":"…","emotion":"轻快","speed":"快"}'
```
返回 JSON（stdout）：`audio`（原始 full.wav）、`out`（最终 full_out.wav = 原始×gain）、`out_dir`。

## 逐字时间轴 + 长断句 + 取回

```bash
$PY gen_timeline_ctc.py --dir <out_dir>   # 字符级 CTC 对齐 → timeline_chars.json
$PY bundle_audio.py --dir <out_dir>       # 打包 bundle.tar.gz（自校验）
```

取回 `bundle.tar.gz` 后：
- `timeline_chars.json`：chars（逐字 start/end/seg_index/estimated/pause_after_s）、segments、pauses。
- `pauses[].type` = `长断句` / `短停` → 长断句位置标识。
- `checksums.txt` 校验哈希；`bundle.json` 核对 `out_of_bounds_ok` / `audio_duration_s`。

## 文件说明

- `recitation.py` — 朗读接口（生成音频，输出 = 原始×0.75 幅度，不统一响度；自动存 manifest.json）。
- `gen_timeline_ctc.py` — 逐字时间轴（wav2vec2 CTC 字符级强制对齐，onset 式边界，OOV 标 estimated）。
- `bundle_audio.py` — 打包取回（音频+时间轴+分段清单+哈希/时长/越界检查）。
- `download_w2v2_zh.py` — 下载中文 wav2vec2 对齐模型（经 hf-mirror，已下载在机器上）。
- `recitation_request.sample.json` — 请求字段样板。
- `HANDOFF.md` / `USAGE_RULES.md` — 交接文档 / 使用规则。
- `voices/{xiamu,dongqing}/preset.json` — 双音色预设。

## 关键概念（速记）

- 双音色：xiamu(夏木/柔情)、dongqing(董卿/力量)。
- emotion：力量→turn、温柔→opening、舒缓→closing、明朗/轻快→development、自定→self。
- 轻快 = 快语速 + 最小句间空白（句间停顿减半 0.18→0.06s）。
- 断句：写 `/`(提示) `//`(明显停顿)；不写则 jieba 分词按词边界自动切（不拆词）。
- 响度：**不统一**，输出 = 原始 × 0.75（gain，3/4 幅度）；可 `overrides.gain` 覆盖。
- 逐字时间轴：CTC 峰位=字 onset，end=下一字 onset；OOV 字 estimated；非人工逐字验收。

## 依赖

- 模型权重在机器上（`epoch_model_e1`、`models/IndexTTS-2.5`、`references/`、`asr_models/wav2vec2-zh-cn`），本包不含。
- Python 环境：`recitation/vendor/IndexTTS/.venv`（torch/torchaudio/transformers/jieba）。

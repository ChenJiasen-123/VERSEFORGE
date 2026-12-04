# 朗读接口包（IndexTTS-2.5 双音色）

供其他 agent 调用音频模型生成诗歌朗诵。

## 快速开始

```bash
cd <本目录>
PY=/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS/.venv/bin/python
export INDEX_TTS_ROOT=/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS

# 单条生成（推荐）
$PY recitation.py --request-json '{"voice":"dongqing","text":"竹杖点阶/声未停，//…","emotion":"力量","speed":"快"}'
```

返回 JSON（stdout）：`{"audio":"…/full.wav","lufs":"…/full_lufs.wav","duration_s":…,"out_dir":"…"}`，取 `audio`/`lufs` 即音频路径。

## 逐字时间轴 + 取回打包

```bash
$PY gen_timeline_request.py --dir <out_dir>   # 生成 timeline_chars.json（含哈希/时长/越界检查）
$PY bundle_audio.py --dir <out_dir>           # 打包 bundle.tar.gz（自校验）
```

取回 `bundle.tar.gz`，解压后用 `checksums.txt` 校验、`bundle.json` 核对时长/越界。

## 文件说明

- `recitation.py` — 朗读接口（读 JSON 请求，生成音频，返回路径；自动存 manifest.json 分段清单）。
- `gen_timeline_request.py` — 逐字时间轴（whisper 词级对齐，绝对时间与录音一致，无漂移）。
- `bundle_audio.py` — 打包取回（音频+时间轴+分段清单+哈希/时长/越界检查）。
- `recitation_request.sample.json` — 请求字段样板。
- `HANDOFF.md` — 完整交接文档。
- `USAGE_RULES.md` — 使用规则。
- `voices/{xiamu,dongqing}/preset.json` — 双音色预设。

## 关键概念（速记）

- 双音色：xiamu(夏木/柔情)、dongqing(董卿/力量)。
- emotion：力量→turn、温柔→opening、舒缓→closing、明朗/轻快→development、自定→self。
- 轻快 = 快语速 + 最小句间空白（句间停顿减半 0.18→0.06s）。
- 断句：写 `/`(提示断句) `//`(明显停顿)；不写则 jieba 分词按词边界自动切（不拆词）。
- 七言 4-3、五言 2-3（古典诗）；现代诗按词边界。
- 逐字时间轴：whisper 词级对齐，精确到字但不等于人工逐字验收。

## 依赖环境

- 模型与权重已在机器上（`epoch_model_e1`、`models/IndexTTS-2.5`、`references/`），本包不含权重。
- Python 环境：`recitation/vendor/IndexTTS/.venv`（含 torch/jieba/librosa/pyloudnorm/faster_whisper 等）。

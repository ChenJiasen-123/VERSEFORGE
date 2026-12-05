# IndexTTS 2.5 朗读工具（GPU 侧留档）

本目录是 GPU 主机 `cwadmin@113.108.63.33:/home/cwadmin/verseforge-gpu/recitation/work/indextts25-lora` 中代码文件的版本留档，2026-12-05 同步。音色参考 wav、模型与生成产物不入库。

- `recitation.py`：朗读请求入口（JSON → 音频），含音色预设、`+2` 半音重采样与峰值归一化。
- `gen_timeline_ctc.py`：用 wav2vec2 中文 CTC 对齐最终交付音频 `full_out.wav`，输出逐字时间轴。
- `bundle_audio.py`：打包交付 bundle。
- `HANDOFF.md` / `USAGE_RULES.md`：交接文档与使用规则。
- `recitation_request.sample.json`：请求示例（`dongqing`，`pitch_semitones=2.0`，`peak_target=0.99`）。
- `voices/dongqing/preset.json`：董卿音色预设。

脚本内的绝对路径指向 GPU 主机，仓库内仅供版本管理与审阅，不能直接在 Windows 运行时使用；实际运行以服务器 `recitation/work/indextts25-lora/` 为准。

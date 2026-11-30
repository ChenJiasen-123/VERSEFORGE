# xiamu 音色与诗歌表演资源

用户确认：xiamu 指目前《秋夜有寄》舞台版使用的音色。本目录区分原声来源、实际合成参考、逐句入选结果与舞台成品，避免换目录后丢失音色或节奏设置。

## 已入库的内容

- `configs/voice_xiamu.json`：音色入口、默认语气、参考音指纹和资源路径。
- `prompts/line0_prompt_16k.wav`：实际逐句合成使用的 2.8 秒干净参考音，保留原始浮点 WAV 字节。
- `sources/xiamu/`：原始录音、16 kHz 转换、候选截取、去噪参考与筛选记录；来源元数据移除了会过期的 CDN 签名和请求头。
- `assets/line_takes/qiuye_v9/`：八句入选音频、原始 take 和种子/时长记录，无需重新加载语音模型即可重做舞台处理。
- `configs/poem_qiuye.json`：展示原文、仅供合成的读音替字、句长、分级停顿、力度与整体速度。
- `audio/`：现有 16 kHz、24 kHz WAV 与 MP3 成品。
- `stage/face_timeline.json`：表情关键帧；`scripts/face_director2.py` 生成连续表情帧流。
- `stage/envelopes/`：与音频 SHA-256 绑定的嘴部包络，播放已有舞台版时无需在机器人上加载 Torch；更换音频不会误用旧包络。
- `archive/experiments/`：原 TTS 工作目录中的实验脚本，保留历史参数；其中的本机路径不作为跨平台入口，正式入口为 `scripts/`。
- `configs/xiamu-assets.lock.json`：随库素材的 SHA-256 校验清单。
- `configs/xiamu-model.lock.json`：实际使用的 CosyVoice 源码提交、Matcha-TTS 子模块提交及 13 个必要模型文件的大小和 SHA-256。

## 机器人直接播放

```bash
cd /home/robot/workspace/VERSEFORGE
python3 recitation/scripts/check_assets.py
python3 recitation/scripts/play_robot.py --dry-run
python3 recitation/scripts/play_robot.py
# 指定输出设备时：
python3 recitation/scripts/play_robot.py --device default
```

播放使用系统 `aplay`，无需 Torch、CosyVoice、GPU 或 SDK。同步和校验不会自动发声，也不会驱动机器人表情或运动。

## 从文本重新合成

在独立 Python 环境中安装 `recitation/requirements.txt`，另安装 FFmpeg。当前参考环境是 Windows CPU；机器人为 Linux aarch64，不可把 Windows 虚拟环境直接复制过去。完整合成依赖检查与播放检查分别运行。

```bash
python recitation/scripts/fetch_runtime.py --engine
python recitation/scripts/fetch_runtime.py --model
python recitation/scripts/check_assets.py --models --runtime
python recitation/scripts/say.py --voice xiamu --text "孤灯照壁夜初凉" --out recitation/work/test.wav
```

默认语气为“低沉、克制，像深夜独坐时低声自语”；可用 `--instruct` 调整。`--prompt` 可明确覆盖参考音，`--seed` 固定采样种子。对零样本带转写模式，显式传 `--instruct "" --prompt-text "参考音的准确转写"`。

模型约 3.79 GiB，保存在被 Git 忽略的 `recitation/models/`。下载分支名本身并不固定内容，所以下载完成还要逐文件核对锁中的 SHA-256；不匹配时停止，不默默升级音色模型。`vendor/`、`models/`、`.venv/` 均不作为普通 Git 二进制提交。

逐句合成和舞台处理：

```bash
python recitation/scripts/read_poem9.py
python recitation/scripts/build_stage3.py --breath-db -54 --out qiuye_stage3
```

若尚未新合成，舞台脚本自动使用入库的八句 take。生成 `recitation/work/out/qiuye_stage3/master_24k.wav` 后，用 FFmpeg 导出播放格式：

```bash
ffmpeg -y -i recitation/work/out/qiuye_stage3/master_24k.wav -ar 16000 -ac 1 -c:a pcm_s16le recitation/work/qiuye_16k.wav
ffmpeg -y -i recitation/work/out/qiuye_stage3/master_24k.wav recitation/work/qiuye.mp3
```

先试听并核对停连、音量和清晰度，再替换舞台成品。读音替字仅用于 TTS，不能替代诗稿文本复核。`VERSE_MODEL`、`COSYVOICE_DIR`、`VERSE_PROMPT`、`VERSE_POEM_CONFIG`、`VERSE_WORK`、`FFMPEG` 可覆盖默认路径。

## 参考与许可

原始录音来源见 `sources/xiamu/provenance.json`；不把模型 Apache-2.0 许可表述为录音素材的授权。引擎上游为 [CosyVoice](https://github.com/FunAudioLLM/CosyVoice)，模型上游为 [iic/CosyVoice2-0.5B](https://www.modelscope.cn/models/iic/CosyVoice2-0.5B)。

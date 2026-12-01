# 夏木原生声音的节目素材

`robot_16k.wav` 来自仓库认可的 `recitation/audio/jianggan-approved.wav`：先用 `synthesize.py --replay` 逐字节重建，再仅重采样到机器人支持的 16 kHz PCM16。原认可音频和四句 take 不变；`audio_report.json` 保存派生音频哈希。

`face_timeline.json` 根据原生 take 的 PCM 活跃区与组装时的采样点偏移测量起止时间。示例只放置中性表情以验证打包；诗意表情由 API 编排另行生成。这些锚点不是字级对齐或实机同步证据。

重建派生素材（输出目录必须为空）：

```powershell
python -m pip install -r recitation/runtime/bridge-requirements.txt
python recitation/scripts/produce_program_audio.py --plan recitation/configs/jianggan.json --replay --out var/jianggan-replay
```

`examples/program-jianggan.json` 和 `program-jianggan-expressive.json` 使用这些素材。构建前按本机位置设置项目的 `sdk_root`。新诗默认由同一夏木 IndexTTS 声音原生生成，不复用示例的语音或语义表情。

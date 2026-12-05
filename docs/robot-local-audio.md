# 控制台实机声音通道

实机节目仍由 SSH 上传、校验并在机器人上运行。默认音频改为：

```text
节目包 WAV → 机器人本机 paplay → PulseAudio APE sink → ALSA → 扬声器
```

`RobotDeployer.check/play` 明确传入 `--audio-backend local`。运行器预检必须找到
`paplay`、`pactl` 和包含 `hw_APE` 的输出设备；缺失则报错，不回退到 HDMI 或 HAL。
播放前取消该输出设备静音，并设为 80% 音量。采样率由 WAV 头和 PulseAudio 处理。

面部与身体继续使用节目包原时间轴和现有 ROS2 控制通道。该声音通道不发送
HAL START/PROCESSING/END，也不把音频再次送入 Audio2Face；口型来自预编译面部轨。
软件时间轴与播放器启动靠近，但没有声卡起播回执，不能宣称测得了 DAC 级同步。

停止按钮沿用远端停止标记；SIGINT/SIGTERM/SIGHUP 和停止标记会进入运行器清理，
只终止本次创建的 paplay 子进程。失败和超时也终止该播放器，并恢复原有头部控制。
正常结束需检查 paplay 退出码，报告 `audio_process_completed=true`；这表示播放器完成，
不代表已经通过人耳确认。遥测记录 `audio_backend=local_paplay`、`audio_files=1`，
HAL `audio_chunks=0` 属于预期。

旧 HAL 音频流仅供运行器显式 `--audio-backend hal` 诊断，控制台不默认使用。
仿真保持不启动真实播放器。

依据：机器人 `AUDIO_PLAYBACK_FLOW.md`（2026-12-05）的本机直放记录；
其中长流 underrun 的观察支持切换播放通道，但不能单凭该日志认定全部 underrun 根因。

## 控制台模型选择与22式幅度（2026-12-05）

稿件的“查看时间轴与三维排演”入口提供朗读设置。模型来自 GPU 服务器已有
`recitation.py` 预设：夏木使用 IndexTTS-2.5 E1，董卿使用基座零样本参考音色。
可选情绪、快/中/慢、1–3 条试听；高级参数为情绪强度、语速系数及声音幅度 gain。
默认 gain=0.75（原始波形的3/4，约 -2.5dB），不做 LUFS 归一化。
语速系数越大越慢。参数会进入试听缓存标识，改设置不会误用另一组参数的音频。

连接配置沿用 `performance.cangwu_audio.config_path()`；配置及凭据留在本机，
不进入仓库。控制台调用服务器 `generate(request, outdir)` 原生函数并校验参数回执，
不改服务器模型或权重。
两种预设均已真实合成短句，实际参数与选择一致；董卿预设另通过控制台 HTTP API 验证。
返回的原始 `full.wav`、增益版 `full_out.wav`、清单和原始 `timeline_chars.json`
会一起保存并校验哈希。默认运行服务器 `gen_timeline_ctc.py`（v3），不再调用 Whisper
对齐，也不在失败时退回逐句/词内均分。CTC 原始字起止时间直接映射为
`text_timeline.json`，供字幕和口型共用；`estimated`、停顿与来源哈希一并保留。
字边界是 onset 到下一 onset，不等于人工逐字发音验收；OOV 插值字仍明确标记。
试听和排演均使用同一增益音频，只转换采样率，不再改响度或速度。
新批次与节目记录 `gpu-ctc-v3-gain-1`；默认生产不复用旧 LUFS/Whisper 缓存。

本次《终于看到海了，在深圳！》排演采用更新的22式清单
`bf96e66975fcbcf3be0b1d0f53d42a74e8c322656ed5b137035e603652ed43ff`，
Agent 选择第 1、2、5、4、9、20、8、12 式，28 个身体目标姿态与清单采样值
的最大差小于 `1e-6`。身体/头部倍率均为 1，采用 `body-profile-poem22.json`，
没有通用微幅配置的限幅。预览顶部显示参考集、倍率和限幅状态。
本轮没有实际驱动机器人；机器人 SSH 在复查时不通，不能据此宣称实机效果已验收。

本机 Windows 回归共 72 项通过，覆盖模型参数、试听缓存、已选音频保持、口型、
排演编译、启动器版本识别及22式原幅度。状态文件采用原子替换，并重试 Windows
短暂读锁，避免合成线程完成后界面仍停留在“生成中”。

### CTC + gain 默认链路实测

Windows 控制台通过 GPU 服务器原生合成两句10字短诗，未指定音频设置：
默认 gain=0.75、夏木、中速，返回9.66秒音频和 CTC 10字（估计0字）。
采用此试听后成功构建四轨排演，10个口型事件的起止与源 CTC 完全一致，
节目 WAV 哈希与所选试听相同；b/p/m 闭唇和22式原幅度保留。
测试只制作预览，未驱动机器人。

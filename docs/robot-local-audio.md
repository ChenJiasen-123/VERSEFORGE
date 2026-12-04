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

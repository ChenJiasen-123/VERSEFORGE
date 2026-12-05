# 工作台：苍梧音频

配置用户级 `audio-ssh.json` 后，All-in-One 的默认预览和音频生产使用苍梧的 IndexTTS-2.5 / CUDA / 夏木 E1 微调权重，而不是本地 SAPI。配置文件默认放在 Windows 的 `%LOCALAPPDATA%/VerseForge/`，也可通过 `VERSEFORGE_AUDIO_SSH_CONFIG` 指定。字段为 `host`、`port`、`user`、`project`（服务器上的 VerseForge 音频工程绝对路径）。SSH 主机密钥必须已在当前用户的 `.ssh/known_hosts` 中。支持已授权的 SSH 密钥、进程级 `VERSEFORGE_AUDIO_SSH_PASSWORD` 或同目录的当前 Windows 用户加密凭据 `audio-ssh.credential`。不要把凭据提交到 Git。

新诗的朗读方案仍由本地工作台通过已有的 DeepSeek 客户端规划和审校，API 凭据不发送到苍梧。有经过校验的现成方案时，可直接复用方案、不调用规划模型。

每次从苍梧的只读冻结副本校验夏木 E1 权重（SHA-256 c806addb…），不改基础模型。每次新生成使用独立远程临时目录；传回 16 kHz 单声道 PCM16 WAV、逐句时间轴、音频报告和读法方案，核对 WAV 的哈希与时长之后再交给原有动作流程。已有播放包不会被覆盖。默认朗读目前接受 1–30 个非空诗句；苍梧失败时不会静默换回旧音色。开发测试仍可显式选用 mock。

这一步仅替换音频生成。逐句时间轴不是逐字口型时间；生成预览不会向实机发送播放命令。

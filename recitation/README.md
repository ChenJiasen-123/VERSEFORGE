# 固定夏木音色的原生诗歌朗读

默认声线为 **xiamu-poetry**，使用 IndexTTS-2.5。当前基准是用户认可的《江干送人之东瀛》完整原生版，约 31 秒。高、低音区属于同一音色；不同句按诗意选择不同表达参考，不复制一个腔调。

另有 **dongqing** 音色（基座零样本 + 董卿参考），配置见 `configs/voice-dongqing.json`：默认 **+2 半音重采样**升调，并做峰值归一化到 0.99；xiamu-poetry 仍为 0 半音。用 `synthesize.py --voice dongqing` 切换。

完整说明见 **[调用模型与部署教程](docs/tutorial.md)**，包括环境安装、模型调用、起承转合、字内变化、音高核查、Python 调用、完整教学音频与故障排查。

实际测试平台和检查结果见[验证记录](docs/verification.md)。

## 先听或回放

- [认可完整音频](audio/jianggan-approved.wav)
- [固定音色配置](configs/voice.json)
- [四句表演方案](configs/jianggan.json)
- [音高范围基线](configs/pitch-baseline.json)

```bash
python recitation/scripts/check_assets.py
python recitation/scripts/synthesize.py --replay --output-dir recitation/work/replay
```

这两条命令不加载模型。回放使用认可的四句原始 take，组装结果与入库成品可逐字节核对。

## 安装与原生生成

```bash
python -m pip install --user uv
python recitation/scripts/setup_runtime.py --device cpu
python recitation/scripts/fetch_models.py
python recitation/scripts/check_assets.py --models
python recitation/scripts/synthesize.py --output-dir recitation/work/new-performance
```

文本 Agent 与朗读各用独立环境。朗读入口自动定位 Python 3.10／3.11 的引擎环境；默认 CPU。`--fresh` 重新生成全部句子，默认示例保留已认可的首句。每次使用新的输出目录。

默认后处理只有恒定增益和句间留白；`dongqing` 音色按预设另做 +2 半音重采样与峰值归一化。不再使用旧 CosyVoice 音色、逐字拼接或均匀慢放作为表演生成方式。

## 完整教学音频

以下两份完整原文件使用 Git LFS，短参考和成品则直接随普通 Git 提供：

- [夏木完整原音频](teaching/xiamu-original-full.m4a)，约 52 分半。
- [《锦瑟》完整朗诵参考](teaching/jinse-original-full.m4a)，约 68 秒。
- [来源、截取位置与文件校验](teaching/provenance.json)。

```bash
git lfs install
git lfs pull --include="recitation/teaching/*.m4a"
python recitation/scripts/check_assets.py --teaching
```

模型权重约 6.60 GiB，按内容锁下载，不提交 Git。`vendor/`、`models/`、`work/`、依赖环境和新试音均被忽略。旧音频从当前版本清理；历史提交未重写。

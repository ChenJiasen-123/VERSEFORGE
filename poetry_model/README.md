# Qwen3.5-9B 诗歌模型部署

这是独立于 recitation 的原始 Qwen3.5-9B 推理环境，尚未做诗歌微调。不自动启动 Pi，不替换 DeepSeek，不修改语音环境或 e1。

## 运行

在 /home/cwadmin/verseforge-gpu 下执行：

```bash
./poetry_model/run.sh --prompt '写一首八行以内的现代诗，主题是离开故乡，只输出作品。' --output poetry_model/work/latest.json
```

默认 NF4 4bit、BF16 计算、关闭思考模式、最多512个新token。支持 --prompt-file、--max-new-tokens、--seed、--thinking。空闲显存充足时可用 --precision bf16 加载原始精度，作为微调前基准。

结果 JSON 记录生成文本、版本、种子、耗时、速度和显存峰值。每次命令结束释放模型；不常驻占卡，不开公网端口。显存不足会报错，不终止其他进程。

## 权重与依赖

- 原始仓库：Qwen/Qwen3.5-9B，来源为 Qwen 官方 ModelScope 仓库，许可证随权重保留。
- models/Qwen3.5-9B：原始 safetensors；只在加载时做4bit量化，不覆盖原文件。
- configs/model.lock.json：逐文件修订号、大小和 SHA256；下载器核验后才允许生成。
- .venv：独立 Python3.12 环境；requirements.txt 为直接依赖，requirements.lock.txt 为实际版本快照。
- work/deployment.json、smoke.json、poem-smoke.json：实际部署验证记录。存在记录前不能宣称推理验证成功。

重新下载/校验：使用 Python3.12 运行 scripts/download_model.py。它依据锁文件固定各文件修订号。若重新建环境，在项目内使用 uv venv，再 uv pip install -r poetry_model/requirements.lock.txt，不修改 conda base。

语音和文本训练必须协调 GPU 占用；本次没有启动 SFT/QLoRA 训练，也没有为其他 agent 下达任务。未来训练使用独立数据、适配器和日志目录，保留原始权重和独立测试题。

## 已验证结果（2026-12-02）

官方16个文件 SHA256 全通过。GPU NF4 推理：中文回答与现代诗均生成到 EOS。现代诗132 token，9.30秒，约14.19 token/秒，峰值已分配显存7.43GiB；模型热缓存加载约6.09秒。结果仅证明部署可运行，不代表诗歌质量或约束通过验收。

Transformers 的在线 Hub kernels 已显式关闭（use_kernels=False）；当前使用 PyTorch 标准后备实现。没有安装 causal-conv1d/flash-linear-attention 加速，后续可单独评估。

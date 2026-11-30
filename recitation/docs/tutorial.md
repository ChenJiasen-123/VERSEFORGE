# 固定夏木音色的诗歌表演生成教程

这套入口把诗稿和表演方案交给本地 IndexTTS-2.5，生成带句内音调变化的原生语音。默认音色固定为当前认可的夏木声线，低、高两组参考来自同一说话者。最终基准是《江干送人之东瀛》的完整原生版，约 31 秒。

日常使用先复制示例方案，逐句决定表达方向、音区和表达参考，再生成并听评。默认流水线只整理音量和句间留白，不用后期变调、逐字拼接或整句慢放修饰表演。

## 目录与默认基线

| 路径 | 用途 |
|---|---|
| `configs/voice.json` | 唯一默认音色、固定高低音区参考、四种表达参考 |
| `configs/jianggan.json` | 认可版的诗稿、读音、分句表演参数 |
| `configs/pitch-baseline.json` | 认可版有声基频统计和音频指纹 |
| `configs/assets.lock.json` | 短参考、成品、教学音频的文件校验值 |
| `references/` | 六个运行必需短片段，两段声线参考加四段表达参考 |
| `audio/jianggan-approved.wav` | 用户认可的完整成品，22.05 kHz 单声道 PCM16 |
| `audio/approved/line01.wav` 至 `line04.wav` | 四句原始生成结果，便于准确回放与检查 |
| `teaching/xiamu-original-full.m4a` | 完整夏木原音频，约 52 分半，Git LFS |
| `teaching/jinse-original-full.m4a` | 完整《锦瑟》朗诵教学音频，约 68 秒，Git LFS |
| `teaching/provenance.json` | 来源链接、截取位置、时长与校验值 |
| `runtime/model.lock.json` | 引擎提交和 17 个模型文件的大小与 SHA-256 |
| `runtime/cpu.uv.lock` | 实际 CPU 环境的依赖锁 |
| `scripts/` | 安装、下载、合成、音高核查及可选 HTTP 服务 |
| `work/`、`models/`、`vendor/` | 本机产物、权重和上游代码，不提交 Git |

仓库中不再保留旧 CosyVoice 音色、候选声线和失败试音作为使用入口。根目录文本 Agent 与朗读环境分开管理：诗稿创作继续调用 DeepSeek，声学生成在本地运行，不使用 DeepSeek 密钥。

## 先听认可版

直接打开 `audio/jianggan-approved.wav`。它保留了已经通过听评的语音，不需要安装模型。

也可以从四句原始结果重组，验证组装程序：

```bash
python recitation/scripts/synthesize.py --replay --output-dir recitation/work/replay
```

结果在 `recitation/work/replay/performance.wav`，同目录保存时长和增益记录。这个路径不调用模型；当前认可方案的回放可与入库成品逐字节核对。重新生成则受模型随机性、硬件和运算实现影响，固定参数不等于跨设备 WAV 字节一致。

## 下载仓库与完整教学音频

完整夏木原文件超过普通 GitHub 单文件限制，使用 Git LFS 保存。运行必需的短参考和认可成品使用普通 Git，小规模调用无需下载整段教学音频。

```bash
git lfs install
git clone https://github.com/ChenJiasen-123/VERSEFORGE.git
cd VERSEFORGE
git lfs pull --include="recitation/teaching/*.m4a"
python recitation/scripts/check_assets.py --teaching
```

如先运行程序、以后再学习完整录音，可以跳过首次 LFS 下载：

```bash
# Linux / macOS
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/ChenJiasen-123/VERSEFORGE.git
```

```powershell
# Windows PowerShell
$env:GIT_LFS_SKIP_SMUDGE = '1'
git clone https://github.com/ChenJiasen-123/VERSEFORGE.git
Remove-Item Env:GIT_LFS_SKIP_SMUDGE
```

以后在仓库里执行前面的 `git lfs pull` 即可。若 `.m4a` 只有几行、以 `version https://git-lfs.github.com/spec/v1` 开头，它还是指针，不是播放器故障。

## 安装本地环境

### Windows CPU

已验证的原生生成环境是 Windows、Python 3.10、CPU、Torch 2.8 CPU 和八个计算线程。本机有约 32 GiB 内存；模型较大，首次加载和每句生成都需要等待，不适合作为实时对话语音估计。

先安装 Git、Git LFS 和 uv。已有 Python 时可安装 uv：

```powershell
python -m pip install --user uv
python recitation/scripts/setup_runtime.py --device cpu
python recitation/scripts/fetch_models.py
python recitation/scripts/check_assets.py --models
```

安装脚本获取固定的 IndexTTS 源码提交，使用 CPU 版 PyTorch 索引和入库依赖锁，在 `recitation/vendor/IndexTTS/.venv` 中建立独立环境。它不会替换文本 Agent 的 Python 环境。

入口启动时会找到这个环境的基解释器，再加入对应依赖路径。这样既能从仓库的 Python 3.12 外层启动，也兼容本机曾出现的“直接运行虚拟环境解释器无法写临时文件”的问题。不要手动把 Python 3.12 和 3.10 的 site-packages 混在一起。

权重合计约 6.60 GiB，另需安装依赖、缓存和生成文件空间。下载器支持 `.part` 续传，并逐文件验证大小和 SHA-256。已有且校验正确的文件不会重复下载；下载结果与锁不一致会停止。

安装与权重均已就绪后，可离线运行。`setup_runtime.py --offline` 仍需要构建依赖已进入 uv 缓存；不能把首次安装当作离线安装。

### Linux 服务器

下面是相同入口的 Linux 部署方法，Linux 与 GPU 环境尚未在本次会话实机验证。应先用示例单句确认系统依赖和模型能正常加载，再用于整首任务。

```bash
sudo apt update
sudo apt install git git-lfs ffmpeg pipx libsndfile1 libgl1 libglib2.0-0 libgomp1
pipx install uv
pipx ensurepath
# 重新登录使 uv 进入 PATH
cd /opt/VERSEFORGE
python3 recitation/scripts/setup_runtime.py --device cpu
python3 recitation/scripts/fetch_models.py
python3 recitation/scripts/check_assets.py --models
```

用运行服务的同一系统用户安装环境、下载权重和生成音频，避免缓存权限不一致。先保持 CPU 作为核对基线。

若机器已具备兼容的 NVIDIA 驱动，可选择上游 CUDA 依赖锁：

```bash
python3 recitation/scripts/setup_runtime.py --device cuda
python3 recitation/scripts/synthesize.py --device cuda:0 --output-dir recitation/work/gpu-trial
```

切换 CPU/CUDA 会调整同一独立环境的 PyTorch 依赖，应在没有生成任务时进行。GPU 加速和硬件改变可能影响随机采样及声音细节，先与认可版对照。当前默认关闭 bf16、DeepSpeed、编译与额外情绪语言模型，优先沿用实际验证过的推理路径。

## 如何生成认可方案

先检查输入，不加载模型：

```bash
python recitation/scripts/synthesize.py --dry-run
```

按示例生成：

```bash
python recitation/scripts/synthesize.py --output-dir recitation/work/jianggan-new
```

默认保留已认可的第一句，后三句重新生成，和认可完整版本的实际工作方式一致。每句原始 WAV、实际时长、输入参数和完整结果均写进输出目录。已有 `performance.wav` 的目录不会被覆盖，应换一个目录。

需要四句全部重新生成时：

```bash
python recitation/scripts/synthesize.py --fresh --output-dir recitation/work/jianggan-fresh
```

首次模型加载是额外开销。此前 CPU 单句生成约数十秒到两分多钟，负载和参考长度会影响耗时。CLI 一次加载模型处理整首；HTTP 模式则常驻一份模型。

## 模型调用中每个参数负责什么

核心调用来自已固定的上游 `indextts.infer_v2_5.IndexTTS2`：

```python
tts.infer(
    spk_audio_prompt="固定的本音色低音区或高音区参考.wav",
    emo_audio_prompt="本句选定的表达参考.wav",
    emo_alpha=0.8,
    text="榕阴<系|JI4>缆，送行舟。",
    lang="ZH",
    output_path="line.wav",
    text_normalization=False,
    duration_factor=1.65,
    max_mel_tokens=450,
)
```

| 参数 | 作用与使用方式 |
|---|---|
| `spk_audio_prompt` | 决定声线参考；固定使用自身 `speaker-low.wav` 或 `speaker-high.wav`，二者是同一音色 |
| `emo_audio_prompt` | 引导演达状态，间接影响语气和韵律；可以与说话者参考不同 |
| `emo_alpha` | 表达参考的混合强度；当前各句约 0.55–0.8，不能理解成精确的情绪百分比 |
| `duration_factor` | 模型原生声学时长控制；增大一般更舒展，不是“该句精确读多少秒” |
| `text` | 真正要朗读的输入；标点与发音标注会影响分句和吐字 |
| `max_mel_tokens` | 限制生成规模，不是节拍设置 |
| 随机种子 | 影响采样；同一方案可通过新种子重新生成不同读法 |

当前代码没有逐字指定音高曲线、逐字拍数或把“温暖劝慰”这样的中文说明直接送进模型执行的接口。`role` 是给人或上游规划 Agent 理解的设计说明；真正生效的是参考片段、声线音区、混合强度、种子、文本标点和原生时长参数。

这些条件不能保证完全解耦。例如表达参考也可能带动生成的音高和声音质感。先固定自己的说话者参考，再听评与核查音高范围，不能承诺只迁移参考者节奏而绝对不影响其他特征。

## 为什么字内变化要原生生成

“把一个字拉到一秒”只改变时值，不会自动产生自然的起音、字腹展开、音高转折和归音。先前逐字拉伸、后期变调的方案出现了均匀拖慢和杂音，已从默认入口移除。

认可的首句由模型重新生成：自己的低音区声线参考，加《锦瑟》首句表达参考，`emo_alpha=0.8`、`duration_factor=1.65`。模型直接输出约 6.1 秒的整句。内部变化保留原生结果，组装只使用恒定增益和句间留白。

若某个字读得不自然，应重新生成该句，而不是截出一个字、粘接另一个字或用移调把它“修到位”。认可版的关键不是一个固定的五拍模板，而是自然连续的字内变化与整句表达。

## 用起承转合设计不同读法

先读懂每句在整首中的作用，再选择参考。当前方案是：

| 句 | 表达任务 | 自身音区 | 表达参考 | 原生时长系数 |
|---|---|---|---|---|
| 榕阴系缆送行舟 | 起，眼前送舟，低稳含情 | low | opening | 1.65 |
| 此去扶桑万里秋 | 承，展开远景，视线向远处推进 | high | development | 1.65 |
| 莫向江天嗟远别 | 转，扬起劝慰，形成向前的力量 | high | turn | 1.60 |
| 他年归棹及春流 | 合，回到来春相会的约定，舒缓收束 | low | closing | 1.80 |

这些参考选自不同片段，避免四句套一个腔调。`high` 不保证每句平均基频都高于 `low`；字调、文本和表达混合都会影响结果，最终以整首听感和实际基频统计为准。

停连也不是每个标点都插入同样的静音。原生句中停连由模型生成；`gap_seconds` 只在整句之后生效。`level_db` 调整一句的整体响度，不能代替句内重音。更响不等于更高，拖长也不等于更有情感。

教学上，诗歌朗诵需要综合运用高低、快慢、停连和重音，并依据内容突出字词。参考[教育局普通话朗诵训练分享](https://www.edb.gov.hk/attachment/tc/curriculum-development/kla/chi-edu/resources/primary/pth/jisi4_07.pdf)。韵脚延展可作为表现手段，但本项目不把统一拖腔当作所有古诗的规则。

## 换一首诗

复制 `configs/jianggan.json` 到工作目录，替换文字并删除每句的 `approved_audio`、`reuse_approved` 字段，避免复用示例诗句。保留固定 `voice`，逐句选择自己的高低音区和已有表达参考。

最小方案：

```json
{
  "title": "新诗试读",
  "voice": "xiamu-poetry",
  "head_seconds": 0.7,
  "peak_db": -2,
  "final_gain_db": 7,
  "lines": [
    {
      "text": "需要朗读的完整诗句",
      "spoken": "需要朗读的完整诗句。",
      "role": "进入情境，舒展而含蓄",
      "register": "low",
      "expression": "opening",
      "seed": 2024,
      "emo_alpha": 0.8,
      "duration_factor": 1.65,
      "level_db": -22,
      "gap_seconds": 1.6
    }
  ]
}
```

```bash
python recitation/scripts/synthesize.py --plan recitation/work/new-poem.json --dry-run
python recitation/scripts/synthesize.py --plan recitation/work/new-poem.json --output-dir recitation/work/new-reading
```

`spoken` 可处理读音，`text` 保留展示原文，例如 `<系|JI4>`、`<棹|ZHAO4>`、`<及|JI2>`。这是当前引擎的读音标注，不是 SSML。不要把“上扬”“一拍”“重读”等说明写进 `spoken`，否则可能被读出来。

每次只改变一项关键条件，便于判断效果。先保证字不漏、音色稳定、语气连贯，再比较候选。特别是生僻字，自动转写出现同音字不能直接证明漏读；反过来，输入写了七个字也不证明音频实际读全了。

## 固定音高范围

`configs/pitch-baseline.json` 来自认可成品本身，记录算法参数、逐句指纹及有声基频分位数。当前整首的中间 80% 可靠有声帧约在 186–251 Hz，5%–95% 约在 177–266 Hz；个别音节可以超出这个范围。

这是声学统计参考，不是音乐调号，也不是每句话必须覆盖的频带。字调、诗句内容、气声和检测误差都会改变统计。保持音色最重要的措施是固定参考素材、模型文件与生成路径，而不是把新音频硬移到某个频率。

```bash
python recitation/scripts/audit_pitch.py --audio recitation/work/new-reading/performance.wav
python recitation/scripts/audit_pitch.py --audio recitation/work/new-reading/line03.wav --reference line03
```

工具只输出软提示，绝不修改音频。偏离时先听：是合理的表达变化，还是声线或音区漂移？需要修正则调整表达混合、原生时长、标点或种子，重新生成。不能把后期变调当作默认补救。

## 在自己的程序中调用

`scripts/native_engine.py` 的 `NativeReciter` 可以常驻复用。应在安装好的引擎环境中运行；命令行入口已经包含环境定位。如果自建程序，先加入项目脚本目录并调用 `activate_runtime`，再创建模型：

```python
import sys
from pathlib import Path
scripts = Path("recitation/scripts").resolve()
sys.path.insert(0, str(scripts))
from common import activate_runtime, read_json
activate_runtime(__file__, sys.argv[1:])
from native_engine import NativeReciter
reciter = NativeReciter(device="cpu", threads=8)
plan = read_json("recitation/work/new-poem.json")
result = reciter.render(plan, "recitation/work/api-reading", fresh=True)
print(result["output"])
```

模型实例复用可减少重复加载。一次只执行一个生成任务，避免共享随机状态和缓存被并发请求影响。

## 部署为 HTTP 服务

本机启动：

```bash
python recitation/scripts/serve.py --host 127.0.0.1 --port 8768
```

模型加载完成后才开始监听。`GET /health` 返回固定音色、模型和忙碌状态。服务只加载一个模型；正在生成时，新的生成请求返回 HTTP 429。

```bash
curl http://127.0.0.1:8768/health
curl --max-time 1200 -H "Content-Type: application/json" \
  -d '{"text":"榕阴系缆送行舟。\n此去扶桑万里秋。\n莫向江天嗟远别。\n他年归棹及春流。"}' \
  http://127.0.0.1:8768/synthesize
```

四行纯文本默认依次选择起、承、转、合的音区和表达参考。需要保留发音标注和逐句参数时，发送 `lines` 数组，字段与方案中的生成字段一致；不接受外部说话者路径或 `approved_audio` 覆盖。接口最多 12 行，单行生成输入最多 240 字符，请求体最多 16 KiB。

成功响应包含 `audio_url`。从同一服务地址下载这个 WAV，即可交给网页音频控件或后续播放程序。

需要局域网访问时，先在服务环境设置 `VERSE_TTS_TOKEN`，再绑定 `0.0.0.0`。生成和下载请求增加 `Authorization: Bearer <token>`；不要把 token 写入仓库或 URL。无 token 的外部绑定会被启动参数检查拒绝。

常驻 Linux 服务可参考 `deployment/verseforge-recitation.service`。将目录改为实际路径，使用有权读取模型、写入 `recitation/work` 的专用用户；如需 token，放入 `/etc/verseforge/recitation.env`。这一份 unit 仅绑定本机地址，远程访问可使用 SSH 转发或自行配置反向代理。

```bash
sudo cp recitation/deployment/verseforge-recitation.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now verseforge-recitation
journalctl -u verseforge-recitation -f
```

部署脚本不会自动连接机器人，也不会驱动表情或舵机。可选旧播放辅助程序仍保留，使用时需要为新音频另行提供相匹配的面部时间轴。

## 教学音频与短参考

完整夏木音频是用户指定的 [BV12r4y1i7yF](https://www.bilibili.com/video/BV12r4y1i7yF/)，完整诗歌朗诵参考为 [BV1P24y1y7eX](https://www.bilibili.com/video/BV1P24y1y7eX/)。它们通过 Git LFS 保存，短参考则直接入普通 Git。

自身低音区使用约 01:03–01:15，高音区使用 46:40–46:47。《锦瑟》四段表达参考的精确截取位置记录在 `voice.json`。教学时可以对照原录音研究一个字怎样起音、展开、变化和收音，但不把教学者的绝对音高替换成本音色的目标。

音色名称只是本项目的固定标识，不表示获得原录音者授权。模型、代码和来源录音各自的许可与权利分别适用；仓库保留来源信息和上游模型许可。

如需重新截取作教学对照，先写入 `work/`，不要覆盖锁定参考。例如：

```bash
ffmpeg -ss 2800 -t 7 -i recitation/teaching/xiamu-original-full.m4a \
  -ac 1 -ar 16000 -c:a pcm_s16le recitation/work/high-reference-recut.wav
```

历史参考经过的截取、转码链路与重新截取可能不同，不能保证 WAV 字节一致。复现应直接使用已入库并通过哈希校验的短参考。

## 常见问题

| 现象 | 处理 |
|---|---|
| 报找不到 `indextts` 或 Python 版本不兼容 | 先运行 `setup_runtime.py`，再用正式 CLI 自动定位独立环境 |
| 安装时下载了 CUDA 大包 | 明确使用 `--device cpu`，避免直接安装上游默认 CUDA 配置 |
| 发现 `.m4a` 不能播放 | 检查是否仍是 LFS 指针；执行 `git lfs pull` 和教学文件校验 |
| 第一次运行很久没有声音 | 等待模型加载与推理日志；CPU 不是实时合成，不要重复启动多个模型进程 |
| 字漏了、错了或黏连 | 重生成该句，必要时加读音标注；复核原始逐句 WAV，不能只看输入文本 |
| 每句都一个腔调 | 调整各句的表达参考、音区、种子与原生时长，重新按整首关系听评 |
| 慢得均匀、拖得机械 | 不用后期整句慢放修表演；回到原生条件生成，参考完整的表达片段 |
| 高低变化有金属感或杂音 | 检查是否混入了旧变调产物；当前入口只生成原生语音并处理恒定增益 |
| 基频核查给出范围提示 | 先听评并比较相同方法测得的分位数，不直接对音频移调 |
| 固定种子仍与成品不同 | 硬件、初始化和数值实现会影响采样；需要认可原版就直接回放入库 takes |

## 版本与仓库减负

引擎固定提交为 `d9e41aac89fd00b3d71497fddb287b7f24613712`，使用 `infer_v2_5` 和 IndexTTS-2.5 权重。上游 Python 包的版本字符串可能仍显示 `indextts 2.0.0`，不应只靠这个字符串判断实际模型版本。[上游代码](https://github.com/index-tts/index-tts/tree/d9e41aac89fd00b3d71497fddb287b7f24613712)

目前只保留必要短参考、认可逐句 take、一份完整成品和两份完整教学音频。新试音只写 `work/`；权重不提交，完整教学文件走 LFS。删除旧文件减少当前工作树与新版本携带的普通音频；Git 历史仍保留旧提交中的二进制，本次没有重写历史或强制推送。

# 上肢编排策略：按节目展开动作短语

旧规划同时在提示词和校验器中要求“整首只安排 1 至 3 个手势”。约一分钟的节目因此容易只动两三次，且提示没有要求动作形态和篇章关系。`body-choreography-v2` 去掉这一固定上限，保留已有音频、表情导演、SDK 原生 10 通道及物理限制。

## 项目配置与默认预算

项目 JSON 可设置 `body_choreography`。它是输入规划器的策略，不是模型可以修改的硬件配置：

```json
{
  "body_choreography": {
    "min_phrases": 6,
    "max_phrases": 10,
    "min_phase_s": 0.5,
    "max_amplitude": 0.05,
    "min_effective_delta": 0.01,
    "min_distinct_gestures": 3
  }
}
```

省略配置时，预算随时长变化：约 60 至 62 秒推荐并校验 6 至 10 个动作短语，12 秒为 1 至 2 个。最少短语数约为 `round(duration / 10)`，最多约为 `round(duration / 6)`；取值不会低于 1，也不会超过按四相最小时长计算的可容纳数量。显式 `min/max` 必须为合法整数，`max` 不能大于可容纳的四相短语数。策略不合法时在请求 API **之前**拒绝，避免花费一次调用后才发现预算不可能成立。

诗句锚点与句数同时传给模型，供其区分开场、展开、转折和收束。预算是整首范围，不要求每句机械匹配一个动作：短句可以合并，较长的诗意变化可以包含主次重音与前后两个短语。

## 提示词如何改变

- 先建立整首动作关系，再安排时间轴事件，避免逐字比划和同一抬手动作循环。
- 使用左右交替发话、双臂非镜像配合，以及抬放、旋转、屈肘、手腕的层次组合。
- 主重音由 `stroke` 落点体现；次重音使用相对较小幅度、较短保持或局部关节变化。
- `prepare` 蓄势、`stroke` 落点、`hold` 留白、`retract` 余韵具有不同作用。收势可停在下一次动作的准备姿态，不强制每次回中性。
- 保留静止段与自然衔接。增加动作词汇和时机变化，不把动作铺满所有时间。

这些是生成策略与确定性检查，不是“文学理解正确”或“舞台效果优良”的认证。API 仍只调用一次，失败不自动付费重试。

## 校验与边界

每个必需动作短语必须产生有效的手臂变化。四相全静止、仅腰部变化或中性姿态不能凑数；多个完全相同的手势形态也不能满足默认的形态差异要求。形态检查比较起势、落点和收势的原生通道值，不能替代人的舞台观感判断。

`max_amplitude` 默认仍为相对中性的逐通道 `0.05`。未标定硬件不能配置得更大；即使配置标记已审核，也只有显式设置更大幅度时才会改变这一默认值。逐通道范围、速度、事件不重叠、节目边界、颈部中性和动作来源白名单始终继续检查。更丰富的编排不等于允许更大或更快的真实运动。

## 不覆盖已有节目

新提示词只影响之后的规划请求，旧 `qiuye-api-v2` 等已封存节目不会自动变化。已有三个手势仍是旧策略下的真实 API 结果，不能改名声称由新策略生成。

仓库新增 `examples/body-program-qiuye-expressive.json` 与 `examples/program-qiuye-expressive.json`，包含 8 个动作短语、32 个四相身体事件，使用原音频和表情。这个例子是**人工编排预演，不是新的 API 结果**；仍使用未审核硬件配置，不声称真实机器人已验证。它用于检查策略与展示层能否表达更丰富的左右、双臂、肘腕变化。

可另建版本编译，避免覆盖旧包：

```powershell
python run_program.py build --project examples/program-qiuye-expressive.json --out var/programs/qiuye-manual-expressive-v1
```

规划器的无付费测试：

```powershell
python -m unittest discover -s tests -p test_program_planner.py -v
python -m unittest discover -s tests -p test_program_plan_project.py -v
```

## 22 式诗朗诵动作包（body/head，不含口型）

外部 `poem_action_package` 提供 22 式身体与头部动作。VERSEFORGE 只读取它的
`manifest/actions.json`，把每一式展开成本地时间轴：

- 身体关键帧 → 原生 10 通道 `pose` 事件，继续走现有 HAL 编译与速度/限位校验；
- 头部关键帧 `[yaw, pitch, tilt]` → 独立的 `tracks/head.json`。构建时默认只把
  `pitch/tilt` 叠加到 32 通道表情帧的 26/27（云台）；28（neck_yaw）与身体第 4
  通道是同一根颈部电机，当前冻结在中性值，避免双写抢控；本版只驱动云台
  pitch/tilt，不驱动偏航。不新增机器人端 ROS 话题；
- 口型/嘴部通道 12–25 完全由 `performance/mouth_program.py` 独立生成。动作包
  清单里若混有 `lip` / `mouth` / `jaw` / `viseme` 字段，加载器会剥离并记录到
  `dropped_lip_fields`，绝不导入时间轴；构建时还会断言 0–25 通道逐位不变，
  因此朗诵时口型仍按音频与文本对齐。
- 口型单元先按韵母选形状（37 个韵母的 `final` 轨迹），再看声母：`b` / `p` /
  `m` 会在该字片段开头先闭唇 60 ms（m 为 80 ms，保留鼻音阻塞感），随后才
  张开到韵母。闭唇时长按片段长度钳制在 40% 以内，短字仍以韵母为主。
  这解决了此前“只用韵母、b p m 不闭嘴”的问题；`initial` 与 `closure_s`
  会写进 `tracks/mouth.json` 的每个事件，可逐字审计。

启用方式（包目录或 `manifest/actions.json` 均可）：

```powershell
# 单次
python run_live_pipeline.py --work-dir var/robot-live-20261205 --form-catalog third_party/poem_action_package --mode simulate --fast

# 写入 CLI 配置，后续 verseforge 启动自动使用
verseforge config --set form_catalog=third_party/poem_action_package
```

也可以用环境变量 `VF_POEM_ACTION_PACKAGE` 指向包目录。未配置时现有 LLM 上肢
编排保持不变；配置后 `run_live_pipeline` 使用确定性的 22 式选式（按诗句起点
分配，避免额外 API 花费），表情与口型仍复用已有时间轴。

先检查包结构，不会连接机器人：

```powershell
python -m performance.form_catalog third_party/poem_action_package
```

构建产物除原有 face/body/mouth 轨道外，多一个 `tracks/head.json`，并在
`timeline.json` 的 `head`、`body.head_offsets` 中留下可审计记录。头部偏移
默认增益 `head_offset_gain=0.20`；身体幅度 `form_gain=1.0`，但未审核硬件
（`reviewed_for_hardware=false`）会逐通道自动钳制到相对中性 ±0.05，不会用
`gain=1.0` 硬闯限位。审核通过后才按 profile 的 limits 使用原始幅度。
当前只驱动云台 pitch/tilt，28（neck_yaw）保持冻结。

注意：仓库不内置 22 式参数，也不把测试夹具当作真实动作包。真实包缺失时命令
会明确报错，不会用假动作冒充。

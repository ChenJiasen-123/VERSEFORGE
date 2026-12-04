# VERSEFORGE 三轨时间轴模拟器使用与维护教程 (`simulatorTutorial`)

本模拟器位于 [`performance/preview_web/`](./)，由 [`performance/preview_server.py`](../preview_server.py) 与根目录入口 [`run_preview.py`](../../run_preview.py) / [`start-preview.ps1`](../../start-preview.ps1) 提供只读本地 Web 服务，用于在**不连接真实机器人、不调用付费大模型**的前提下，对已校验的**声音、面部表情（32 通道）、上肢与体态（10 通道）**三轨节目进行单屏排演、骨骼透视检查与遥测只读跟随。

> **安全边界声明**：本页面为只读目标排演与遥测预览工具，绝不向机器人发送控制指令；`本地预览` 显示的是节目目标采样，而非实体机器人的传感器实测位置。

---

## 1. 目录与文件组织

所有前端静态资源与 3D 资产均集中归档在 `performance/preview_web/` 下，并通过 `preview_server.py` 的白名单静态路由对外提供服务：

| 文件 / 目录 | 作用 |
|---|---|
| `index.html` | 深色单屏工作台页面结构（顶部节目栏、3D 主舞台、诗稿 + 面部检视栏、底部三轨时间轴、按需侧滑数据抽屉） |
| `style.css` | 统一深色工作室主题、`100dvh` 桌面单屏布局、响应式适配与 `专注展示` 样式 |
| `app.js` | 节目目录轮询、音频时钟驱动、时间轴拖拽、诗句联动、只读遥测跟随与抽屉状态管理 |
| `timeline-core.js` | 确定性三轨采样核心（`sampleFace`、`sampleBody`、`lineAt`、`formatTime`），与上游 HAL 插值及测试共用 |
| `body-model-3d.js` | Three.js 3D 机器人舞台（加载 `robot-native10.glb`、闭合后颅壳构建、`骨骼透视` 全息骨架与实时 10 通道角、`动作演示` 编舞、关键帧与 GLB/JSON 导出） |
| `body-rig-3d.js` | 原生 10 通道到 3D 骨骼旋转的标定映射 (`VFBodyRig3D.sample`) |
| `robot-body-renderer.js` | `三维外观` / `骨骼透视` 模式切换控制器（WebGL 不可用时自动回退至 2D `body-renderer.js`） |
| `robot-face-renderer.js` & `face-renderer.js` | 右下角面部检视区：`实机外观`（参考图纹理网格形变）与 `通道示意`（32 路 SVG 舵机语义与控制点） |
| `robot-native10.glb` | 烘焙好的 13 关节蒙皮机器人 3D 资产（含嵌入式面部皮肤贴图与闭合后颅壳） |
| `robot-face-geometry.json` / `robot-head-albedo.jpg` / `robot-hand-geometry.json` | `?build-model` 从头重烘焙 3D GLB 时读取的几何与贴图源文件 |
| `vendor/` | 本地离线 Three.js 与插件（`GLTFLoader`、`GLTFExporter`、`OrbitControls`、`RoomEnvironment` 等） |

---

## 2. 快速启动

### 2.1 准备或编译一个已校验节目包

如果本地 `var/programs/` 下尚无节目包，可先用内置示例离线编译（不消耗 API 额度）：

```powershell
python run_program.py build --project examples/program-jianggan-expressive.json --out var/programs/jianggan-native-v1 --overwrite
```

### 2.2 启动本地预览服务

在仓库根目录执行一键启动脚本（默认监听 `127.0.0.1:8766` 并自动打开浏览器）：

```powershell
.\start-preview.ps1
```

常用参数与手动启动方式：

```powershell
# 指定其他端口（例如原有 8766 已被占用时）
.\start-preview.ps1 -Port 8767

# 仅启动服务不自动拉起浏览器
.\start-preview.ps1 -NoBrowser

# 直接通过 Python CLI 启动并指定默认节目目录
python run_preview.py --program var/programs/jianggan-native-v1 --port 8766 --open
```

> 提示：`preview_server.py` 每次请求静态前端文件时会直接读取磁盘，因此更新前端资源后在浏览器直接刷新页面即可生效；每 10 秒还会自动扫描 `var/programs/` 下的新校验节目包，也可点击顶部刷新按钮立即更新下拉列表。

---

## 3. 界面分区与快捷键

桌面端（宽 `≥ 1024px`、高 `≥ 680px`）默认以单屏工作台呈现，无需上下滚屏即可同时观察 3D 体态、诗稿、面部表情与三轨时间轴：

1. **顶部栏（Topbar）**
   - **节目选择与刷新**：按节目清单 SHA-256 区分同名不同版本；切换节目会自动重载体态、音频、面部与时间轴。
   - **展示模式**：可在 `本地预览` 与 `机器人跟随 · 只读` 之间切换。
   - **数据**：一键展开/收起右侧滑出抽屉，实时查看 **面部 32 通道**、**身体 10 通道** 精确数值条以及当前节目校验/标定说明。
   - **专注展示**：隐藏右侧诗稿与面部检视栏，让 3D 舞台与时间轴全宽展开。
2. **主舞台（3D 机器人）**：支持鼠标左键拖拽旋转视角、滚轮缩放、右键平移。
3. **右侧检视栏**：上方为 **诗稿列表**（高亮当前朗诵句，点击任意诗句可精准跳转时间轴）；下方为 **面部表情预览**（可切换 `实机外观` 与 `通道示意`，`通道示意` 下可勾选左下/右下角 `控制点` 查看舵机编号与数值）。
4. **底部控制台与三轨时间轴**
   - 集成播放控制：上一句、播放/暂停、下一句、时间码、当前片段提示、循环当前句（`循环句`）、倍速（`0.5×`–`1.5×`）、静音、诗句自动滚动开关（`跟随`）。
   - 三条时间轨：`声音`（真实音频波形）、`表情`（面部预设与关键帧片段）、`上肢`（`起势`/`落点`/`保持`/`收势` 阶段片段）。支持在任意轨道或标尺上点击与拖拽定位。
5. **快捷键**
   - `Space`：播放 / 暂停（本地预览模式）
   - `←` / `→`：后退 / 前进 `1` 秒
   - `Esc`：依次关闭悬浮菜单（`更多工具 ▾`）、全屏 3D 舞台或右侧 `数据` 抽屉

---

## 4. 3D 舞台核心功能说明

### 4.1 视角与舞台工具栏
- 底部居中控制栏提供高频视角与演示入口：`正面`、`3/4`、`侧面`、`背面`、`面部`、`动作演示`、`全屏`（可放大占满视口）。
- 点击 `更多工具 ▾` 展开分组次级工具：
  - **视角特写**：`左手`、`右手`、`掌面`（自动对焦腕部与手掌裁剪盒）
  - **表情交互**：`眼球扫视`（双目独立水平/俯仰联动扫视）
  - **模型调试**：`线框`（切换网格线框）、`导出 GLB`（导出包含当前关键帧动画的 `.glb`）

### 4.2 `三维外观` 与 `骨骼透视` 切换
位于 3D 舞台左上角：
- **`三维外观`**：完整渲染珍珠白机身外壳、解剖手部、面部硅胶纹理、闭合后颅壳及工作室地面阴影。
- **`骨骼透视`**：将机器人外壳转为半透明全息轮廓，高亮内部 13 根骨骼连杆、旋转电机节点与双眼视线射线，并在舞台左侧显示 **10 通道实时关节角度（°）** 面板，便于排查关节限位、轴向旋转与左右臂协同关系。

### 4.3 `动作演示` 与 `组合调姿`
- **`动作演示`**：播放一段约 10.2 秒、六拍节奏的舞台朗诵编舞示范，融合大跨度肩臂外展/前举、肘腕屈伸、腰部转体与头部/视线引导，直观检验关节连贯性；一旦切换回节目时间轴播放或调整手动滑块，叠加编舞偏置会自动清零恢复标定轨迹。
- **`组合调姿`**（右上角折叠面板）：勾选 `手动调姿` 后可分别拖动 10 个身体通道和 2 个眼球通道滑块，支持 `记录关键帧`、`预演动作`、`导出动作JSON`（`vf-body-authoring-1` 格式）或通过底部 `更多工具 ▾ -> 导出 GLB` 导出含动画的 GLB。

---

## 5. 两种运行模式

| 模式 | 驱动时钟 | 本机音频 | 适用场景 |
|---|---|---|---|
| **本地预览** | 本机 `<audio>` 播放进度 | 正常播放 | 节目编排审看、逐句循环打磨、手势/口型对齐检查 |
| **机器人跟随 · 只读** | 轮询 `/api/runtime` 读取 `var/runtime/telemetry.jsonl` 软件进度（最多平滑外推 1 秒，超时 5 秒或会话结束自动停驻） | 保持静音暂停 | 配合 `python run_robot.py simulate ...` 或真机下发时同步观察软件调度进度、三轨下发计数与 SDK 回执 |

---

## 6. 3D 资产重烘焙与回归测试

当修改了 [`experiments/simulator_comparison/build_fitted_face.py`](../../experiments/simulator_comparison/build_fitted_face.py)、`robot-face-geometry.json`、`robot-head-albedo.jpg` 或 `body-model-3d.js` 中的几何构建逻辑时，可在浏览器访问带 `?build-model` 查询参数的地址：

```text
http://127.0.0.1:8766/?build-model
```

页面会从 JSON 与 JPG 源文件实时装配骨骼与网格，此时点击 `更多工具 ▾ -> 导出 GLB`（或调用 `await window.VFRobot3D.exportGLB()`）即可重新生成并替换 `performance/preview_web/robot-native10.glb`。

完成修改后，请运行以下全部模拟器与资产回归测试：

```powershell
# 1. 预览服务端安全、音轨 Range 分片、目录刷新与遥测游标测试（Python）
python -m unittest tests/test_preview_server.py

# 2. 时间轴采样、2D/3D 投影、面部/手部/后颅壳/GLB 资产几何校验（Node.js）
node --test tests/test_preview_timeline.cjs tests/test_robot_body_renderer.cjs tests/test_robot_face_renderer.cjs tests/test_body_projection.cjs tests/test_body_rig_3d.cjs tests/test_sculpted_robot_asset.cjs
```

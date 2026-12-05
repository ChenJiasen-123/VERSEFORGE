# 默认头部，仅叠加嘴型

控制台新节目使用 `head_control_mode=autonomous_mouth_v1`。实机播放器对旧节目也强制采用这个模式。

- 不暂停、复位或替换 head_node。眼神追踪、眨眼、眉部、笑肌、头部与颈部继续使用机器人当前默认控制器。
- 仅接管头部 12 个嘴部通道：12–19、21、23–25。不下发眼部、眉部、笑肌或头颈目标。
- 身体保留22式轨迹与幅度，只发送手臂、腰部9个通道。身体通道4（neck_yaw）从实际电机下发列表中跳过，不能用中性值代替跳过。
- 嘴型继续使用现有 CTC 字轴、韵母曲线和 b/p/m 短暂闭合；不改音频或字轴。
- 正常结束/停止时发送空数组释放叠加。断连超过0.5秒也自动释放，恢复默认控制值。

实机接收器位于 em_head 电机节点最终合成处；`head_node` 无须修改。默认头部数组每一帧仍持续更新，只在下发前覆盖嘴部白名单。身体驱动新增可选 `skip_indices`，其余调用保持原逻辑。

版本化话题：

|话题|类型|负载|
|---|---|---|
|`/verseforge/mouth_only_v1`|`std_msgs/Float64MultiArray`|按白名单顺序排列的12个0–1值；空数组释放|
|`/verseforge/body_without_neck_v1`|同上|身体索引0、1、2、3、5、6、7、8、9；空数组释放|

接收端仅接受有限、范围合法且长度正确的值。没有接收器时预检失败，不回退到全脸或全身体通道。

机器人端安装（先确认播放结束）：

```bash
python3 install_mouth_only_overlay.py --helper robot_mouth_overlay.py --check
python3 install_mouth_only_overlay.py --helper robot_mouth_overlay.py
sudo systemctl restart em-head.service
```

安装前自动备份原文件、记录前后 SHA256，路径见安装回执。默认头部的具体行为仍由机器人现有配置与视觉服务决定；此补丁只保证不覆盖这些通道，不承诺视觉追踪本身一定正常。

控制台预览把非嘴部头通道保持中性并标明“机器人默认”，不把编排微动冒充现场跟随。身体预览不展示编排颈部动作。硬件实际效果需观察确认。

## 主循环 33Hz

import time
import threading
import os
import sys
import json
import numpy as np
# export DEBUG_DGHEAD=1
# DEBUG = os.getenv('DEBUG_DGHEAD', 'False').lower() in ('true', '1', 't')
DEBUG = 1
if not DEBUG:
    from ..utils.peekablequeue import PeekableQueue
    from ..utils.config_loader import ConfigLoader
    from ..utils.logger import get_logger
    from ..utils.performance_monitor import get_performance_monitor
    from ..utils.servo_space_mapper import ServoSpaceMapper
    from .state_machine import StateMachine
    from ..adaptors.base_adaptor import BaseAdaptor
    from ..heads.base_head import BaseHead
    # 调用init动态导入adaptor
    import adaptors
    import heads
    import strategies
    from .registry import HeadRegistry, StrategyRegistry
    from action_packet import ActionPacket
    from .global_context import GlobalContext
    from ..utils.interpolate import Interpolator
else:
    # 1. 获取当前脚本的绝对路径
    current_dir = os.path.dirname(os.path.abspath(__file__))
    # 2. 找到项目的真正根目录（即外层的 head_node_py/）
    # 因为 manager.py 在 core/ 下，core/ 在 head_node_py/ 下，所以要向上跳两级
    project_root = os.path.dirname(os.path.dirname(current_dir))
    # 3. 将根目录添加到 Python 的搜索路径中
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

    from head_node_py.utils.peekablequeue import PeekableQueue
    from head_node_py.utils.config_loader import ConfigLoader
    from head_node_py.utils.logger import get_logger
    from head_node_py.utils.performance_monitor import get_performance_monitor
    from head_node_py.utils.servo_space_mapper import ServoSpaceMapper
    from head_node_py.core.state_machine import StateMachine
    from head_node_py.adaptors.base_adaptor import BaseAdaptor
    from head_node_py.heads.base_head import BaseHead
    # 调用init动态导入adaptor
    from head_node_py import adaptors
    from head_node_py import heads
    from head_node_py import strategies
    from head_node_py.core.registry import HeadRegistry, StrategyRegistry 
    from head_node_py.core.action_packet import ActionPacket
    from head_node_py.core.global_context import GlobalContext
    from head_node_py.utils.interpolate import Interpolator

class HeadManager:
    def __init__(self, sys_cfg_path:str):
        # 初始化日志记录器
        self.logger = get_logger()
        
        # 1. 加载配置文件
        config_loader = ConfigLoader(sys_cfg_path)
        self.cfg = config_loader.load_all()
        # print(f">>> {self.cfg.keys()}")

        self.sys_cfg: dict = self.cfg["system"]
        self.head_cfg: dict = self.cfg["head"]
        self.resources: dict = self.cfg["resources"]
        self.blender_cfg: dict = self.cfg["blender_cfg"]
        self.motor_limits: dict = self.cfg["motor"]
        # 表情预处理，表情/口型向量全部转换为np.array
        self.resources = self._pre_process_resources()


        # 2. 变量初始化
        self.flash_time_s = self.sys_cfg["global_settings"]["frame_duration_ms"] / 1000 # 30ms -> 0.03s
        self.pause_time = self.sys_cfg["global_settings"]["pause_time_ms"] / 1000 # 500ms -> 0.5s
        # 暂停截至的时间戳
        self.pause_until = 0.0
        # 存储上一帧，暂停时维持原样
        self.last_final_frame:np.ndarray = None
        # 串行保护控制权判断、硬件下发和上一帧同步；外部回调不进入主循环队列。
        self._control_lock = threading.Lock()
        self.activate_control = True
        # 编排偏移 [yaw, pitch, tilt]：叠加在自主融合帧上，保留自主眨眼/眼球微动
        self.choreo_offset = np.zeros(3, dtype=np.float32)
        # 默认表情
        self.default_exp_vec:np.ndarray = self.resources["expressions"].get("空表情")[0]
        self.close_eye_exp_vec:np.ndarray = self.resources["expressions"].get("闭眼")[0]
        # Audio2Face/FACAP空间 -> 当前机器人电机空间
        self.servo_space_mapper = ServoSpaceMapper(
            self.blender_cfg, self.motor_limits
        )
        # 用于辅助后续adaptor计算
        self.context = GlobalContext(self.flash_time_s)
        # 初始化性能监控器
        self.perf_monitor = get_performance_monitor()
        # 设置性能监控器引用到全局上下文
        self.context.set_performance_monitor(self.perf_monitor)
        # CSV转储(调试): origin=接收到的原始帧, apply=实际下发的融合值 (验证后可删)
        self._csv_dir = "/data/program/head_ws/src/logs"
        self._origin_written = 0   # 当前语句已写入 origin.csv 的帧数(增量写入)
        self._apply_file = None
        self._apply_names = None


        # 3. 实例化的head.   BaseHead 的子类, @HeadRegistry.register("BionicHead") 动态注册
        head_cls = HeadRegistry.get_class(self.head_cfg["head_id"])
        self.head:BaseHead = head_cls(self.sys_cfg, self.head_cfg, self.motor_limits, self.resources, self.blender_cfg)

        # 4. 初始化状态机
        self.state_machine = StateMachine(self, self.head_cfg)

        # 5. 根据adaptor 构建动作序列
        self.adaptor_names = list(self.head.adaptors.keys())
        self.action_queues = { name: PeekableQueue() for name in self.adaptor_names }
        self.queue_locks = { name: threading.Lock() for name in self.adaptor_names }
        self.queue_ids = { name: 0 for name in self.adaptor_names }
        self.id_lock = threading.Lock() # 保证自增id的原子性
        self.logger.debug(f"动作队列初始化完成: {list(self.action_queues.keys())}")

        # 6. 回调函数 
        # 表情完成回调
        self.expression_completion_callback = None  # 回调函数: (task_name, expression) -> None
        # Final frame 发布回调
        self.final_frame_callback = None  # 回调函数: (final_frame: np.ndarray) -> None
        # 融合前 adaptor 结果发布回调，参数按 adaptor 名称索引。
        self.adapter_frame_callback = None

        # 7. 启动主循环
        self._return_to_default_trajectory = None
        self._return_to_default_done = threading.Event()
        self._stop_event = threading.Event()
        self.thread = threading.Thread(target=self._main_loop, daemon=True)
        self.thread.start()
        self.logger.info("[流程控制]: HeadManager初始化完成，主循环已启动，等待任务...")

    def task(self, task_name, expression, tts_meta, tts_status, state_switch, interrupt_level=None, activate_control: bool | None = None):
        """
        回调调用，指令分发， 将动作放入动作队列
        Params:
            expression: 想要执行的表情，默认时发送空表情
            tts_status: S, P, E 标记句子的状态
            state_switch: 要切换的目标状态机状态
            interrupt_level: 打断等级："GLOBAL", "LOCAL", None/''
            activate_control: 切换持续控制状态；False 关闭头节点下发，True 恢复。
                None 保持当前状态，内部调用省略参数时同样不切换。
        """
        # 控制权独立于动作队列；空命令也可切换，且与两条下发路径使用同一把锁。
        if activate_control is not None:
            if not isinstance(activate_control, bool):
                raise TypeError("activate_control 必须为 bool 或 None")
            with self._control_lock:
                self.activate_control = activate_control
        # expression = "空表情"
        # 1. 全局打断
        if interrupt_level == "GLOBAL":
            self._global_interrupt()
        
        # 2. 状态切换请求（状态机审核）
        if state_switch:
            if self.state_machine.filter_incoming_action(ActionPacket(task_name, "STATE_SWITCH", state_switch, 0)):
                self.state_machine.switch_to(state_switch)

        # 3. 局部打断 和 指令分发
        local_interrupt = (interrupt_level=="LOCAL")
        for adaptor_name in self.adaptor_names:
            if adaptor_name == "face_adaptor":
                if expression and not self._is_default_expression(expression):
                    if expression in self.resources["expressions"].keys():
                        self._dispatch_to_queue(adaptor_name, task_name, "EXPRESSION", expression, local_interrupt)
            elif adaptor_name == "mouth_adaptor":
                if tts_meta and tts_status and tts_meta["phonemes"]:
                    self._dispatch_to_queue(adaptor_name, task_name, "TTS", {"tts_meta": tts_meta, "tts_status": tts_status}, local_interrupt)
            
            # 扩展其他 Adaptor

        return True

    def _sync_final_frame(self, final_frame):
        """在持有 _control_lock 时同步最近下发帧，隔离调用方对输入数组的修改。"""
        final_frame = final_frame.copy()
        self.head.pre_frame = final_frame
        self.last_final_frame = final_frame
        self.context.last_final_frame = final_frame
        return final_frame

    def set_choreo_offset(self, offset):
        """设置叠加在自主头部帧上的编排偏移 [yaw, pitch, tilt]。"""
        arr = np.asarray(offset, dtype=np.float32)
        if arr.shape != (3,) or not np.all(np.isfinite(arr)):
            return
        self.choreo_offset = np.clip(arr, -0.45, 0.45)

    def set_servo_command(self, positions):
        """校验并立即下发外部帧；返回最近下发帧，不经过融合或 apply 平滑。"""
        positions = np.array(positions, dtype=np.float64, copy=True)
        if positions.shape != (32,):
            raise ValueError("ServoControl.positions 必须为 32 维向量")
        if not np.all(np.isfinite(positions)):
            raise ValueError("ServoControl.positions 不允许包含 NaN 或 Inf")
        if np.any((positions < 0.0) | (positions > 1.0)):
            raise ValueError("ServoControl.positions 必须位于 [0, 1]")

        # 检查与下发必须原子执行，防止检查后主循环恢复控制。
        with self._control_lock:
            if self.activate_control:
                raise PermissionError("当前 activate_control=True，拒绝外部舵机指令")
            final_frame = self.head.set_head_action_by_normal(positions)
            final_frame = self._sync_final_frame(final_frame)
        return final_frame

    def _apply_frame(self, target_frame, frame_metadata=None, publish=True):
        """计算最终帧；只有实际允许下发时才推进上一帧状态。"""
        with self._control_lock:
            # 编排偏移叠加在自主融合帧上；不接管 eye/eyelid 等自主微动
            if np.any(np.abs(self.choreo_offset) > 1e-6):
                target_frame = np.array(target_frame, dtype=np.float32, copy=True)
                yaw_off, pitch_off, tilt_off = self.choreo_offset
                target_frame[28] = np.clip(target_frame[28] + yaw_off, 0.0, 1.0)
                target_frame[26] = np.clip(target_frame[26] + pitch_off + tilt_off, 0.0, 1.0)
                target_frame[27] = np.clip(target_frame[27] + pitch_off - tilt_off, 0.0, 1.0)
            # 正常帧、暂停及回中都读取持续状态，不因动作结束或队列为空而恢复控制。
            final_frame = self.head.apply(target_frame, frame_metadata, activate_control=self.activate_control)
            if self.activate_control:
                final_frame = self._sync_final_frame(final_frame)

        if publish and self.final_frame_callback and final_frame is not None:
            try:
                self.final_frame_callback(final_frame)
            except Exception as e:
                self.logger.error(f"Final frame 回调异常: {e}")

        return final_frame

    def audio_face_task(
        self,
        task_name,
        frames,
        fps,
        neutral=None,
        source_space="facap",
        interrupt_level=None,
        start_delay_sec=0.0,
        start_at_monotonic=None,
        is_final=True,
    ):
        """Validate, calibrate and enqueue an Audio2Face servo clip."""
        if "audio_face_adaptor" not in self.action_queues:
            raise RuntimeError("当前头部配置未启用 audio_face_adaptor")

        frame_array = np.asarray(frames, dtype=np.float32)
        frame_dim = len(self.default_exp_vec)
        if frame_array.ndim != 2 or frame_array.shape[1] != frame_dim:
            raise ValueError(
                f"AudioFace frames must have shape (N, {frame_dim}), "
                f"got {frame_array.shape}"
            )
        if len(frame_array) == 0:
            raise ValueError("AudioFace frames cannot be empty")
        if not np.all(np.isfinite(frame_array)):
            raise ValueError("AudioFace frames contain NaN or infinity")

        # 转储接收到的原始帧 (growing clip 增量写入, 新语句自动重建文件)
        self._dump_origin_frames(frame_array)

        fps = float(fps)
        if fps <= 0.0:
            raise ValueError(f"AudioFace FPS must be positive, got {fps}")

        source_space = (source_space or "facap").strip().lower()
        if neutral is None:
            neutral_array = frame_array[0]
            self.logger.warning(
                "[AudioFace] 未提供源中性帧，使用首帧作为中性基线"
            )
        else:
            neutral_array = np.asarray(neutral, dtype=np.float32)
            if neutral_array.shape != (frame_dim,):
                raise ValueError(
                    f"AudioFace neutral must have shape ({frame_dim},), "
                    f"got {neutral_array.shape}"
                )

        if source_space == "facap":
            calibrated_frames = self.servo_space_mapper.align_clip_to_neutral(
                frame_array,
                neutral_array,
                self.default_exp_vec,
            )
        elif source_space == "motor":
            calibrated_frames = (
                self.default_exp_vec
                + (frame_array - neutral_array)
            )
            calibrated_frames = np.clip(
                calibrated_frames, 0.0, 1.0
            ).astype(np.float32)
        else:
            raise ValueError(
                f"Unsupported AudioFace source_space: {source_space!r}"
            )

        if interrupt_level == "GLOBAL":
            self._global_interrupt()
        local_interrupt = interrupt_level == "LOCAL"
        payload = {
            "frames": calibrated_frames,
            "fps": fps,
            "start_delay_sec": max(0.0, float(start_delay_sec)),
            "start_at_monotonic": start_at_monotonic,
            "is_final": is_final,
        }

        queue_name = "audio_face_adaptor"
        queue = self.action_queues[queue_name]
        lock = self.queue_locks[queue_name]

        # 默认: 本次是一个新任务; 命中同 task_name 的排队包时只更新数据并返回。
        new_task = True
        if not local_interrupt:
            with lock:
                for queued_pkt in list(queue.queue):
                    if (
                        queued_pkt.task_name == task_name
                        and queued_pkt.action_type == "AUDIO_FACE"
                    ):
                        queued_pkt.data = payload
                        self.logger.info(
                            f"[AudioFace] 任务更新: task={task_name}, "
                            f"frames={len(calibrated_frames)}, final={is_final}"
                        )
                        return True

        accepted = self._dispatch_to_queue(
            queue_name,
            task_name,
            "AUDIO_FACE",
            payload,
            local_interrupt,
        )
        if accepted:
            if new_task:
                # 打断 pause 是为了让上一句动作停下; 新句 clip 已到达时
                # 继续等 pause 只会让口型晚于音频起播。
                self.cancel_pause(f"new audio_face task={task_name}")
            self.logger.info(
                f"[AudioFace] 任务入队: task={task_name}, "
                f"frames={len(calibrated_frames)}, fps={fps:.3f}, "
                f"source={source_space}, final={is_final}"
            )
        return accepted

    # ------------------------------------------------------------------
    # CSV 转储 (调试用: 对比接收帧与下发值, 验证后可删)
    # ------------------------------------------------------------------

    def _dump_origin_frames(self, frame_array: np.ndarray) -> None:
        """增量写入接收到的原始帧到 origin.csv (新语句时重建文件)."""
        try:
            n = len(frame_array)
            if n < self._origin_written:  # 帧数变小 -> 新语句, 重建文件
                self._origin_written = 0
            new_frames = frame_array[self._origin_written:]
            if len(new_frames) == 0:
                return
            path = os.path.join(self._csv_dir, "origin.csv")
            write_header = self._origin_written == 0 or not os.path.exists(path)
            dim = frame_array.shape[1]
            with open(path, "a") as f:
                if write_header:
                    cols = ",".join(f"servo_{i:02d}" for i in range(dim))
                    f.write(f"frame_idx,{cols}\n")
                for row in new_frames:
                    vals = ",".join(f"{v:.6f}" for v in row)
                    f.write(f"{self._origin_written},{vals}\n")
                    self._origin_written += 1
        except Exception as e:  # 调试转储不影响主流程
            # self.logger.warning(f"[CSV] origin 写入失败: {e}")
            pass

    def _dump_apply_row(self, t: float, final_frame: np.ndarray) -> None:
        """每次下发循环写入一行实际下发到舵机的融合值到 apply.csv."""
        try:
            if self._apply_file is None:
                path = os.path.join(self._csv_dir, "apply.csv")
                self._apply_names = {
                    idx: name for name, idx in self.head.motor_idx_dict.items()
                }
                cols = ",".join(
                    self._apply_names.get(i, f"motor_{i}")
                    for i in range(len(final_frame))
                )
                self._apply_file = open(path, "w")
                self._apply_file.write(f"t_sec,{cols}\n")
            vals = ",".join(f"{v:.6f}" for v in final_frame)
            self._apply_file.write(f"{t:.3f},{vals}\n")
            self._apply_file.flush()
        except Exception:
            pass

    def _close_apply_file(self) -> None:
        if self._apply_file is not None:
            try:
                self._apply_file.close()
            except Exception:
                pass
            self._apply_file = None

    def _main_loop(self):
        """ 严格33Hz循环 - 带性能监控 """

        target_time = time.perf_counter() # 秒
        loop_count = 0
        last_loop_time = target_time
        
        self.logger.info(f"🚀 主循环启动 - 目标帧率: {1.0/self.flash_time_s:.1f} FPS ({self.flash_time_s*1000:.1f}ms/帧)")
        
        while not self._stop_event.is_set():
            loop_start = time.perf_counter()
            normal_frame = False
            
            # 检测循环间隔异常
            loop_gap = loop_start - last_loop_time
            if self.perf_monitor.is_loop_gap_abnormal(loop_gap):
                self.logger.warning(f"⚠️  主循环间隔异常: {loop_gap*1000:.1f}ms")
            last_loop_time = loop_start
            
            now = loop_start
            self.context.now = now

            # =========== 回默认表情 =========== #
            if self._return_to_default_trajectory is not None:
                try:
                    target_frame, frame_metadata = next(self._return_to_default_trajectory)
                except StopIteration:
                    self._return_to_default_trajectory = None
                    self._return_to_default_done.set()
                else:
                    self._apply_frame(target_frame, frame_metadata, publish=False)

            # =========== 暂停逻辑 =========== #
            elif now < self.pause_until:
                target_frame = self.last_final_frame if self.last_final_frame is not None else self.default_exp_vec
                
                self._apply_frame(target_frame, publish=False)
            else:
                # =========== 正常驱动逻辑 =========== #
                normal_frame = True
                
                # 记录一帧
                self.perf_monitor.record_frame()

                # 1. 更新状态
                state_start = time.perf_counter()
                new_state = self.state_machine.update()
                if new_state:
                    self.state_machine.switch_to(new_state)
                current_state = self.state_machine.get_current_state()
                self.context.current_state = current_state
                state_duration = time.perf_counter() - state_start
                
                # 记录状态更新性能
                self.perf_monitor.record_performance('state_update', state_duration)

                # 2. Adaptor计算
                adaptor_outputs = []
                adaptor_start = time.perf_counter()
                
                # adaptor_key为json中的adaptors的name: 'face_adaptor', 'mouth_adaptor' ...
                # todo 换成多线程/矩阵 并行执行计算？避免现在顺序执行浪费时间 -- 输出现在顺序执行总时间，再改为并行执行输出总时间
                for adaptor_key, adaptor_obj in self.head.adaptors.items():
                    single_adaptor_start = time.perf_counter()
                    
                    queue = self.action_queues[adaptor_key]
                    lock = self.queue_locks[adaptor_key]

                    cur_pkt:ActionPacket = None
                    with lock:
                        if not queue.is_empty():
                            cur_pkt = queue.peek()
                            # self.logger.debug(f"[任务]: 队列 {adaptor_key} 执行任务:{cur_pkt.action_type}")
                            # 如果当前队列有任务，则记录任务的packet id
                            self.context.active_task_ids[adaptor_key] = cur_pkt.packet_id
                            if adaptor_key == "face_adaptor":
                                self.context.current_expression_name = cur_pkt.data
                        else:
                            self.context.active_task_ids[adaptor_key] = None
                            if adaptor_key == "face_adaptor":
                                self.context.current_expression_name = None

                    self.context.action_now = time.perf_counter()
                    # 调用 Adaptor 的统一接口 update，如果cur_pkt为None，返回默认帧
                    frame_output, is_done = adaptor_obj.update(cur_pkt, self.context)
                    adaptor_outputs.append(frame_output) # 每个adaptor处理后结果 {"values": , "mask": }

                    # 如果已经执行完动作了，队列出队
                    if is_done and cur_pkt:
                        with lock:
                            if not queue.is_empty():
                                head_pkt:ActionPacket = queue.peek()
                                if head_pkt.packet_id == cur_pkt.packet_id:
                                    task_summary = head_pkt.data
                                    if head_pkt.action_type == "AUDIO_FACE":
                                        task_summary = (
                                            f"AudioFaceClip("
                                            f"{len(head_pkt.data['frames'])} frames)"
                                        )
                                    self.logger.info(
                                        f"[任务]: {task_summary} 任务完成，"
                                        f"{adaptor_key} 出队"
                                    )
                                    completed_pkt = queue.get()
                                    
                                    # 触发表情完成回调（仅针对表情任务）
                                    if (adaptor_key == "face_adaptor" and 
                                        completed_pkt.action_type == "EXPRESSION" and
                                        self.expression_completion_callback):
                                        try:
                                            self.expression_completion_callback(
                                                completed_pkt.task_name, 
                                                completed_pkt.data
                                            )
                                        except Exception as e:
                                            self.logger.error(f"表情完成回调异常: {e}")
                    
                    single_adaptor_duration = time.perf_counter() - single_adaptor_start
                    # 检查单个adaptor耗时
                    if self.perf_monitor.is_adaptor_timeout(single_adaptor_duration):
                        self.logger.warning(f"⚠️  {adaptor_key} 耗时: {single_adaptor_duration*1000:.1f}ms")

                adaptor_total_duration = time.perf_counter() - adaptor_start
                
                # 记录Adaptor计算性能
                self.perf_monitor.record_performance('adaptor_compute', adaptor_total_duration)

                # 只发布实际计算的独立输出；融合仍使用原来的 adaptor_outputs 顺序。
                if self.adapter_frame_callback:
                    try:
                        outputs_by_name = dict(zip(self.adaptor_names, adaptor_outputs, strict=True))
                        self.adapter_frame_callback(outputs_by_name)
                    except Exception as e:
                        self.logger.error(f"Adapter frame 回调异常: {e}")

                # 3. 融合
                merge_start = time.perf_counter()
                target_frame, frame_metadata = self.head.action_merge_with_metadata(adaptor_outputs)
                merge_duration = time.perf_counter() - merge_start
                
                # 记录融合性能
                self.perf_monitor.record_performance('frame_fusion', merge_duration)
                
                # 4. 下发
                apply_start = time.perf_counter()
                final_frame = self._apply_frame(target_frame, frame_metadata)
                apply_duration = time.perf_counter() - apply_start

                # 记录硬件下发性能
                self.perf_monitor.record_performance('hardware_apply', apply_duration)
                
                # 上一帧状态和发布回调已由 _apply_frame 统一处理。

                # 转储实际下发的融合值 (仅 audio_face 任务活跃时, 验证后可删)
                af_active = False
                for key, out in zip(self.head.adaptors.keys(), adaptor_outputs):
                    m = out.get("mask") if isinstance(out, dict) else None
                    if key == "audio_face_adaptor" and m is not None \
                            and np.any(np.asarray(m, dtype=np.float32) > 0.5):
                        af_active = True
                        break
                if af_active:
                    self._dump_apply_row(loop_start, final_frame)
                else:
                    self._close_apply_file()

            # 计算本次循环总耗时
            loop_duration = time.perf_counter() - loop_start
            loop_count += 1
            
            # 记录总帧时间（用于超时检测）
            if normal_frame:  # 只记录正常业务帧
                self.perf_monitor.record_performance('total_frame', loop_duration)
                
                # 检查帧超时并输出详细警告
                if self.perf_monitor.is_frame_timeout(loop_duration):
                    # 收集当前帧的各阶段耗时，用于详细警告
                    current_stage_durations = {
                        'total': loop_duration,
                        '状态更新': state_duration,
                        '所有adaptor': adaptor_total_duration,
                        '动作融合': merge_duration,
                        '硬件下发': apply_duration
                    }
                    
                    # 输出详细警告
                    warning_messages = self.perf_monitor.generate_stage_warning_message(current_stage_durations)
                    for msg in warning_messages:
                        self.logger.warning(msg)
            
            # 定期输出帧率信息
            if self.perf_monitor.should_report_fps():
                fps_message = self.perf_monitor.generate_fps_status_message()
                self.logger.info(fps_message)
            
            # 定期输出详细性能报告
            if self.perf_monitor.should_log_performance_report():
                report = self.perf_monitor.generate_performance_report()
                self.logger.info(f"\n{report}")

            ## 睡眠到下一tick
            target_time += self.flash_time_s # 应该睡到的时间
            sleep_time = target_time - time.perf_counter()
            if sleep_time > 0:
                # 使用 Event 等待，使 stop() 不必等到下一帧才能唤醒主循环。
                if self._stop_event.wait(sleep_time):
                    break
            else:
                # 记录超时情况
                overtime = -sleep_time
                if self.perf_monitor.is_loop_overtime(overtime):
                    self.logger.warning(f"⚠️  主循环超时: {overtime*1000:.1f}ms")
                # 修复：使用平滑过渡而非硬重置，避免时间轴断裂
                # 允许小幅度的时间漂移，但限制最大漂移量
                max_drift = 0.1  # 最大允许100ms漂移
                if overtime > max_drift:
                    self.logger.warning(f"时间漂移过大，重置时间基准")
                    target_time = time.perf_counter()
                else:
                    # 平滑调整，逐步追赶时间
                    target_time = time.perf_counter() - overtime * 0.5

    def return_to_default(self, duration_s=1.0, *, expression=None):
        """由主循环执行结束动作，并阻塞等待完成。

        未指定 expression 时，按 duration_s 平滑回到闭眼姿态。
        指定表情名时，按资源加载后的帧率完整播放全部帧，不压缩播放时长。
        """
        if expression is None and duration_s <= 0:
            raise ValueError("duration_s 必须大于 0")
        if not self.thread.is_alive() or self._return_to_default_trajectory is not None:
            self.logger.warning("[流程控制]: 主循环不可用或已在执行回中")
            return False

        if expression is None:
            start_frame = self.last_final_frame if self.last_final_frame is not None else self.close_eye_exp_vec
            frame_count = max(1, int(round(duration_s / self.flash_time_s)))
            progress = np.linspace(0.0, 1.0, frame_count + 1, dtype=np.float32)[1:]
            alpha = Interpolator.calculate(progress, "ease_in_out")[:, None]
            frames = start_frame + (self.close_eye_exp_vec - start_frame) * alpha
        else:
            # 资源已按主循环帧率展开和映射，直接逐帧播放，不能只取首帧。
            frames = self.resources["expressions"][expression]
            # 播完后保持最后一帧，直到 main 调用 stop()，避免恢复自主动作。
            self.pause_until = float("inf")
        
        # 每个插值点要求在一帧内到达，避免 Head.apply() 再次平滑轨迹。
        frame_metadata = {
            "time_constraints": dict.fromkeys(range(frames.shape[1]), self.flash_time_s)
        }
        
        self._clear_action_queues()
        self._return_to_default_done.clear()
        # 轨迹在主循环自动执行
        self._return_to_default_trajectory = ((frame, frame_metadata) for frame in frames)
        
        self.logger.info(f"[流程控制]: 开始播放结束动作，共 {len(frames)} 帧")
        # 多帧关机必须等全部执行完，不能沿用单帧归位的固定等待上限。
        timeout_s = duration_s + 1.0 if expression is None else None
        completed = self._return_to_default_done.wait(timeout=timeout_s)
        if completed:
            self.logger.info("[流程控制]: 结束动作播放完成")
        else:
            self.logger.warning("[流程控制]: 结束动作播放超时")
        return completed

    def stop(self):
        """停止并等待主循环线程退出。"""
        self._stop_event.set()

        thread = getattr(self, "thread", None)
        if (thread is not None and thread.is_alive() and
                thread is not threading.current_thread()):
            thread.join()

    def shutdown(self, timeout=2.0):
        """Stop the manager loop and close its output transport."""
        if not hasattr(self, "_stop_event"):
            return
        self._stop_event.set()
        if (
            hasattr(self, "thread")
            and self.thread.is_alive()
            and threading.current_thread() is not self.thread
        ):
            self.thread.join(timeout=timeout)
        udp_sender = getattr(self.head, "udp_sender", None)
        if udp_sender is not None:
            udp_sender.close()

    def set_expression_completion_callback(self, callback):
        """
        设置表情完成回调函数
        
        Args:
            callback: 回调函数，签名为 callback(task_name: str, expression: str)
        """
        self.expression_completion_callback = callback
        self.logger.debug("表情完成回调已设置")
    
    def set_head_action_callback(self, callback):
        """
        设置实际舵机指令发布回调函数

        Args:
            callback: 回调函数，签名为 callback(positions: np.ndarray) -> None
        """
        self.head.head_action_callback = callback
        self.logger.debug("舵机指令发布回调已设置")

    def set_final_frame_callback(self, callback):
        """
        设置 final_frame 发布回调函数
        
        Args:
            callback: 回调函数，签名为 callback(final_frame: np.ndarray)
        """
        self.final_frame_callback = callback
        self.logger.debug("Final frame 发布回调已设置")

    def set_adapter_frame_callback(self, callback):
        """注册融合前帧回调，输入为 {adaptor_name: {"values": ..., "mask": ...}}。"""
        self.adapter_frame_callback = callback

    def set_neck_callback(self, callback):
        """
        设置脖子控制回调函数
        
        Args:
            callback: 回调函数，签名为 callback(position: list[float, float])
        """
        if self.head:
            if hasattr(self.head, "set_neck_callback"):
                self.head.set_neck_callback(callback)
                self.logger.debug(f"[透传] manager -> head")
            else:
                self.logger.warning(f"当前 Head 类型不支持脖子接口")

    def _get_next_id(self, queue_name):
        """获取指定队列的下一个自增 ID (线程安全)"""
        with self.id_lock:
            self.queue_ids[queue_name] += 1
            return self.queue_ids[queue_name]

    def _is_default_expression(self, expression:str) -> bool:
        return expression == "空表情"

    def cancel_pause(self, reason: str = "") -> None:
        """取消打断后的 pause。

        `_global_interrupt()` 的 pause 是为了让上一句动作停下; 新句 AudioFace
        clip 已到达时, 继续等 pause 只会让口型晚于音频起播。仅由新任务入队时调用。
        """
        now = time.perf_counter()
        if self.pause_until <= now:
            return
        remaining_ms = (self.pause_until - now) * 1000.0
        self.pause_until = 0.0
        self.logger.info(
            f"[流程控制]: 新任务取消打断 pause (剩余 {remaining_ms:.0f}ms"
            f"{', ' + reason if reason else ''})"
        )

    def _global_interrupt(self):
        """全局打断"""
        self.logger.debug(f"[任务]: 全局打断")
        self._clear_action_queues()
        # 设置暂停
        self.pause_until = time.perf_counter() + self.pause_time

    def _clear_action_queues(self):
        """清空所有 Adaptor 的待执行动作。"""
        for name in self.adaptor_names:
            with self.queue_locks[name]:
                self.action_queues[name].clear()

    def _dispatch_to_queue(self, queue_name, task_name, action_type, data, local_interrupt):
        """
        根据queue_name，将任务放到队列。
        """
        if queue_name not in self.queue_locks:
            return False
        
        action_pkt = ActionPacket(task_name, action_type, data, self._get_next_id(queue_name))
        # 允许入队 才去打断之前的动作
        if self.state_machine.filter_incoming_action(action_pkt):
            with self.queue_locks[queue_name]:
                # 如果 local 打断
                if local_interrupt:
                    self.logger.debug(f"[任务]: 局部打断 {queue_name} 队列")
                    self.action_queues[queue_name].clear()
                self.logger.debug(f"[任务]: 动作{action_type} --入队--> {queue_name}")
                self.action_queues[queue_name].put(action_pkt)
            return True
        return False

    def _pre_process_resources(self):
        """
        对表情预处理
        
        Returns:
            {
                "expressions": {
                    "重置":np.array([xxx]),
                    "空表情":np.array([[xxx], [xxx], ...])
                },
                "visemes":{
                    "viseme_id_0":np.array([xxxx]),
                    "viseme_id_1":np.array([xxxx]),
                    ...
                }
            }
        """
        processed = {
            "expressions": {key: np.array(value) for key, value in self.resources["expressions"].items()},
            "visemes": {key: np.array(value) for key, value in self.resources["visemes"].items()}
        }
        # for exp_name, frames in self.resources["expressions"].items():
        #     processed["expressions"][exp_name] = frames
        return processed




def running_test(manager:HeadManager, mode=0):

    # 纯口型
    if mode == 0:
        path = "test/tts_meta.json"
        with open(path, 'r') as file:
            tts_meta_json = json.load(file)
        while True:
            manager.task("lalal", "空表情", tts_meta_json, "S", '')
            time.sleep(3)
    # 纯表情
    elif mode == 1:
        path = "test/empty_tts.json"
        with open(path, 'r') as file:
            empty_tts = json.load(file)
        while True:
            manager.task("lalal", "微笑", empty_tts, "S", '')
            time.sleep(1)
            manager.task("lalal", "", "", "", "",'GLOBAL')
            time.sleep(13)
    elif mode == 2:
        path = "test/tts_meta.json"
        with open(path, 'r') as file:
            tts_meta_json = json.load(file)
        while True:
            manager.task("lalal", "倾听1", tts_meta_json, "S", '')
            time.sleep(3)

if __name__ == "__main__":
    """
    colcon build
    source install/setup.bash
    ros2 run head_node_py
    """
    system_config_path = "config/system_settings.yaml"
    head_manager = HeadManager(system_config_path)
    running_test(head_manager, mode=0)

    time.sleep(13)

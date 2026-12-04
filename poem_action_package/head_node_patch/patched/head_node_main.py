## head_node_main
## 【通讯包装层】节点入口 分发 ROS2/Unity 指令至 Manager 接口

import rclpy
from rclpy.node import Node
from rclpy.executors import MultiThreadedExecutor
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.qos import QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
import json
import os
import shutil
import sys
import threading
import time
import numpy as np

# 导入ROS2包资源路径工具
try:
    from ament_index_python.packages import get_package_share_directory
    HAS_AMENT_INDEX = True
except ImportError:
    HAS_AMENT_INDEX = False

# 导入管理器
from .core.manager import HeadManager

# 导入自定义日志系统
from .utils.logger import get_logger
from .utils.blessing import DevBlessing

# 导入消息类型
from head_msgs.msg import AdapterFrame, HeadControl, HeadStatus, EyeInfo, AudioFaceClip, ServoControl # , EyeTrackInfo, ExpressionList
from head_msgs.srv import GetExpressionList, DemoControl
from dgrobot_msgs.msg import B1TrackInfo, B1SystemStatus, ExpressionStatus  # 使用 ../algo_lib_ws 下面的dgrobot msg
from em_msgs.msg import MotorAction
from std_msgs.msg import String, Header, Float32MultiArray
from sensor_msgs.msg import JointState # 智元脖子控制
from std_srvs.srv import Trigger

_USER_CONFIG_BASE = '/data/program/b1' # '/agibot/data/home/agi/Desktop/dgrobot/config'
_USER_CONFIG_DIR = os.path.join(_USER_CONFIG_BASE, 'head_node')

class HeadNodeMain(Node):
    def __init__(self):
        super().__init__('head_node')
        
        # 初始化自定义日志系统
        self.logger = get_logger()

        # 获取系统配置路径（通过ROS2参数或使用默认路径）
        self.declare_parameter('system_config_path', '')
        sys_cfg_path = self.get_parameter('system_config_path').value
        
        # 验证用户提供的路径是否存在
        if sys_cfg_path and not os.path.exists(sys_cfg_path):
            self.logger.warning(f'指定的配置文件路径不存在: {sys_cfg_path}，将使用默认路径')
            sys_cfg_path = ''
        
        # 如果未提供参数或路径不存在，使用默认路径
        if not sys_cfg_path:
            # 尝试从环境变量获取
            sys_cfg_path = os.getenv('HEAD_NODE_CONFIG_PATH', '')
            if not sys_cfg_path:
                # ── Step 1: 确定"本地配置根目录"（随包安装的 config/） ──
                local_config_dir = ''
                if HAS_AMENT_INDEX:
                    try:
                        package_share_dir = get_package_share_directory('head_node_py')
                        local_config_dir = os.path.join(package_share_dir, 'config')
                    except Exception as e:
                        self.logger.warning(f'无法获取包资源路径: {e}，使用备用路径')

                if not local_config_dir or not os.path.isdir(local_config_dir):
                    # 备用本地配置目录列表
                    fallback_config_dirs = [
                        '/home/myf/myf/work_space/head_node_py/install/head_node_py/share/head_node_py/config',
                        '/home/myf/myf/work_space/head_node_py/config',
                        '/opt/ros/humble/share/head_node_py/config',
                        '/agibot/data/home/agi/Desktop/head_node_py/config',
                    ]
                    for d in fallback_config_dirs:
                        if os.path.isdir(d):
                            local_config_dir = d
                            break
                    if not local_config_dir:
                        local_config_dir = fallback_config_dirs[0]
                        self.logger.warning(f'所有备用本地配置目录均不存在，使用默认路径: {local_config_dir}')

                # ── Step 2: 判断用户目录是否存在，决定使用哪份配置 ──
                if os.path.isdir(_USER_CONFIG_BASE):
                    self.logger.info(f'[配置路径]: 检测到用户配置根目录: {_USER_CONFIG_BASE}')
                    # ConfigLoader 期望结构: <config_root>/config/system_settings.yaml
                    # 因此将 config/ 整体放在 _USER_CONFIG_DIR/config/ 下
                    user_config_dir = os.path.join(_USER_CONFIG_DIR, 'config')
                    user_config_yaml = os.path.join(user_config_dir, 'system_settings.yaml')

                    if not os.path.exists(user_config_yaml):
                        # 用户目录下无配置，复制本地 config/ 目录到该位置
                        self.logger.info(f'[配置路径]: 用户目录 {user_config_dir} 中无配置文件，正在从本地复制...')
                        try:
                            os.makedirs(_USER_CONFIG_DIR, exist_ok=True)
                            shutil.copytree(local_config_dir, user_config_dir, dirs_exist_ok=True)
                            self.logger.info(f'  已将本地配置 {local_config_dir} 复制到 {user_config_dir}')
                        except Exception as e:
                            self.logger.error(f'  复制本地配置失败: {e}，回退至使用本地配置')
                            sys_cfg_path = os.path.join(local_config_dir, 'system_settings.yaml')
                    else:
                        self.logger.info(f'[配置路径]: 用户目录已有配置文件，直接使用')

                    if not sys_cfg_path:
                        sys_cfg_path = user_config_yaml
                        self.logger.info(f'[配置路径]: 使用用户目录配置: {sys_cfg_path}')
                else:
                    # 用户目录不存在，直接使用本地配置
                    self.logger.info(f'[配置路径]: 用户配置根目录不存在，使用本地配置: {local_config_dir}')
                    sys_cfg_path = os.path.join(local_config_dir, 'system_settings.yaml')

        self.logger.info(f'[流程控制]: 加载系统配置: {sys_cfg_path}')

        # 为了兼容现有 ConfigLoader 中使用的相对路径（如 "config/head_specs.json"），
        # 需要将当前工作目录切换到"配置根目录"（即包含 config/ 目录的路径）。
        # 例如安装后为: .../share/head_node_py/，开发环境为项目根目录，
        # 用户目录场景为: _USER_CONFIG_DIR/（其下含 config/ 子目录）。
        try:
            # sys_cfg_path 形如: <root>/config/system_settings.yaml
            config_dir = os.path.dirname(sys_cfg_path)          # .../config
            project_root = os.path.dirname(config_dir)          # .../share/head_node_py 或 项目根目录
            if os.path.isdir(project_root):
                os.chdir(project_root)
                self.logger.info(f'  已切换工作目录到配置根目录: {project_root}')
            else:
                self.logger.warning(f'  推导的配置根目录不存在: {project_root}，可能导致相对路径资源加载失败')
        except Exception as e:
            self.logger.warning(f'  切换配置根目录时出错: {e}，将继续使用当前工作目录')

        # 初始化HeadManager
        self.logger.info(f'[流程控制]: 初始化核心调度 HeadManager...')

        try:
            self.head_manager = HeadManager(sys_cfg_path)
            # 设置表情完成回调
            self.head_manager.set_expression_completion_callback(self._on_expression_completed)
            # 设置脖子控制回调
            self.head_manager.set_neck_callback(self._on_neck_command)
            # 设置实际舵机指令发布回调
            self.head_manager.set_head_action_callback(self._on_head_action)
            # 设置 final_frame 发布回调
            self.head_manager.set_final_frame_callback(self._on_final_frame_update)
            self.head_manager.set_adapter_frame_callback(self._on_adapter_frame_update)
            # self.logger.info(f'  核心调度 HeadManager 初始化成功')
        except Exception as e:
            self.logger.error(f'  HeadManager初始化失败: {str(e)}')
            import traceback
            self.logger.error(traceback.format_exc())
            raise
        self.logger.info(f"[流程控制]: 订阅消息与发布者初始化中...")
        # 订阅面部控制命令 - 主要控制接口（QoS 与 C++ 发布端一致：depth=5, best_effort）
        # 使用 ReentrantCallbackGroup 使控制回调与定时器并行执行，避免被 publish_head_status/eye_info 等阻塞导致延迟
        head_control_qos = QoSProfile(
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=5,
            reliability=QoSReliabilityPolicy.RELIABLE,
        )
        head_control_cb_group = ReentrantCallbackGroup()
        self.head_control_subscription = self.create_subscription(
            HeadControl,
            '/head_node/head_command',
            self.head_control_callback,
            head_control_qos,
            callback_group=head_control_cb_group
        )
        self.logger.info('已订阅 /head_node/head_command (HeadControl消息)')

        # Audio2Face clips may arrive ahead of playback in rolling chunks.
        # Keep enough reliable history for queued long-form speech.
        self.audio_face_subscription = self.create_subscription(
            AudioFaceClip,
            '/head_node/gateway/audio_face_clip',
            self.audio_face_clip_callback,
            16,
            callback_group=head_control_cb_group,
        )
        self.logger.info(
            '已订阅 /head_node/audio_face_clip (AudioFaceClip消息)'
        )

        # 独立回调组避免舵机下发阻塞其他 ROS 回调；同一组内顺序处理外部指令。
        self.servo_command_cb_group = MutuallyExclusiveCallbackGroup()
        servo_command_qos = QoSProfile(
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=1,
            reliability=QoSReliabilityPolicy.RELIABLE,
        )
        self.servo_command_subscription = self.create_subscription(
            ServoControl,
            '/head_node/servo_command',
            self.servo_command_callback,
            servo_command_qos,
            callback_group=self.servo_command_cb_group,
        )
        self.logger.info('已订阅 /head_node/servo_command (ServoControl消息)')

        # 编排偏移：叠加在自主融合帧上，保留眨眼/眼球微动
        self.choreo_offset_subscription = self.create_subscription(
            Float32MultiArray,
            '/head_node/choreo_offset',
            self.choreo_offset_callback,
            10,
            callback_group=head_control_cb_group,
        )
        self.logger.info('已订阅 /head_node/choreo_offset (Float32MultiArray [yaw,pitch,tilt])')
        
        # 订阅眼球追踪信息
        # self.eye_tracking_subscription = self.create_subscription(
        #     EyeTrackInfo,
        #     '/head_node/eye_tracking',
        #     self.eye_tracking_callback,
        #     10
        # )
        self.eye_tracking_subscription = self.create_subscription(
            B1TrackInfo,
            # EyeTrackInfo,
            # '/head_node/eye_tracking',
            # '/dgrobot/msg/eye_tracking',
            '/vision_algo/face_track',
            self.eye_tracking_callback,
            10
        )
        self.logger.info('已订阅 /dgrobot/face/track (面部追踪)')
        
        # 订阅脖子状态反馈
        self.neck_state_subscription = self.create_subscription(
            JointState,
            '/head_node/neck_state',
            self.neck_state_callback,
            10
        )
        self.logger.info('已订阅 /head_node/neck_state (脖子状态反馈)')
        
        # 订阅外部系统状态（来自 /dg_inter/status）
        self.system_status_subscription = self.create_subscription(
            B1SystemStatus,
            '/dg_inter/status',
            self.system_status_callback,
            10
        )
        self.logger.info('已订阅 /dg_inter/status (外部系统状态)')
        
        # 发布者 - 状态反馈
        self.head_status_publisher = self.create_publisher(
            HeadStatus,
            '/head_node/head_status',
            10
        )
        
        # 发布者 - 表情完成状态
        self.expression_status_publisher = self.create_publisher(
            ExpressionStatus,
            '/dginterclient/expression_status',
            10
        )
        
        # 发布者 - 眼球实时信息
        self.eye_info_publisher = self.create_publisher(
            EyeInfo,
            '/head_node/eye_realtime_info',
            10
        )
        
        # 发布者 - 实际舵机控制命令
        self.head_action_publisher = self.create_publisher(
            MotorAction,
            '/head_action',
            10
        )

        # 发布者 - 脖子控制命令
        qos_profile = QoSProfile(
            history=QoSHistoryPolicy.KEEP_LAST,
            depth=10,
            reliability=QoSReliabilityPolicy.BEST_EFFORT,
        )
        self.neck_command_publisher = self.create_publisher(
            JointState,
            '/motion/control/neck_joint_command',
            qos_profile
        )
        self.heartbeat_publisher = self.create_publisher(
            String,
            '/dgrobot/heartbeat',
            10
        )
        
        # 发布者 - 调试用的 final_frame 数据
        self.debug_final_frame_publisher = self.create_publisher(
            Float32MultiArray,
            '/head_node/debug_final_frame',
            10
        )
        
        # 发布融合前五个 adaptor 的独立位置和 mask。
        self.debug_adapter_frame_publisher = self.create_publisher(
            AdapterFrame,
            '/head_node/debug_adapter_frame',
            10
        )
        
        # 发布者 - 调试用的 eye_track 数据（cx, cy）
        self.debug_eye_track_publisher = self.create_publisher(
            Float32MultiArray,
            '/head_node/debug_eye_track',
            10
        )

        # 发布者 - 表情列表
        # self.expression_list_publisher = self.create_publisher(
        #     ExpressionList,
        #     '/head_node/expression_list',
        #     10
        # )
        
        # 定时器 - 状态发布 (10Hz)
        self.status_timer = self.create_timer(0.1, self.publish_head_status)
        
        # 定时器 - 眼球信息发布 (30Hz)
        self.eye_info_timer = self.create_timer(0.03, self.publish_eye_info)
        
        # 定时器 - 脖子命令发布 (20Hz)
        # self.neck_command_timer = self.create_timer(0.05, self.publish_neck_command)
        
        self.heartbeat_timer = self.create_timer(2.0, self.publish_heartbeat)
        
        # 内部状态跟踪
        self.current_tasks = {}  # 跟踪当前任务，用于表情完成回调
        self.task_lock = threading.Lock()
        
        # self.publish_expression_list() # 发布表情列表（启动时发布一次）
        
        # 创建获取表情列表的服务
        self.expression_list_service = self.create_service(
            GetExpressionList, 
            '/head_node/get_expression_list', 
            self.get_expression_list_callback
        )

        self.out_status = -1 # 1 

        # 创建演示模式控制服务
        self.demo_control_service = self.create_service(
            DemoControl,
            '/head_node/demo_control',
            self.demo_control_callback
        )

        # 关闭逻辑保留在 main；服务请求退出，并等待清理完成后再响应。
        self.shutdown_requested = threading.Event()
        self.shutdown_complete = threading.Event()
        self.shutdown_error = None
        self.shutdown_service = self.create_service(
            Trigger,
            '/head_node/shutdown',
            self.shutdown_callback,
        )
        self.logger.info('[流程控制]: Head Node 节点启动成功.')

    def shutdown_callback(self, request, response):
        """通知 main 正常退出，等待归位和硬件清理后返回响应。"""
        self.shutdown_requested.set()
        self.shutdown_complete.wait()
        response.success = self.shutdown_error is None
        response.message = (
            '头节点已经关机' if response.success
            else f'头节点关机失败: {self.shutdown_error}'
        )
        return response

    def _on_head_action(self, positions: np.ndarray) -> None:
        """发布实际下发的 32 维舵机归一化向量，不再进行坐标转换。"""
        # 与其他发布回调一致：初始化期间发布者尚未创建时跳过。
        if not hasattr(self, 'head_action_publisher'):
            return
        msg = MotorAction()
        msg.convert = False
        msg.data = positions.tolist()
        self.head_action_publisher.publish(msg)

    def _on_expression_completed(self, task_name, expression):
        """
        表情完成回调（由 HeadManager 在表情出队时调用）
        
        Args:
            task_name: 任务名称
            expression: 表情名称
        """
        try:
            # 发布表情完成状态
            self.publish_expression_status(task_name, expression, 4)
            
            # 如果是自检动画任务完成，切换到Sleep状态
            if expression == "自检动画":
                self.logger.info(f'[流程控制]: 自检动画 "{expression}" 完成，切换至Sleep状态')
            
            # 清理任务记录
            with self.task_lock:
                if task_name in self.current_tasks:
                    del self.current_tasks[task_name]
                    
        except Exception as e:
            self.logger.error(f'表情完成回调处理异常: {str(e)}')
    
    def _on_neck_command(self, position):
        """
        脖子控制回调（由 HeadManager 在需要发送脖子命令时调用）
        
        Args:
            position: 目标位置 [x, x]
            velocity: 目标速度（可选）
            effort: 力矩（可选）
        """
        try:
            msg = JointState()
            msg.header.stamp = self.get_clock().now().to_msg()

            def _clip(x, low, high):
                return float(min(max(x, low), high))
            # 仅支持位控
            # 第一个值代表摇头，范围 -0.785(右转) - 0.785(左转)
            # 第二个值代表点头，范围 -0.401 - 0.401
            msg.name = ["idx27_head_joint1", "idx28_head_joint2"]
            bounds = [0.785, 0.401]
            if isinstance(position, list):
                msg.position = [_clip(x, -bounds[i], bounds[i]) for i, x in enumerate(position)]
                # self.logger.debug(f'[通讯]: 发送脖子命令 position={msg.position}')
            else:
                msg.position = [_clip(position, -bounds[0], bounds[0]), 0.0]
            # 以下字段无实际作用，但必须设置，否则可能导致运控 crash
            # msg.position = [0.7, 0.0]
            msg.velocity = [0.0, 0.0]
            msg.effort = [0.0, 0.0]
            
            self.neck_command_publisher.publish(msg)
            # self.logger.debug(f'[通讯]: 发送脖子命令 position={msg.position}')
            
        except Exception as e:
            # self.logger.error(f'脖子命令回调异常: {str(e)}')
            pass
    
    def _on_adapter_frame_update(self, outputs_by_name):
        """将融合前五路输出按 adaptor 名称映射为 AdapterFrame 消息。"""
        # Manager 线程可能在节点完成发布者初始化前就触发回调。
        if not hasattr(self, 'debug_adapter_frame_publisher'):
            return
        msg = AdapterFrame()
        for adaptor_name in ("face", "mouth", "eye", "eyelid", "neck"):
            frame_output = outputs_by_name[f"{adaptor_name}_adaptor"]
            # update() 返回的 values 和 mask 均为 32 维 numpy 数组。
            setattr(msg, f"{adaptor_name}_positions", frame_output["values"].tolist())
            setattr(msg, f"{adaptor_name}_mask", frame_output["mask"].tolist())

        # 时间戳在真正发布时生成，保留字符串形式。
        msg.timestamp = str(time.time())
        self.debug_adapter_frame_publisher.publish(msg)

    def _on_final_frame_update(self, final_frame):
        """
        Final frame 发布回调（由 HeadManager 主循环在每次获取 final_frame 后调用）
        
        Args:
            final_frame: numpy.ndarray, 32维舵机位置向量（归一化到 [0,1]）
        """
        if not hasattr(self, 'debug_final_frame_publisher'):
            return
        try:
            # 构建 Float32MultiArray 消息
            msg = Float32MultiArray()
            msg.data = final_frame.tolist()
            
            # 发布消息
            self.debug_final_frame_publisher.publish(msg)
            
            # 日志输出（仅每10帧输出一次，避免刷屏）
            # if hasattr(self, '_final_frame_log_counter'):
            #     self._final_frame_log_counter += 1
            #     if self._final_frame_log_counter % 10 == 0:
            #         self.logger.info(f'[调试]: 发布 final_frame 数据 (维度={len(final_frame)}, 前3个值={final_frame[:3]})')
            # else:
            #     self._final_frame_log_counter = 1
                
        except Exception as e:
            self.logger.error(f'Final frame 发布回调异常: {str(e)}')
    

    def choreo_offset_callback(self, msg):
        """接收 [yaw, pitch, tilt] 编排偏移，交给 HeadManager 叠加到自主帧。"""
        data = list(msg.data)
        if len(data) < 3:
            return
        vals = data[:3]
        if not all(np.isfinite(float(x)) for x in vals):
            return
        self.head_manager.set_choreo_offset(vals)

    def servo_command_callback(self, msg):
        """立即处理外部舵机帧；校验或控制权检查失败时保留原状态。"""
        try:
            final_frame = self.head_manager.set_servo_command(msg.positions)
        except (ValueError, PermissionError) as e:
            self.logger.warning(f'ServoControl 指令已拒绝: {e}')
            return
        except Exception as e:
            self.logger.error(f'ServoControl 下发异常: {e}')
            return

        # 复用最终帧调试发布，展示外部最近下发的指令位置。
        self._on_final_frame_update(final_frame)

    def head_control_callback(self, msg):
        """
        面部控制命令回调函数 - 主要业务接口
        """
        self.logger.info(f'\n[通讯]: >> 收到控制指令: task_name={msg.task_name}, \nexpression={msg.expression}, \ntts_meta={msg.tts_meta}, \ntts_status={msg.tts_status}, \nstate_switch={msg.state_switch}, \ninterrupt_level={msg.interrupt_level}, \nactivate_control={msg.activate_control}')
        
        try:
            # 解包消息字段
            task_name = msg.task_name if msg.task_name else ''
            expression = msg.expression if msg.expression else None
            tts_meta_str = msg.tts_meta if msg.tts_meta else None
            tts_status = msg.tts_status if msg.tts_status else None
            state_switch = msg.state_switch if msg.state_switch else None
            interrupt_level = msg.interrupt_level if msg.interrupt_level else None
            # 字符串提供“保持/恢复/关闭”三种语义，避免省略 bool 时误切换控制权。
            if msg.activate_control == '':
                activate_control = None
            elif msg.activate_control == 'True':
                activate_control = True
            elif msg.activate_control == 'False':
                activate_control = False
            else:
                self.logger.warning('HeadControl.activate_control 只接受空字符串、"True" 或 "False"，指令已拒绝')
                return
            
            # 解析tts_meta（JSON字符串）
            tts_meta = None
            if tts_meta_str:
                try:
                    # 处理可能的单引号问题
                    tts_meta_str_clean = tts_meta_str.replace("'", '"')
                    tts_meta = json.loads(tts_meta_str_clean)
                except json.JSONDecodeError as e:
                    self.logger.warning(f'tts_meta JSON解析失败: {e}, 原始数据: {tts_meta_str[:100]}')
                    tts_meta = None
            
            # 处理interrupt_level：如果为空字符串，转换为None
            if interrupt_level == '':
                interrupt_level = None
            
            # 记录任务（用于表情完成回调）
            if expression and expression != "空表情":
                with self.task_lock:
                    self.current_tasks[task_name] = {
                        'expression': expression,
                        'start_time': time.time()
                    }
                # 发布表情开始状态
                self.publish_expression_status(task_name, expression, 1)
            
            # 调用manager的task方法
            success = self.head_manager.task(
                task_name=task_name,
                expression=expression,
                tts_meta=tts_meta,
                tts_status=tts_status,
                state_switch=state_switch,
                interrupt_level=interrupt_level,
                activate_control=activate_control
            )
            
            # if success:
            #     self.logger.info(f'任务已分发: task_name={task_name}')
            # else:
            #     self.logger.warning(f'任务分发失败: {task_name}')
            
        except Exception as e:
            import traceback
            error_msg = traceback.format_exc()
            self.logger.error(f'任务执行异常: {str(e)}\n详细错误信息:\n{error_msg}')
        # self.logger.info(f'***********[通讯]: 任务执行完成: task_name={task_name}')

    def audio_face_clip_callback(self, msg):
        """Receive a flattened Audio2Face servo clip and enqueue it."""
        try:
            frame_dim = len(self.head_manager.default_exp_vec)
            frame_count = int(msg.frame_count)
            values = np.asarray(msg.frames, dtype=np.float32)
            if frame_count <= 0:
                if len(values) % frame_dim != 0:
                    raise ValueError(
                        f"无法从 {len(values)} 个值推导 {frame_dim} 维帧数"
                    )
                frame_count = len(values) // frame_dim

            expected = frame_count * frame_dim
            if len(values) != expected:
                raise ValueError(
                    f"frame_count={frame_count} 需要 {expected} 个值，"
                    f"实际收到 {len(values)} 个"
                )
            frames = values.reshape(frame_count, frame_dim)

            neutral_values = np.asarray(msg.neutral, dtype=np.float32)
            neutral = neutral_values if len(neutral_values) else None
            requested_start_ns = (
                int(msg.header.stamp.sec) * 1_000_000_000
                + int(msg.header.stamp.nanosec)
            )
            start_offset_sec = 0.0
            if requested_start_ns > 0:
                start_offset_sec = (
                    requested_start_ns - self.get_clock().now().nanoseconds
                ) / 1_000_000_000.0
            start_delay_sec = max(0.0, start_offset_sec)
            self.logger.debug(f">>> {msg.source_space}")
            accepted = self.head_manager.audio_face_task(
                task_name=msg.task_name or "audio_face",
                frames=frames,
                fps=msg.fps,
                neutral=neutral,
                source_space=msg.source_space or "facap",
                interrupt_level=msg.interrupt_level or None,
                start_delay_sec=start_delay_sec,
                start_at_monotonic=time.perf_counter() + start_offset_sec,
                is_final=bool(msg.is_final),
            )
            if not accepted:
                self.logger.warning(
                    f"[AudioFace] 当前状态拒绝任务: {msg.task_name}"
                )
        except Exception as e:
            self.logger.error(f"[AudioFace] 接收动画失败: {e}")
    
    def eye_tracking_callback(self, msg):
        """
        眼球追踪回调函数（实时性要求高，不经过队列）

            y
        x   0 ---->  1           
            
            |0,0
            |    0.5,0.5
            |
            V        1,1

            1
        """
        # self.logger.info(f'[通讯]: 收到眼球追踪信息 {msg}')
        try:
            # 自检状态不追踪
            if self.out_status == 0: # or msg.binded_id == -1:
                return
            # 输入契约的固定画面尺寸，单位为像素；标定场景使用同一尺寸。
            image_width_px = 1920.0
            image_height_px = 1080.0
            # # 直接调用manager的眼球追踪处理（如果存在）
            bbox_str = msg.bbox.strip()
            if bbox_str.startswith('[') and bbox_str.endswith(']'):
                bbox_str = bbox_str[1:-1]
            bbox_list = [float(x.strip()) for x in bbox_str.split(',') if x.strip()]

            # 结束追踪最后一个是全 1 的数据，此时发送一个到中位的数据
            if bbox_list == [1.0, 1.0, 1.0, 1.0]:
                self.head_manager.context.set_eye_track_data({
                    "image_x": 0.5,
                    "image_y": 0.5,
                    "valid": True,
                    # 这是回中指令，不是真实 bbox；跳过参考人脸坐标平移。
                    "return_to_tracking_center": True,
                })
                # 调试数据使用 (-1, -1) 显式标记失联，避免复用旧 bbox 造成误判。
                debug_msg = Float32MultiArray()
                debug_msg.data = [-1.0, -1.0]
                self.debug_eye_track_publisher.publish(debug_msg)
                return
            
            # 发布调试数据（cx, cy）
            debug_msg = Float32MultiArray()
            debug_msg.data = [bbox_list[0] / image_width_px, bbox_list[1] / image_height_px]
            self.debug_eye_track_publisher.publish(debug_msg)
            
            self.head_manager.context.set_eye_track_data({
                "image_x": bbox_list[0] / image_width_px,
                "image_y": bbox_list[1] / image_height_px,
                "valid": True
            })
            # self.logger.info(f"[通讯]: 更新眼球追踪数据")#: \n {self.head_manager.context.eye_track_data}")
        except Exception as e:
            self.logger.error(f'眼球追踪回调异常: {str(e)}')
    
    def neck_state_callback(self, msg):
        """
        脖子状态反馈回调函数
        """
        try:
            # 直接调用manager的脖子状态更新（如果存在）
            if hasattr(self.head_manager, 'update_neck_state'):
                neck_state = [msg.position, msg.velocity, msg.effort]
                self.head_manager.update_neck_state(neck_state)
            
        except Exception as e:
            self.logger.error(f'脖子状态回调异常: {str(e)}')
    
    def system_status_callback(self, msg):
        """
        外部系统状态回调（来自 /dg_inter/status）
        
        状态枚举:
        - STATUS_SELF_CHECK = 0
        - STATUS_SLEEPING = 1
        - STATUS_CONFIRMING = 2
        - STATUS_LISTENING = 3
        - STATUS_THINKING = 4
        - STATUS_SPEAKING = 5
        - STATUS_WORKING = 6

        当前仅区分倾听与非倾听：3 请求进入 Listening，其余值请求进入 Idle。
        唤醒类型和 payload 暂不参与切换，同一目标状态不重复进入。
        """
        try:
            self.logger.info(f'[通讯]: >> 收到外部状态: status={msg.status}, wakeup_type={msg.wakeup_type}, payload={msg.payload}')
            self.out_status = msg.status
            if self.out_status == 0:
                self.logger.info(f"[流程]: 系统状态为自检状态，取消闭眼表情播放")

            target_state = "Listening" if self.out_status == B1SystemStatus.STATUS_LISTENING else "Idle"
            # 状态话题可能持续发布；重复进入会触发退出清队列及自主表情计时重置。
            if self.head_manager.state_machine.get_current_state() == target_state:
                return

            # 复用 HeadControl 的 Manager 入口，仅请求状态切换，不附带表情或语音任务。
            self.head_manager.task(
                task_name='system_status_switch',
                expression=None,
                tts_meta=None,
                tts_status=None,
                state_switch=target_state,
                interrupt_level="GLOBAL",
                activate_control=None,
            )
            
        except Exception as e:
            self.logger.error(f'外部状态回调异常: {str(e)}')
    
    def publish_head_status(self):
        """
        定时发布头部状态 (10Hz)
        """
        try:
            msg = HeadStatus()
            msg.header = Header()
            msg.header.stamp = self.get_clock().now().to_msg()
            msg.header.frame_id = 'head_node'
            
            # 获取状态机当前状态
            if hasattr(self.head_manager, 'state_machine'):
                msg.current_state = self.head_manager.state_machine.get_current_state()
            else:
                msg.current_state = 'UNKNOWN'
            
            # 获取当前表情（简化实现）
            msg.current_expression = '空表情'  # 默认值
            
            # 获取是否正在说话
            msg.is_speaking = False
            if hasattr(self.head_manager, 'action_queues'):
                mouth_queue = self.head_manager.action_queues.get('mouth_adaptor')
                audio_face_queue = self.head_manager.action_queues.get(
                    'audio_face_adaptor'
                )
                if (
                    (mouth_queue and not mouth_queue.is_empty())
                    or (
                        audio_face_queue
                        and not audio_face_queue.is_empty()
                    )
                ):
                    msg.is_speaking = True
            
            # 获取活跃任务
            msg.active_tasks = []
            if hasattr(self.head_manager, 'context') and hasattr(self.head_manager.context, 'active_task_ids'):
                for adaptor_name, task_id in self.head_manager.context.active_task_ids.items():
                    if task_id is not None:
                        msg.active_tasks.append(f"{adaptor_name}:{task_id}")
            
            # 获取队列大小
            msg.queue_sizes = []
            if hasattr(self.head_manager, 'action_queues'):
                for queue in self.head_manager.action_queues.values():
                    msg.queue_sizes.append(queue.qsize() if hasattr(queue, 'qsize') else 0)
            
            self.head_status_publisher.publish(msg)
            
        except Exception as e:
            # 静默失败，避免日志刷屏
            pass
    
    def publish_expression_status(self, task_name, expression, status):
        """
        发布表情状态
        """
        try:
            msg = ExpressionStatus()
            msg.expression_id = expression
            msg.status = status
            
            self.expression_status_publisher.publish(msg)
            self.logger.info(f'[通讯]: 发布表情状态: {task_name} - {expression} - {"开始" if status == 1 else "完成"}')
            
        except Exception as e:
            self.logger.error(f'发布表情状态异常: {str(e)}')
    

    def publish_eye_info(self):
        """
        定时发布眼球信息 (30Hz)
        """
        try:
            # 获取眼球信息（如果manager支持）
            if hasattr(self.head_manager, 'get_current_eye_position'):
                eye_info = self.head_manager.get_current_eye_position()
                if eye_info is not None:
                    msg = EyeInfo()
                    msg.header = Header()
                    msg.header.stamp = self.get_clock().now().to_msg()
                    msg.header.frame_id = 'head_node'
                    msg.x_left, msg.x_right, msg.y_left, msg.y_right = eye_info
                    self.eye_info_publisher.publish(msg)
        except Exception as e:
            # 静默失败，避免日志刷屏
            pass
    
    # def publish_neck_command(self):
    #     """
    #     定时发布脖子控制命令 (20Hz)
    #     """
    #     try:
    #         # 获取脖子命令（如果manager支持）
    #         if hasattr(self.head_manager, 'get_current_neck_command'):
    #             neck_cmd = self.head_manager.get_current_neck_command()
    #             if neck_cmd is not None:
    #                 msg = JointCommand()
    #                 msg.header = Header()
    #                 msg.header.stamp = self.get_clock().now().to_msg()
    #                 msg.header.frame_id = 'head_node'
                    
    #                 if isinstance(neck_cmd, (list, tuple)) and len(neck_cmd) >= 1:
    #                     msg.position = float(neck_cmd[0])
    #                     msg.velocity = float(neck_cmd[1]) if len(neck_cmd) > 1 else 0.0
    #                     msg.effort = float(neck_cmd[2]) if len(neck_cmd) > 2 else 0.0
    #                 else:
    #                     msg.position = float(neck_cmd)
    #                     msg.velocity = 0.0
    #                     msg.effort = 0.0
    #                 self.logger.info(f"[通讯]: 发布脖子控制指令")
    #                 self.neck_command_publisher.publish(msg)
    #     except Exception as e:
    #         # 静默失败，避免日志刷屏
    #         pass

    def _get_node_status(self):
        """
        汇聚各层状态，返回 (status, payload)
          status: 'running' | 'error'
          payload: 错误原因字符串，正常时为空字符串
        """
        errors = []

        # 1. 主循环线程是否存活
        try:
            if not self.head_manager.thread.is_alive():
                errors.append("主循环线程已停止")
        except Exception as e:
            errors.append(f"主循环线程检查异常: {e}")

        # 2. 硬件串口是否可用
        try:
            head = self.head_manager.head
            if hasattr(head, 'head_controller') and hasattr(head.head_controller, 'head_motors'):
                motors = head.head_controller.head_motors
                if motors and hasattr(motors[0], 'kit'):
                    kit = motors[0].kit
                    items = kit.items() if isinstance(kit, dict) else enumerate(kit)
                    for idx, sdk in items:
                        if hasattr(sdk, '_check_serial') and not sdk._check_serial():
                            errors.append(f"串口{idx}连接异常")
        except Exception as e:
            errors.append(f"硬件串口检查异常: {e}")

        if errors:
            return 'error', '; '.join(errors)
        return 'running', ''

    def publish_heartbeat(self):
        """发布心跳消息"""
        msg = String()
        status, payload = self._get_node_status()
        heartbeat_data = {
            'node_name': "head_node",
            'status': status,
            'payload': payload,
            'timestamp': time.time()
        }
        
        msg.data = json.dumps(heartbeat_data)
        
        self.heartbeat_publisher.publish(msg)
        self.logger.debug('已发送心跳')


    def get_expression_list_callback(self, request, response):
        """
        获取表情列表服务的回调函数
        """
        try:
            self.logger.info("[通讯]: 收到获取表情列表的请求")
            
            # 构建表情列表响应
            response.expression_list.header.stamp = self.get_clock().now().to_msg()
            response.expression_list.header.frame_id = 'head_node'
            
            # 从 HeadManager 获取表情列表
            if hasattr(self.head_manager, 'resources') and 'expressions' in self.head_manager.resources:
                expressions = list(self.head_manager.resources['expressions'].keys())
                # 过滤掉重置和其他系统表情
                filtered_expressions = [expr for expr in expressions if expr not in ['重置', '空表情']]
                response.expression_list.expressions = sorted(filtered_expressions)  # 排序便于使用
            else:
                response.expression_list.expressions = []
                self.logger.warning("HeadManager 中未找到表情资源")
            
            self.logger.info(f"  返回表情列表 ({len(response.expression_list.expressions)} 个): {response.expression_list.expressions}")
            return response
            
        except Exception as e:
            self.logger.error(f"获取表情列表服务异常: {str(e)}")
            # 返回空列表作为错误处理
            response.expression_list.expressions = []
            return response

    def demo_control_callback(self, request, response):
        """
        演示模式控制服务的回调函数
        
        Request:
            expressions: 要循环播放的表情列表，空数组=停止demo模式
            interval_sec: 每个表情之间的间隔时间(秒)
        
        Response:
            success: 操作是否成功
            message: 返回消息
        """
        try:
            expressions = np.array(request.expressions) if request.expressions else np.array([])
            interval_sec = request.interval_sec if request.interval_sec > 0 else 3.0

            current_state = self.head_manager.state_machine.get_current_state()
            # # 如果当前不是Demo状态，则切换为Demo态
            # if current_state != target_state:
            #     self.head_manager.task(
            #             task_name='', expression='', tts_meta='',
            #             tts_status='', state_switch=target_state, interrupt_level="GLOBAL"
            #         )
            # 空表情列表 = 停止演示模式
            if expressions.size == 0:
                self.logger.info("[通讯]: 收到停止Demo模式的请求")
                
                # 如果当前是 Demo 状态，停止循环并切换到 Idle
                if current_state == "Demo": # 当state为Demo时，current_strategy为Demo strategy的实例
                    demo_strategy = self.head_manager.state_machine.get_current_strategy()
                    if hasattr(demo_strategy, 'stop'):
                        demo_strategy.stop()
                    # 切换回 Idle 状态
                    self.head_manager.task(
                        task_name='', expression='', tts_meta='',
                        tts_status='', state_switch='Idle', interrupt_level="GLOBAL"
                    )
                    response.success = True
                    response.message = "[演示] 演示结束, 返回 Idle 状态"
                else:
                    response.success = True
                    response.message = "Demo mode not active (current state: {})".format(current_state)
                
                self.logger.info(f"  Demo停止: {response.message}")
                return response

            # 启动演示模式
            self.logger.info(f"[通讯]: 收到启动Demo模式的请求: expressions={expressions}, interval={interval_sec}s")

            # 验证表情是否存在
            available_expressions = np.array(list(self.head_manager.resources['expressions'].keys()))
            valid_mask = np.isin(expressions, available_expressions)

            valid_expressions = expressions[valid_mask].tolist()
            invalid_expressions = expressions[~valid_mask].tolist()

            # 如果当前不是 Demo 状态，先切换
            if current_state != "Demo":
                self.head_manager.task(
                    task_name='', expression='', tts_meta='',
                    tts_status='', state_switch='Demo', interrupt_level="GLOBAL"
                )
                # 等待状态切换完成
                time.sleep(0.1)
            # 重新获取 strategy 实例
            demo_strategy = self.head_manager.state_machine.get_current_strategy()

            # 设置表情列表并启动循环
            if hasattr(demo_strategy, 'set_expression_list'):
                demo_strategy.set_expression_list(valid_expressions, interval_sec)
                response.success = True
                if len(invalid_expressions) == 0:
                    response.message = f"[演示] 表情循环演示启动, interval={interval_sec}s"
                else:
                    response.message = f"[演示] 表情循环演示启动，部分请求表情不可用： {invalid_expressions}"
                self.logger.info(f"[演示]   Demo启动成功: {response.message}")
            else:
                response.success = False
                response.message = "[演示] 切换到演示模式失败"
                self.logger.error(f"[演示]   Demo启动失败: {response.message}")

            return response

        except Exception as e:
            import traceback
            error_msg = traceback.format_exc()
            self.logger.error(f"[演示] 演示模式控制服务异常: {str(e)}\n{error_msg}")
            response.success = False
            response.message = f"Error: {str(e)}"
            return response
    

def main(args=None):
    logger = get_logger()
    logger.info(f"\n\n {'='*150}\n\n |{' '*70} START {' '*70}| \n\n {'='*150}\n")
    blessing = DevBlessing(logger)
    blessing.print_blessing(0)

    rclpy.init(args=args)
    try:
        manager = HeadNodeMain()
        executor = MultiThreadedExecutor(4)
        executor.add_node(manager)
        try:
            # 使用有限等待检查退出事件，不通过提前关闭 ROS Context 来中断 spin。
            while rclpy.ok() and not manager.shutdown_requested.is_set():
                executor.spin_once(timeout_sec=0.1)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                # 完整播放关机表情，再停止后台线程、关闭硬件通信。
                try:
                    manager.head_manager.return_to_default(expression="关机")
                    manager.head_manager.stop()
                finally:
                    controller = getattr(getattr(manager.head_manager, "head", None), "head_controller", None)
                    if controller is not None:
                        controller.shutdown()
                    manager.head_manager.shutdown()
            except Exception as e:
                manager.shutdown_error = str(e)
                raise
            finally:
                # 异常时也唤醒回调，避免它一直等待；发送响应后再销毁节点。
                manager.shutdown_complete.set()
                executor.shutdown()
                manager.destroy_node()
    finally:
        # 检查 rclpy 是否已经关闭，避免重复关闭
        logger.info(f"[流程控制]: 节点关闭 \n")
        logger.info(f"{'='*150}")
        try:
            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            # 如果已经关闭或出现其他错误，忽略
            pass


if __name__ == '__main__':
    main()

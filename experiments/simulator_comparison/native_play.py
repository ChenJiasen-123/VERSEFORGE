"""Play the SAME sealed preview tracks through this robot's native motor inputs.

The installed legacy gateway drops servo_command and activate_control. Native
head/body targets use the installed message types; audio keeps the HAL path.
DDS acknowledgment is delivery evidence, never a measured actuator position.
"""
import argparse
import json
import re
from pathlib import Path
import signal
import time
from uuid import uuid4

from performance.program import load_program
from performance.robot_runtime import RosHalTransport, read_pcm, TelemetryJournal, program_identity, utc_now


def sample_body(body, t):
    positions = list(body['profile']['neutral'])
    for event in body['events']:
        if event['kind'] != 'pose':
            raise ValueError('Calibration requires explicit poses; named actions have no preview trajectory')
        if t < event['t']:
            break
        span = event['smooth_step'] * event['step_gap_ms'] / 1000
        k = max(0., min(1., (t-event['t'])/span))
        positions = [a+(b-a)*k for a,b in zip(positions,event['positions'])]
        if t < event['t'] + event['duration_s']:
            break
    return positions


def validate_body_excursion(body, amplitude, *, capture_waist=False):
    if not .05 <= amplitude <= .50:
        raise ValueError('Calibration amplitude must be in .05..0.50')
    for event in body['events']:
        if event['kind'] != 'pose' or any(abs(x-y) > amplitude+1e-6 for x,y in zip(event['positions'],body['profile']['neutral'])):
            raise ValueError('Calibration body targets exceed the selected neutral excursion')
        if amplitude > .15:
            p = event['positions']
            allowed = (0,1,2,3,5,6,7,8,9) if capture_waist else (0,1,2,3,6,7,8,9)
            if p[4] != .5 or (not capture_waist and p[5] != .5) or sum(abs(p[i]-.5)>1e-6 for i in allowed) > 1:
                raise ValueError('Full-range capture requires isolated arm channels and neutral neck/waist')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', type=Path, required=True)
    ap.add_argument('--events', type=Path, required=True)
    ap.add_argument('--report', type=Path, required=True)
    ap.add_argument('--stop-file', type=Path)
    ap.add_argument('--volume', type=int, default=65)
    ap.add_argument('--body-amplitude', type=float, default=.05)
    ap.add_argument('--capture-waist', action='store_true')
    a = ap.parse_args()
    if not 0 <= a.volume <= 80:
        raise ValueError('Calibration volume must be in 0..80')
    program = load_program(a.program)
    body = program['body']
    validate_body_excursion(body,a.body_amplitude,capture_waist=a.capture_waist)
    sample_body(body, 0)
    from head_msgs.msg import HeadControl, ServoControl
    from em_msgs.msg import MotorAction
    from hal_interfaces.srv import SetVolume, GetVolume
    from rclpy.duration import Duration
    tx = RosHalTransport(domain_id=100, dds_profile='/data/program/b1/environment/fastdds_eth1.xml')
    rclpy, node = tx.rclpy, tx.node
    control = node.create_publisher(HeadControl, '/head_node/head_command', 5)
    face = node.create_publisher(ServoControl, '/head_node/servo_command', 1)
    arm = node.create_publisher(MotorAction, '/body_action', 1)
    observed = {'head_action': 0}
    def downstream(m):
        observed.update(head_action=observed['head_action']+1,
                        last_head_action={'convert':m.convert,'positions':list(m.data)})
    node.create_subscription(MotorAction, '/head_action', downstream, 100)
    pcm, rate, total = read_pcm(program['audio']['path'])
    chunks = [pcm[i:i+rate//10*2] for i in range(0,len(pcm),rate//10*2)]
    journal = TelemetryJournal(a.events)
    session = 'vf-native-'+uuid4().hex
    origin = None
    stopped = [False]
    counts = {'face':0,'body':0,'body_frames':0,'audio_chunks':0}
    report = {'status':'failed','physical_execution_verified':False}
    head_receipts = []
    head_log = Path('/proc/5986/root/opt/nezhahal/head_node/log/head_node_20261130.log')
    motor_log = Path('/data/program/em/ros2/log/port/portlog_20261130.log')
    motor_offset = motor_log.stat().st_size
    readbacks = []
    def collect_readbacks():
        nonlocal motor_offset
        with motor_log.open('rb') as stream:
            stream.seek(motor_offset);data=stream.read();motor_offset=stream.tell()
        for line in data.decode('utf-8',errors='replace').splitlines():
            match=re.search(r'(eyelid_r_upper|eyelid_l_upper|left_[1-4]|right_[1-4]|waist) 当前角度：([-\d.]+|None) 预设角度：([-\d.]+)',line)
            if match:
                readbacks.append({'recorded_at':line[:23],'channel':match[1],
                                  'current_angle':None if match[2]=='None' else float(match[2]),
                                  'target_angle':float(match[3]),'basis':'motor driver log'})
    def emit(event, **extra):
        row = journal.append({'schema':'vf-runtime-event-1','session_id':session,'program_id':program_identity(program),
                        'program_manifest_sha256':program_identity(program),'title':program['title'],
                        'time_utc':utc_now(),'emitted_utc':utc_now(),'mode':'live_ros2','source':'native_comparison',
                        'elapsed_s':min(total,time.monotonic()-origin) if origin else 0.,'duration_s':total,
                        'physical_execution_verified':False,'event':event,**extra})
        print(json.dumps(row,ensure_ascii=False),flush=True)
    def head(active):
        # On this installed stack wait_for_all_acked times out even though the
        # head's own log proves reception. Require a fresh application receipt.
        offset = head_log.stat().st_size
        m=HeadControl();m.activate_control='True' if active else 'False';m.interrupt_level='LOCAL'
        control.publish(m)
        deadline=time.monotonic()+2
        expected='activate_control='+m.activate_control
        while time.monotonic()<deadline:
            tx.poll(.02)
            with head_log.open('rb') as stream:
                stream.seek(offset);tail=stream.read().decode('utf-8',errors='replace')
            if expected in tail:
                head_receipts.append({'activate_control':m.activate_control,'basis':'fresh head_node log'})
                return
        raise RuntimeError('No fresh head_node application receipt for '+expected)
    def audio(state, data=b''):
        tx.publish({'msg_type':'audio_play','session_id':session,'play_state':state,
                    'sample_rate':rate,'int_args':[1],'audio_bytes':list(data)})
    signal.signal(signal.SIGINT,lambda *_:stopped.__setitem__(0,True))
    signal.signal(signal.SIGTERM,lambda *_:stopped.__setitem__(0,True))
    if hasattr(signal,'SIGHUP'):
        signal.signal(signal.SIGHUP,lambda *_:stopped.__setitem__(0,True))
    disabled = started = False
    try:
        deadline=time.monotonic()+5
        while time.monotonic()<deadline and not all(p.get_subscription_count() for p in [control,face,arm,tx.publisher]):
            tx.poll(.05)
        matches={name:p.get_subscription_count() for name,p in [('head_control',control),('face',face),('body',arm),('audio_gateway',tx.publisher)]}
        if not all(matches.values()):raise RuntimeError('Missing native receiver: '+str(matches))
        get=node.create_client(GetVolume,'/hal/system_setting/get_volume')
        setvol=node.create_client(SetVolume,'/hal/system_setting/set_volume')
        if not get.wait_for_service(timeout_sec=2) or not setvol.wait_for_service(timeout_sec=2):
            raise RuntimeError('Volume services missing')
        f=get.call_async(GetVolume.Request());rclpy.spin_until_future_complete(node,f,timeout_sec=3)
        if not f.done() or not f.result() or not f.result().success:raise RuntimeError('Cannot read volume')
        previous=f.result().volume
        req=SetVolume.Request();req.volume=a.volume;req.mute=False
        f=setvol.call_async(req);rclpy.spin_until_future_complete(node,f,timeout_sec=3)
        if not f.done() or not f.result() or not f.result().success:raise RuntimeError('Cannot set volume')
        disabled=True;head(False)
        # Explicit native head control avoids the old gateway dropping str_args[7].
        origin=time.monotonic();started=True;audio(1)
        emit('started',counts=dict(counts),native_receivers=matches,volume_before=previous,volume_after=a.volume)
        ai=0;last_report=-1
        for row in program['face']['frames']:
            while time.monotonic()-origin<row['t']:
                if stopped[0] or (a.stop_file and a.stop_file.exists()):raise InterruptedError('stop requested')
                tx.poll(min(.01,max(0.,row['t']-(time.monotonic()-origin))))
            if stopped[0] or (a.stop_file and a.stop_file.exists()):raise InterruptedError('stop requested')
            t=row['t']
            while ai<len(chunks) and ai*.1<=t+1e-6:
                audio(2,chunks[ai]);ai+=1;counts['audio_chunks']+=1
            m=ServoControl();m.positions=row['positions'];face.publish(m);counts['face']+=1
            m=MotorAction();m.convert=False;m.data=sample_body(body,t);arm.publish(m);counts['body_frames']+=1
            counts['body']=sum(event['t']<=t for event in body['events'])
            if int(t)>last_report:
                collect_readbacks()
                last_report=int(t);emit('progress',counts=dict(counts),targets={'face_positions':row['positions'],'body_positions':list(m.data)},
                                       downstream_head=observed.get('last_head_action'))
            tx.poll(0.)
        while time.monotonic()-origin<total+.3:tx.poll(.01)
        audio(3)
        delivered={name:p.wait_for_all_acked(Duration(seconds=1)) for name,p in [('face',face),('body',arm),('audio_gateway',tx.publisher)]}
        report={'status':'targets_delivered' if all(delivered.values()) else 'delivery_unconfirmed',
                'counts':counts,'dds_acked':delivered,'observed':observed,
                'head_control_receipts':head_receipts,
                'physical_execution_verified':False,'completion_basis':'DDS delivery; video required to verify physical motion'}
    except BaseException as e:
        report.update(status='stopped' if isinstance(e,InterruptedError) else 'failed',error=str(e),counts=counts)
        if started:audio(4)
    finally:
        if disabled:
            try:head(True)
            except Exception as e:report['head_restore_error']=str(e)
        report['head_control_receipts']=list(head_receipts)
        collect_readbacks()
        report['actuator_readback']=readbacks
        emit('finished',**report)
        a.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False),flush=True)
        tx.close()
    if report['status'] in ('failed','stopped'):
        raise SystemExit(2)


if __name__=='__main__':main()

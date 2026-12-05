"""Run the IndexTTS audio stage on a configured GPU SSH host, not on the robot."""
import json
import os
from pathlib import Path
import re
import shlex
import tempfile
import wave

from .program import file_hash

MODEL_REVISION = "xiamu-e1-20261202"
E1_WEIGHT = "recitation/work/indextts25-lora/frozen/e1-approved-20261202/gpt-exported.pth"
E1_SHA256 = "c806addb621033cc33056e7f12933595c3db7d0f3816da162f8b8addb6e07aa5"

ARTIFACTS = {"robot_16k.wav": 32_000_000, "face_timeline.json": 256_000,
             "audio_report.json": 256_000, "poem.json": 256_000, "native-plan.json": 256_000}
TMP = re.compile(r"/tmp/verseforge-audio\.[A-Za-z0-9]{8,20}")


def config_path():
    return Path(os.environ.get("VERSEFORGE_AUDIO_SSH_CONFIG") or
                Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".config"))) /
                "VerseForge" / "audio-ssh.json")


def enabled():
    return config_path().is_file()


def _password():
    if "VERSEFORGE_AUDIO_SSH_PASSWORD" in os.environ:
        return os.environ["VERSEFORGE_AUDIO_SSH_PASSWORD"]
    secret = config_path().with_name("audio-ssh.credential")
    if not secret.is_file() or os.name != "nt":
        return None
    # PowerShell ConvertFrom-SecureString writes a hex-encoded Windows DPAPI blob.
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    raw = bytes.fromhex(secret.read_text(encoding="ascii").strip())
    buffer = ctypes.create_string_buffer(raw)
    incoming = Blob(len(raw), ctypes.addressof(buffer))
    clear = Blob()
    decrypt = ctypes.WinDLL("Crypt32", use_last_error=True).CryptUnprotectData
    decrypt.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    decrypt.restype = wintypes.BOOL
    if not decrypt(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(clear)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(clear.data, clear.size).decode("utf-16-le")
    finally:
        ctypes.memset(clear.data, 0, clear.size)
        free = ctypes.WinDLL("Kernel32", use_last_error=True).LocalFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = ctypes.c_void_p
        free(clear.data)


def _exec(ssh, command, timeout=600, *, quiet=False):
    _, out, _ = ssh.exec_command(command + (" 2>&1" if quiet else ""), timeout=timeout)
    payload = out.read()
    if out.channel.recv_exit_status():
        # Do not include server output (which may contain poem text or provider errors).
        raise RuntimeError("苍梧音频任务失败；请检查服务器的 GPU / IndexTTS 环境和朗读规划配置。")
    return payload


def _verify(stage):
    wav = stage / "robot_16k.wav"
    report = json.loads((stage / "audio_report.json").read_text(encoding="utf-8"))
    timeline = json.loads((stage / "face_timeline.json").read_text(encoding="utf-8"))
    with wave.open(str(wav), "rb") as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, 16000):
            raise ValueError("Expected mono PCM16 16 kHz robot audio")
        duration = stream.getnframes() / stream.getframerate()
    starts, ends, lines = (timeline[k] for k in ("onsets", "ends", "lines"))
    if (not duration or report.get("voice") not in ("xiamu-poetry", "dongqing") or report.get("engine") != "IndexTTS-2.5"
            or report.get("audio_sha256") != file_hash(wav) or timeline.get("audio") != wav.name
            or abs(timeline["duration"] - duration) > 1 / 16000
            or not len(starts) == len(ends) == len(lines) > 0
            or not all(0 <= a < b <= duration and (i == 0 or a >= ends[i-1])
                       for i, (a, b) in enumerate(zip(starts, ends)))):
        raise ValueError("苍梧返回的音频、校验值或逐句时间轴不一致")


def _upload_plan(sftp, poem_path, plan_path, remote_path, *, replay):
    """Upload an explicit plan or create one locally; never send API secrets."""
    if plan_path is not None:
        sftp.put(str(plan_path), remote_path)
        return
    if replay:
        raise ValueError("Replay requires an explicitly approved native plan")
    from poetry_agent.client import DeepSeekClient, load_env
    from recitation.scripts.plan_recitation import create_plan

    load_env(Path(__file__).resolve().parents[1] / ".env")
    with tempfile.TemporaryDirectory(prefix="vf-recitation-plan-") as folder:
        local = Path(folder) / "plan.json"
        create_plan(Path(poem_path), DeepSeekClient(), local)
        if not local.is_file() or not 0 < local.stat().st_size <= ARTIFACTS["native-plan.json"]:
            raise ValueError("Local recitation planner did not produce a valid-size plan")
        sftp.put(str(local), remote_path)


def _produce_legacy(poem_path, audio_dir, *, plan_path=None, replay=False):
    import paramiko

    cfg = json.loads(config_path().read_text(encoding="utf-8-sig"))
    ssh = paramiko.SSHClient()
    ssh.load_system_host_keys(str(Path.home() / ".ssh" / "known_hosts"))
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    password = _password()
    tmp = None
    try:
        ssh.connect(cfg["host"], port=int(cfg["port"]), username=cfg["user"],
                    password=password, look_for_keys=password is None, allow_agent=password is None,
                    timeout=8, banner_timeout=8, auth_timeout=8)
        tmp = _exec(ssh, "mktemp -d /tmp/verseforge-audio.XXXXXXXX", 12).decode("ascii").strip()
        if not TMP.fullmatch(tmp):
            tmp = None
            raise RuntimeError("Unexpected remote job directory")
        q = shlex.quote
        root = q(cfg["project"])
        with ssh.open_sftp() as sftp:
            sftp.get_channel().settimeout(25)
            sftp.put(str(poem_path), tmp + "/poem.json")
            words = ["env", "-u", "PYTHONPATH", "-u", "PYTHONHOME", "PYTHONNOUSERSITE=1",
                     "NUMBA_CACHE_DIR=" + tmp + "/numba", "recitation/vendor/IndexTTS/.venv/bin/python", "recitation/scripts/produce_program_audio.py", "--poem", tmp + "/poem.json",
                     "--out", tmp + "/audio", "--device", "cuda"]
            if Path(audio_dir).exists() and any(Path(audio_dir).iterdir()):
                raise ValueError("Use a fresh audio directory; existing audio was not overwritten")
            _upload_plan(sftp, poem_path, plan_path, tmp + "/plan.json", replay=replay)
            words += ["--plan", tmp + "/plan.json"]
            command = "set -e; cd " + root + "; "
            if replay:
                words += ["--replay"]
            else:
                model = tmp + "/model"
                command += (
                    "printf '%s\\n' " + q(E1_SHA256 + "  " + E1_WEIGHT) + " | sha256sum -c -; "
                    "mkdir -- " + q(model) + "; "
                    'for f in "$PWD"/recitation/models/IndexTTS-2.5/*; do '
                    'if [ "${f##*/}" != "gpt.pth" ]; then ln -s -- "$f" ' + q(model + "/") + '; fi; done; '
                    'ln -s -- "$PWD/' + E1_WEIGHT + '" ' + q(model + "/gpt.pth") + "; "
                )
                words.insert(6, "VERSEFORGE_INDEXTTS_MODEL_DIR=" + model)
            _exec(ssh, command + "timeout -k 15s 720s " + shlex.join(words), timeout=750, quiet=True)
            with tempfile.TemporaryDirectory(prefix="vf-audio-") as folder:
                stage = Path(folder)
                for name, limit in ARTIFACTS.items():
                    path = tmp + "/audio/" + name
                    if not 0 < sftp.stat(path).st_size <= limit:
                        raise ValueError("Invalid remote audio artifact size: " + name)
                    sftp.get(path, str(stage / name))
                _verify(stage)
                report = stage / "audio_report.json"
                data = json.loads(report.read_text(encoding="utf-8"))
                data["execution_backend"] = "cangwu-ssh-replay" if replay else "cangwu-ssh-cuda"
                if not replay:
                    data.update(model_revision=MODEL_REVISION, model_weight_sha256=E1_SHA256)
                report.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                audio_dir = Path(audio_dir)
                audio_dir.mkdir(parents=True, exist_ok=True)
                # Publish the timeline last; a failed transfer cannot look complete.
                for name in [n for n in ARTIFACTS if n != "face_timeline.json"] + ["face_timeline.json"]:
                    with (audio_dir / name).open("xb") as out:
                        out.write((stage / name).read_bytes())
    finally:
        if tmp:
            try:
                _exec(ssh, "rm -rf -- " + shlex.quote(tmp), 20)
            except Exception:
                pass
        ssh.close()


def produce(poem_path, audio_dir, *, plan_path=None, replay=False):
    """New console production defaults to native gain and CTC alignment."""
    if replay or plan_path is not None:
        return _produce_legacy(poem_path, audio_dir, plan_path=plan_path, replay=replay)
    from .recitation_audio import render_configured_batch
    poem = json.loads(Path(poem_path).read_text(encoding='utf-8-sig'))
    poem = poem.get('poem', poem)
    target = Path(audio_dir)
    if target.exists() and any(target.iterdir()):
        raise ValueError('Use a fresh audio directory; existing audio was not overwritten')
    with tempfile.TemporaryDirectory(prefix='vf-ctc-audio-') as folder:
        rows = list(render_configured_batch(poem, Path(folder), {}))
        if len(rows) != 1:raise ValueError('Expected one default audio take')
        stage = Path(folder)/rows[0]['id']
        target.mkdir(parents=True, exist_ok=True)
        paths = sorted(stage.iterdir(), key=lambda p:p.name=='face_timeline.json')
        for path in paths:
            if path.is_file():
                with (target/path.name).open('xb') as stream:stream.write(path.read_bytes())

"""把一次生成结果打包成可下载、自校验的 bundle。

内容：
  full.wav / full_lufs.wav   音频
  manifest.json              分段清单（每段文字 + 停顿）
  timeline_chars.json        逐字时间轴（含越界检查）
  checksums.txt              各文件 SHA256
  bundle.json                元信息（时长/哈希/越界/取回时间）

用法：
  python bundle_audio.py --dir work/requests/<时间戳>
输出：
  work/requests/<时间戳>/bundle.tar.gz
"""
import argparse
import hashlib
import json
import os
import subprocess
import tarfile
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PY = "/home/cwadmin/verseforge-gpu/recitation/vendor/IndexTTS/.venv/bin/python"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    args = ap.parse_args()
    d = args.dir

    # 1) 生成/刷新逐字时间轴（CTC 字符级强制对齐）
    subprocess.run([PY, os.path.join(HERE, "gen_timeline_ctc.py"), "--dir", d],
                   check=True, stdout=subprocess.DEVNULL)

    files = ["full.wav", "full_out.wav", "manifest.json", "timeline_chars.json"]
    missing = [f for f in files if not os.path.exists(os.path.join(d, f))]
    if missing:
        raise SystemExit(f"缺少文件：{missing}")

    tl = json.load(open(os.path.join(d, "timeline_chars.json")))
    checksums = {}
    for f in files:
        checksums[f] = sha256(os.path.join(d, f))

    bundle = {
        "out_dir": d,
        "bundled_at": datetime.now().isoformat(timespec="seconds"),
        "audio_duration_s": tl["check"]["audio_duration_s"],
        "chars": len(tl["chars"]),
        "segments": len(tl["segments"]),
        "out_of_bounds_chars": tl["check"]["out_of_bounds_chars"],
        "out_of_bounds_ok": tl["check"]["out_of_bounds_ok"],
        "files": checksums,
    }
    json.dump(bundle, open(os.path.join(d, "bundle.json"), "w"), ensure_ascii=False, indent=2)
    with open(os.path.join(d, "checksums.txt"), "w") as f:
        for fn, h in checksums.items():
            f.write(f"{h}  {fn}\n")

    tar = os.path.join(d, "bundle.tar.gz")
    with tarfile.open(tar, "w:gz") as tf:
        for fn in files + ["bundle.json", "checksums.txt"]:
            tf.add(os.path.join(d, fn), arcname=fn)
    print(json.dumps({"bundle": tar, "bundle_json": os.path.join(d, "bundle.json"),
                      "checks": bundle}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

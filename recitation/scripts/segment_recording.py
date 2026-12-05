"""Non-destructive pause-based first-pass dataset segmentation, without ASR."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import wave


def silence_spans(text, duration):
    events = re.findall(r'silence_(start|end):\s*([\d.]+)', text)
    spans, start = [], None
    for kind, value in events:
        time = min(duration, max(0., float(value)))
        if kind == 'start':
            start = time
        elif start is not None:
            if time > start:
                spans.append((start, time))
            start = None
    if start is not None and duration > start:
        spans.append((start, duration))
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def plan_segments(spans, duration, target=9., maximum=18., long_gap=1.2):
    """Group speech islands; every split stays inside detected silence."""
    regions, cursor = [], 0.
    for start, end in spans:
        if start > cursor:
            regions.append((cursor, start))
        cursor = end
    if duration > cursor:
        regions.append((cursor, duration))
    count = len(regions)
    costs, previous = [math.inf] * (count + 1), [None] * (count + 1)
    costs[0] = 0.
    for i in range(count):
        for j in range(i, count):
            if j > i and regions[j][0] - regions[j - 1][1] >= long_gap:
                break
            seconds = regions[j][1] - regions[i][0]
            if j > i and seconds > maximum:
                break
            cost = 1 + ((seconds - target) / target) ** 2
            if seconds < 2:
                cost += (2 - seconds) * 8
            if seconds > maximum:
                cost += 20 + seconds - maximum
            if j + 1 < count:
                gap = regions[j + 1][0] - regions[j][1]
                cost += .6 / (gap + .05)
            candidate = costs[i] + cost
            if candidate < costs[j + 1]:
                costs[j + 1], previous[j + 1] = candidate, i
    groups, at = [], count
    while at:
        first = previous[at]
        if first is None:
            raise ValueError('Could not find a pause-only segmentation')
        groups.append((first, at - 1))
        at = first
    result = []
    for first, last in reversed(groups):
        speech_start, speech_end = regions[first][0], regions[last][1]
        left = (regions[first - 1][1] + speech_start) / 2 if first else 0.
        right = (speech_end + regions[last + 1][0]) / 2 if last + 1 < count else duration
        start, end = max(left, speech_start - .18), min(right, speech_end + .25)
        flags = []
        if end - start < 2:
            flags.append('short_clip_review')
        if end - start > maximum + .43:
            flags.append('long_span_preserved_no_safe_pause')
        result.append({'start_s': start, 'end_s': end, 'speech_start_s': speech_start,
                       'speech_end_s': speech_end, 'review_flags': flags})
    return result


def sha256(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def run(source, output, *, scan_log=None, silence_json=None, threshold=-45., pause=.3, clip_prefix='xiamu'):
    source, output = Path(source).resolve(), Path(output).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not re.fullmatch(r'[A-Za-z0-9_-]+', clip_prefix):
        raise ValueError('Clip prefix must contain only letters, digits, underscores and hyphens')
    if output.exists() and any(output.iterdir()):
        raise ValueError('Choose an empty output directory; never overwrite existing audio')
    source_hash = sha256(source)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'clips').mkdir()
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('ffmpeg is required')
    decoded = output / '_decoded-source.wav'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n', '-i', str(source),
                    '-vn', '-ac', '1', '-ar', '48000', '-c:a', 'pcm_s16le', str(decoded)], check=True)
    with wave.open(str(decoded), 'rb') as reader:
        rate = reader.getframerate()
        duration = reader.getnframes() / rate
        detection = {'method': 'ffmpeg_silencedetect'}
        if silence_json:
            detection = json.loads(Path(silence_json).read_text(encoding='utf-8'))
            spans = [(float(a), float(b)) for a, b in detection['spans']]
            scan = ''.join(f'silence_start: {a}\nsilence_end: {b}\n' for a, b in spans)
            (output / 'detection.json').write_text(json.dumps(detection, ensure_ascii=False, indent=2), encoding='utf-8')
        elif scan_log:
            scan = Path(scan_log).read_text(encoding='utf-8', errors='replace')
        else:
            proc = subprocess.run([ffmpeg, '-hide_banner', '-nostats', '-nostdin', '-i', str(source),
                                   '-vn', '-af', f'silencedetect=noise={threshold}dB:d={pause}',
                                   '-f', 'null', '-'], capture_output=True, text=True, errors='replace', check=True)
            scan = proc.stderr
        (output / 'silence-scan.log').write_text(scan, encoding='utf-8')
        spans = silence_spans(scan, duration)
        if not spans:
            raise ValueError('No pauses detected; inspect audio instead of cutting at arbitrary times')
        rows = plan_segments(spans, duration)
        for index, row in enumerate(rows, 1):
            begin, end = round(row['start_s'] * rate), round(row['end_s'] * rate)
            reader.setpos(begin)
            pcm = reader.readframes(end - begin)
            if len(pcm) != (end - begin) * 2:
                raise ValueError('Truncated decoded source')
            relative = f'clips/{clip_prefix}-{index:04d}.wav'
            with wave.open(str(output / relative), 'wb') as writer:
                writer.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
                writer.writeframes(pcm)
            row.update({'id': f'{clip_prefix}-{index:04d}', 'audio': relative,
                        'start_sample': begin, 'end_sample': end,
                        'start_s': begin / rate, 'end_s': end / rate,
                        'duration_s': (end - begin) / rate, 'sample_rate': rate,
                        'sha256': sha256(output / relative), 'text': None,
                        'transcription_status': 'pending', 'speaker_verified': False,
                        'semantic_boundary_verified': False, 'training_ready': False})
    # Verify stored audio independently before disposing of our own decode cache.
    for row in rows:
        with wave.open(str(output / row['audio']), 'rb') as reader:
            if reader.getnframes() != row['end_sample'] - row['start_sample']:
                raise ValueError('Clip sample count differs from manifest')
            if (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) != (1, 2, rate):
                raise ValueError('Clip format differs from manifest')
    if sha256(source) != source_hash:
        raise ValueError('Original source changed during segmentation')
    with (output / 'manifest.jsonl').open('w', encoding='utf-8') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    lengths = sorted(row['duration_s'] for row in rows)
    summary = {'source': str(source), 'source_sha256': source_hash, 'source_unchanged': True,
               'source_duration_s': duration, 'clips': len(rows),
               'retained_duration_s': sum(lengths), 'detected_silence_s': sum(b - a for a, b in spans),
               'min_clip_s': min(lengths), 'median_clip_s': lengths[len(lengths)//2], 'max_clip_s': max(lengths),
               'flagged_clips': sum(bool(row['review_flags']) for row in rows),
               'settings': {'threshold_db': threshold, 'minimum_pause_s': pause,
                            'target_s': 9, 'soft_maximum_s': 18, 'mandatory_split_gap_s': 1.2,
                            'leading_padding_s': .18, 'trailing_padding_s': .25},
               'detection_method': detection['method'],
               'output_format': '48000 Hz mono PCM16 WAV; no gain, denoise or time/pitch processing',
               'status': 'pause_based_first_pass', 'training_ready': False,
               'limitations': ['Energy-based boundaries are not semantic sentence recognition.',
                               'Transcription, speaker checking and boundary listening review remain pending.',
                               'Overlong spans without detected pauses are retained and flagged, never forcibly cut.']}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    decoded.unlink()
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--scan-log', type=Path)
    parser.add_argument('--silence-json', type=Path)
    parser.add_argument('--prefix', default='xiamu')
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.out, scan_log=args.scan_log, silence_json=args.silence_json, clip_prefix=args.prefix), ensure_ascii=True, indent=2))

"""Local, resumable VAD/ASR content audit. Never deletes or changes source audio."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import zlib

REPO = Path(__file__).resolve().parents[2]
if (REPO / 'var/tooling/asr').is_dir():
    sys.path.insert(0, str(REPO / 'var/tooling/asr'))


def classify(text, average_logprob=None, compression_ratio=0.):
    reasons = []
    if not re.search(r'[\u3400-\u9fffA-Za-z0-9]', text):
        reasons.append('no_recognized_words')
    if text and average_logprob is not None and average_logprob < -1.:
        reasons.append('low_asr_confidence_review')
    if compression_ratio > 2.4:
        reasons.append('repetitive_asr_result_review')
    if any(s in text for s in ('字幕由', '字幕提供', '字幕制作', '请不吝点赞', '订阅频道', '感谢观看', '谢谢观看')):
        reasons.append('possible_non_reading_boilerplate_review')
    return reasons


def run(dataset, model_dir, batch_size=4, limit=None, engine='whisper'):
    import numpy as np
    import faster_whisper
    from faster_whisper import WhisperModel, BatchedInferencePipeline
    from faster_whisper.audio import pad_or_trim
    from faster_whisper.tokenizer import Tokenizer
    from faster_whisper.vad import get_speech_timestamps, VadOptions

    # Batched encoder API is used below; keep its tested dependency explicit.
    if faster_whisper.__version__ != '1.2.1':
        raise RuntimeError('This adapter is verified with faster-whisper==1.2.1')
    root = Path(dataset).resolve()
    model_dir = Path(model_dir).resolve()
    if engine == 'whisper' and not (model_dir / 'model.bin').is_file():
        raise FileNotFoundError('Download the small CTranslate2 ASR model before this offline audit')
    rows = [json.loads(s) for s in (root / 'manifest.jsonl').read_text(encoding='utf-8').splitlines()]
    if limit:
        rows = rows[:limit]
    if engine == 'sensevoice':
        rows.sort(key=lambda row: row['duration_s'])
    out = root / 'asr-audit'
    out.mkdir(exist_ok=True)
    output = out / 'transcriptions.jsonl'
    done = {}
    if output.exists():
        done = {v['id']: v for v in map(json.loads, output.read_text(encoding='utf-8').splitlines())}
    print(f'Loading local CPU int8 ASR ({engine}); original audio will not be modified', flush=True)
    if engine == 'sensevoice':
        sys.path.insert(0, str(REPO / 'var/tooling/sensevoice'))
        import sherpa_onnx
        model = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(model_dir / 'model.int8.onnx'), tokens=str(model_dir / 'tokens.txt'),
            num_threads=4, language='zh', use_itn=True, provider='cpu')
    else:
        model = WhisperModel(str(model_dir), device='cpu', compute_type='int8', cpu_threads=8, num_workers=1)
        pipeline = BatchedInferencePipeline(model)
        tokenizer = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, task='transcribe', language='zh')
        _, info = model.transcribe(np.zeros(16000, dtype=np.float32), language='zh', beam_size=1, best_of=1,
                                  temperature=0., condition_on_previous_text=False, without_timestamps=True)
        options = replace(info.transcription_options, without_timestamps=True)
    vad = VadOptions(threshold=.3, min_silence_duration_ms=300, speech_pad_ms=200)
    started = time.monotonic()
    pending = []

    def record(row, text, logprob=None, no_speech_prob=None, extra=None):
        encoded = text.encode('utf-8')
        compression = len(encoded) / len(zlib.compress(encoded)) if encoded else 0.
        reasons = classify(text, logprob, compression)
        if row['duration_s'] < 1:
            reasons = ['subsecond_fragment']
        value = {'id': row['id'], 'audio': row['audio'], 'duration_s': row['duration_s'],
                 'text': text, 'avg_logprob': logprob, 'no_speech_prob': no_speech_prob,
                 'compression_ratio': compression, 'review_reasons': reasons,
                 'candidate_action': 'quarantine' if reasons else 'keep_for_text_review',
                 'transcription_status': 'automatic_unverified', 'training_ready': False,
                 **(extra or {})}
        with output.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(value, ensure_ascii=False) + '\n')
        done[row['id']] = value

    def flush():
        if not pending:
            return
        if engine == 'sensevoice':
            streams = []
            for _, waveform in pending:
                stream = model.create_stream()
                stream.accept_waveform(16000, waveform)
                streams.append(stream)
            model.decode_streams(streams)
            for (row, _), stream in zip(pending, streams):
                raw_text = stream.result.text
                text = re.sub(r'<\|[^|]*\|>', '', raw_text).strip()
                record(row, text, extra={'recognizer': 'SenseVoice-int8/sherpa-onnx/CPU',
                                        'raw_recognition': raw_text, 'confidence_available': False,
                                        'asr_audio_preprocessing': 'VAD compaction for recognition only; stored WAV untouched'})
            pending.clear()
            print(json.dumps({'done': len(done), 'total': len(rows),
                              'quarantine': sum(r['candidate_action'] == 'quarantine' for r in done.values()),
                              'elapsed_s': round(time.monotonic() - started, 1)}), flush=True)
            return
        features = np.stack([pad_or_trim(model.feature_extractor(wave)[..., :-1]) for _, wave in pending])
        _, results = pipeline.generate_segment_batched(features, tokenizer, options)
        if len(results) != len(pending):
            raise RuntimeError('ASR batch cardinality mismatch; do not assign texts to wrong clips')
        for (row, _), result in zip(pending, results):
            text = tokenizer.decode(result['tokens']).strip()
            if result['no_speech_prob'] > .6 and result['avg_logprob'] < -1:
                text = ''
            record(row, text, result['avg_logprob'], result['no_speech_prob'],
                   {'recognizer': 'small/CPU-int8/batched-without-timestamps',
                    'asr_audio_preprocessing': 'VAD compaction for recognition only; stored WAV untouched'})
        pending.clear()
        print(json.dumps({'done': len(done), 'total': len(rows),
                          'quarantine': sum(r['candidate_action'] == 'quarantine' for r in done.values()),
                          'elapsed_s': round(time.monotonic() - started, 1)}), flush=True)

    for row in rows:
        if row['id'] in done:
            continue
        path = (root / row['audio']).resolve()
        if not path.is_relative_to(root / 'clips'):
            raise ValueError('Audio path escapes dataset clips')
        if row['duration_s'] < 1:
            record(row, '', extra={'skipped_asr': 'under one second'})
            continue
        raw = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-i', str(path),
                              '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', 'pipe:1'],
                             capture_output=True, check=True).stdout
        original = np.frombuffer(raw, dtype='<f4').copy()
        chunks = get_speech_timestamps(original, vad)
        if not chunks:
            record(row, '', extra={'vad_detected_speech': False})
            continue
        waveform = np.concatenate([original[c['start']:c['end']] for c in chunks])
        if engine == 'whisper' and len(waveform) > 29 * 16000:
            flush()
            segments, _ = model.transcribe(original, language='zh', beam_size=1, best_of=1, temperature=0.,
                                          condition_on_previous_text=False, vad_filter=True,
                                          vad_parameters={'threshold': .3, 'min_silence_duration_ms': 300,
                                                          'speech_pad_ms': 200})
            segments = list(segments)
            record(row, ''.join(s.text for s in segments).strip(),
                   min((s.avg_logprob for s in segments), default=0.),
                   max((s.no_speech_prob for s in segments), default=0.),
                   {'recognizer': 'small/CPU-int8/serial-long-clip-no-truncation'})
            continue
        pending.append((row, waveform))
        if len(pending) >= batch_size:
            flush()
    flush()
    summary = {'checked': len(rows), 'completed': sum(r['id'] in done for r in rows),
               'quarantine': sum(done[r['id']]['candidate_action'] == 'quarantine' for r in rows),
               'reasons': {reason: sum(reason in done[r['id']]['review_reasons'] for r in rows)
                           for reason in sorted({reason for r in rows for reason in done[r['id']]['review_reasons']})},
               'engine': engine, 'faster_whisper_version': faster_whisper.__version__, 'model': str(model_dir),
               'elapsed_s': time.monotonic() - started, 'training_ready': False}
    (out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary), flush=True)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--model', type=Path, default=REPO / 'var/models/faster-whisper-small')
    parser.add_argument('--batch-size', type=int, choices=range(1, 9), default=4)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--engine', choices=['whisper', 'sensevoice'], default='whisper')
    args = parser.parse_args()
    run(args.dataset, args.model, args.batch_size, args.limit, args.engine)

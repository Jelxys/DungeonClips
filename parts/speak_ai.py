"""The AI voices themselves. This runs in a process of its own, so a voice can never slow down or break the rest, and the graphics card is free again when it ends.

It gets one line of JSON at a time and answers with one line. When its input ends, it ends too. It only uses what's on this PC.
"""
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.abspath(sys.argv[1])
sys.path[:] = [LIB] + [p for p in sys.path if p and 'site-packages' not in p.lower() and os.path.abspath(p) != HERE]   # its own programs, and not the ones of DungeonClips
os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', TOKENIZERS_PARALLELISM='false', PYTHONWARNINGS='ignore')
out = os.fdopen(os.dup(1), 'w', encoding='utf-8')   # what the programs print themselves goes to the log, so it can't get in between
os.dup2(2, 1)


def answer(**k):
    out.write(json.dumps(k) + '\n')
    out.flush()


class Nothing:
    """In the place of sox. Only the older 25 Hz voices use it, and we don't have those."""
    def __init__(self, *a, **k):
        pass


def ready():
    import types
    m = types.ModuleType('sox')
    m.Transformer = Nothing
    sys.modules.setdefault('sox', m)
    global torch, Voice
    import torch
    from qwen_tts import Qwen3TTSModel as Voice


have = {'at': '', 'model': None, 'who': {}}


def model(at):
    """One at a time is in the memory of the graphics card."""
    if have['at'] == at:
        return have['model']
    have.update(at='', model=None, who={})
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        half = torch.cuda.is_bf16_supported()
        how = {'device_map': 'cuda:0', 'dtype': torch.bfloat16 if half else torch.float32}   # older cards make noise with the other half format
    else:
        torch.set_num_threads(max(2, (os.cpu_count() or 4) // 2))
        how = {'device_map': 'cpu', 'dtype': torch.float32}
    try:
        m = Voice.from_pretrained(at, attn_implementation='sdpa', **how)
    except (ValueError, TypeError, ImportError):
        m = Voice.from_pretrained(at, **how)
    have.update(at=at, model=m)
    return m


def say(q):
    import numpy as np
    import soundfile
    t0, m = time.time(), model(q['model'])
    t1, lang = time.time(), q.get('lang') or None
    most = int((len(q['text']) / 7 + 5) * 12.5)   # it's 12.5 steps for every second. Now and then a voice doesn't know when to stop
    for n in range(3):
        torch.manual_seed(q['seed'] + n * 7919)
        if q['kind'] == 'copy':
            key = f"{q['sample']}|{os.path.getmtime(q['sample'])}|{q['words']}"
            if key not in have['who']:
                have['who'] = {key: m.create_voice_clone_prompt(ref_audio=q['sample'], ref_text=q['words'] or None, x_vector_only_mode=not q['words'])}
            wavs, rate = m.generate_voice_clone(text=q['text'], language=lang, voice_clone_prompt=have['who'][key], max_new_tokens=most)
        elif q['kind'] == 'words':
            wavs, rate = m.generate_voice_design(text=q['text'], instruct=q['desc'], language=lang, max_new_tokens=most)
        else:
            wavs, rate = m.generate_custom_voice(text=q['text'], speaker=q['speaker'], instruct=q.get('mood') or None, language=lang, max_new_tokens=most)
        a = np.nan_to_num(np.asarray(wavs[0], dtype=np.float32)).reshape(-1)
        long = len(a) / rate
        if long < most / 12.5 - .3 and len(a) > rate * .15 and np.abs(a).max() > .01:   # it stopped by itself, and there's something to hear
            break
    soundfile.write(q['out'], np.clip(a, -1, 1), rate, subtype='PCM_16')
    return {'secs': round(long, 2), 'load': round(t1 - t0, 1), 'took': round(time.time() - t1, 1), 'tries': n + 1}


def main():
    try:
        ready()
        answer(ok=1, torch=torch.__version__, card=torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')
    except Exception as e:
        import traceback
        traceback.print_exc()
        return answer(err=f'{type(e).__name__}: {e}'[:400])
    for row in sys.stdin:
        if not row.strip():
            continue
        try:
            with torch.inference_mode():
                answer(ok=1, **say(json.loads(row)))
        except Exception as e:
            import traceback
            traceback.print_exc()
            full = 'out of memory' in str(e).lower()
            if full:
                have.update(at='', model=None, who={})
                torch.cuda.empty_cache()
            answer(err=f'{type(e).__name__}: {e}'[:400], full=full)


if __name__ == '__main__':
    main()

"""The same frozen expansion prompt and runtime protocol used by the Gen08 trials."""
import hashlib
from experiments.vfse_v2_ga.generator import expand_topic_scene
from .core import load_vfse_v2_expansion_prompt


def expand_scene(transport, prompt, preference='', enabled=True):
    if not enabled:
        return None
    config = {'generation': {'expansion_mode': 'vfse_v2_expand', 'thinking': 'enabled',
                            'expansion_temperature': .7, 'expansion_max_tokens': 4096}}
    result = expand_topic_scene(transport, config,
        {'id': 'submission', 'topic': prompt, 'requirements': preference},
        cache_variant='submission-shared-gen08-expansion')
    if not result:
        raise ValueError('Gen08 扩写未完成，请重试或关闭扩写引擎。')
    result['prompt_sha256'] = hashlib.sha256(load_vfse_v2_expansion_prompt().encode()).hexdigest()
    result['prompt_source'] = 'experiments/vfse_v2_ga/optimal_expansion_prompt.txt'
    result['mode'] = 'vfse_v2_expand'
    return result

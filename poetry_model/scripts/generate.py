#!/usr/bin/env python3
"""Local Qwen3.5-9B text inference; no external API, no training."""
import argparse,json,time,os
os.environ.setdefault("HF_HUB_OFFLINE","1")
os.environ.setdefault("TRANSFORMERS_OFFLINE","1")
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser()
 p.add_argument('--prompt');p.add_argument('--prompt-file',type=Path)
 p.add_argument('--output',type=Path)
 p.add_argument('--precision',choices=['4bit','bf16'],default='4bit')
 p.add_argument('--max-new-tokens',type=int,default=512)
 p.add_argument('--seed',type=int,default=42)
 p.add_argument('--temperature',type=float,default=0.7)
 p.add_argument('--thinking',action='store_true')
 a=p.parse_args();text=a.prompt_file.read_text(encoding='utf-8') if a.prompt_file else a.prompt
 if not text:p.error('Supply --prompt or --prompt-file')
 import torch,transformers
 from transformers import AutoTokenizer,AutoModelForImageTextToText,BitsAndBytesConfig,set_seed
 if not torch.cuda.is_available():raise RuntimeError('CUDA unavailable')
 torch.set_num_threads(8)
 free,total=torch.cuda.mem_get_info();need=(14 if a.precision=='4bit' else 23)*1024**3
 if free<need:raise RuntimeError(f'Insufficient free GPU memory ({free/1024**3:.1f} GiB); wait for other tasks. No process will be killed.')
 model_path=ROOT/'models/Qwen3.5-9B'
 assert (ROOT/'work/download-verified.json').exists(),'Model download/hash verification incomplete'
 set_seed(a.seed);torch.cuda.reset_peak_memory_stats();start=time.monotonic()
 kwargs={'device_map':{'':'cuda:0'},'dtype':torch.bfloat16,'local_files_only':True,'attn_implementation':'sdpa','use_kernels':False}
 if a.precision=='4bit':kwargs['quantization_config']=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.bfloat16)
 tok=AutoTokenizer.from_pretrained(model_path,local_files_only=True)
 model=AutoModelForImageTextToText.from_pretrained(model_path,**kwargs).eval()
 loaded=time.monotonic()
 messages=[{'role':'user','content':text}]
 inputs=tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=a.thinking,return_tensors='pt',return_dict=True).to('cuda:0')
 with torch.inference_mode():
  result=model.generate(**inputs,max_new_tokens=a.max_new_tokens,do_sample=True,temperature=a.temperature,top_p=0.8,top_k=20,pad_token_id=tok.pad_token_id or tok.eos_token_id)
 gen=result[0,inputs['input_ids'].shape[-1]:];answer=tok.decode(gen,skip_special_tokens=True)
 elapsed=time.monotonic()-loaded
 report={'model':'Qwen/Qwen3.5-9B','precision':a.precision,'thinking':a.thinking,'prompt':text,'response':answer,'seed':a.seed,'load_seconds':loaded-start,'generation_seconds':elapsed,'generated_tokens':len(gen),'tokens_per_second':len(gen)/elapsed,'peak_allocated_gib':torch.cuda.max_memory_allocated()/1024**3,'torch':torch.__version__,'transformers':transformers.__version__,'ended_with_eos':int(gen[-1]) in ([model.generation_config.eos_token_id] if isinstance(model.generation_config.eos_token_id,int) else model.generation_config.eos_token_id or []) if len(gen) else False}
 if a.output:a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(answer,flush=True)
 print(json.dumps({k:v for k,v in report.items() if k not in ['prompt','response']},ensure_ascii=False),flush=True)
if __name__=='__main__':main()

"""Worker-only tensor-wise PEFT check against the native merge on every trained linear layer."""
from hashlib import sha256
import json
from pathlib import Path
import os
import struct
import time
import torch
from peft.tuners.lora.layer import Linear
from safetensors.torch import load_file
from acquire import write


def main():
    torch.set_num_threads(min(6,os.cpu_count() or 1));start=time.monotonic();base=Path('weights/base/model.safetensors');adapter=Path('weights/adapter');ad=load_file(str(adapter/'adapter_model.safetensors'));ac=json.loads((adapter/'adapter_config.json').read_bytes());receipts=[]
    with base.open('rb') as f:
        sz=struct.unpack('<Q',f.read(8))[0];layout=json.loads(f.read(sz));offset=8+sz
        for a in sorted(k for k in ad if k.endswith('.lora_A.weight')):
            n=a.removeprefix('base_model.model.').replace('.lora_A.weight','.weight');b=a.replace('.lora_A.weight','.lora_B.weight');spec=layout[n];lo,hi=spec['data_offsets'];f.seek(offset+lo);buf=bytearray(hi-lo);assert f.readinto(buf)==len(buf);t=torch.frombuffer(buf,dtype=torch.bfloat16).view(spec['shape']);layer=torch.nn.Linear(t.size(1),t.size(0),bias=False,device='meta',dtype=t.dtype);layer.weight=torch.nn.Parameter(t.clone(),requires_grad=False)
            lora=Linear(layer,'default',r=ac['r'],lora_alpha=ac['lora_alpha'],lora_dropout=0.,init_lora_weights=False);lora.lora_A['default'].weight=torch.nn.Parameter(ad[a].float(),requires_grad=False);lora.lora_B['default'].weight=torch.nn.Parameter(ad[b].float(),requires_grad=False)
            lora.merge();delta=ad[b].float()@ad[a].float();delta.mul_(ac['lora_alpha']/ac['r']);t.add_(delta);assert torch.equal(t,lora.base_layer.weight);digest=sha256(memoryview(t.view(torch.uint16).numpy()).cast('B')).hexdigest();receipts.append(dict(name=n,bytes=len(buf),native_bf16_sha256=digest));del t,layer,lora,buf,delta
    assert len(receipts)*2==len(ad);write('weight-audit.json',dict(layers=receipts,total_merged_bytes=sum(x['bytes'] for x in receipts),seconds=time.monotonic()-start));print('equal PEFT/BF16 tensors',len(receipts),flush=True)

if __name__=='__main__':main()

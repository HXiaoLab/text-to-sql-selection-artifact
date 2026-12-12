"""Archived float32 candidate-score replay. First occurrence breaks ties."""
from collections import defaultdict

import math
import struct

def f32(x):return struct.unpack('<f',struct.pack('<f',x))[0]
def ulp32(z):
    a=abs(f32(z))
    bits=struct.unpack('<I',struct.pack('<f',a))[0]
    return struct.unpack('<f',struct.pack('<I',bits+1))[0]-a

def shared(texts,answers,priors,keys,score,goal,order='prior'):
    bykey=defaultdict(list)
    for i,k in enumerate(keys):bykey[k].append(i)
    observed={};charges=[];klass=answers if goal=='G' else texts
    indices=list(range(len(keys)))
    if order=='prior':indices.sort(key=lambda i:-priors[i])
    while True:
        incumbent=max(observed,key=lambda i:(observed[i],-i)) if observed else None
        floor=(observed[incumbent],-incumbent) if observed else (-math.inf,-len(keys))
        viable=[] if incumbent is None else [incumbent]
        for c,members in bykey.items():
            if members[0] in observed:continue
            prior_top=max(priors[j] for j in members)
            # A later, lower-prior slot cannot beat an earlier >= prior slot with
            # identical log verifier value, even under float32 rounding and first tie.
            earlier=-math.inf
            eps=2*ulp32(max(abs(floor[0]),abs(prior_top))) if observed else math.inf
            for j in members:
                if priors[j]>earlier and prior_top-priors[j]<=eps and (priors[j],-j)>floor:
                    viable.append(j)
                earlier=max(earlier,priors[j])
        assert viable
        output=min(viable)
        if all(klass[j]==klass[output] for j in viable):return output,charges
        j=next(i for i in indices if i not in observed)
        val=score(j);charges.append(j)
        for m in bykey[keys[j]]:observed[m]=f32(priors[m]+val)

"""Linux physical service schedules for the original 100-question panel."""
from collections import defaultdict
from itertools import permutations
import math
import random
import statistics
from time import perf_counter_ns as clock, sleep

from batch_service import render, solve, state_label, pk
from inputs import verify_tokens, write_json
from native_helpers import collect, unordered_limit
from policy import State, capture, cert_key, guard, serial, sha
from scoring import shared, f32

WIDTHS = (1, 2, 4, 8, 16)


def indices_by_text(texts):
    slots=defaultdict(list)
    for i,text in enumerate(texts):
        slots[text].append(i)
    return slots


def distribution(values):
    v = sorted(values)
    def percentile(p):
        i = (len(v)-1)*p
        lo = int(i)
        return v[lo] + (v[math.ceil(i)]-v[lo])*(i-lo)
    return dict(mean=statistics.mean(v), p50=percentile(.5), p95=percentile(.95), p99=percentile(.99))


def exhaustive(m, scorer, width, source_order=False):
    values = {}
    order = list(dict.fromkeys(m["tokens"])) if source_order else m["order"]
    for start in range(0, len(order), width):
        chunk = order[start:start+width]
        values.update(zip(chunk, scorer.score(chunk)[0], strict=True))
    scores = [values[key] for key in m["tokens"]]
    winner = max(range(len(scores)), key=lambda j:(f32(m["priors"][j]+scores[j]), -j))
    return winner, scores


def prove(q, m, selected, target, arm, certs):
    literal = m["texts"][selected] == m["texts"][target]
    faithful = literal if arm in ("R","PR","Full") else (
        state_label(q["db"], m["texts"][selected], certs) == state_label(q["db"], m["texts"][target], certs)
    )
    if not faithful:
        raise ValueError(f"Exhaustive agreement failed for question {q['id']} arm {arm}")
    return literal


def reference(qs, conns, model, widths, sigs, out):
    metas, certs, refs = {}, {}, {}
    journal=model.journal
    for q in qs:
        qid, db = q["id"], q["db"]
        m = metas[qid] = render(q, model)
        verify_tokens(q, m["tokens"], sigs)
        state=journal.get("reference_certs",qid)
        if state is None:
            state=[]
            for t,slots in indices_by_text(m["texts"]).items():
                if (db,t) not in certs:
                    state.append([slots[0],capture(t,conns[db])[0]])
            journal.add("reference_certs",qid,state)
        for i,v in state:
            certs[db,m["texts"][i]]=v
        for b in widths:
            record = journal.get("reference",[qid,b])
            if record is not None:
                refs[qid,b]=record["winner"],record["scores"]
                continue
            winner, scores = refs[qid,b] = exhaustive(m, model, b)
            journal.add("reference",[qid,b],dict(id=qid, db=db, B=b, winner=winner, scores=scores, priors=m["priors"],
                         order=[m["groups"][k][0] for k in m["order"]],
                         tokens=[pk(k) for k in m["tokens"]], literals=[sha(t.encode()) for t in m["texts"]],
                         labels=[sha(serial(state_label(db,t,certs))) for t in m["texts"]]))
    journal.export("reference","reference.jsonl")
    return metas, certs, refs


def prepaid(qs, conns, model, sigs, out, smoke):
    import re
    # The original collector uses decoded SQLite TEXT + repr for row equality.
    volatile = re.compile(r"""\b(?:current_(?:date|time|timestamp)|random(?:blob)?)\b|['"]now['"]""", re.I)
    matrices = {}
    elapsed = defaultdict(list)
    paid = defaultdict(int)
    setup_start = clock()
    for q in qs:
        start = clock()
        m = render(q, model)
        verify_tokens(q,m["tokens"],sigs)
        rendered = clock()
        conn = conns[q["db"]]
        raw_factory = conn.text_factory
        conn.text_factory = lambda b:b.decode("utf8","replace")
        try:
            results = {t:collect(t,conn) for t in dict.fromkeys(m["texts"])}
        finally:
            conn.text_factory = raw_factory
        labels = [("result",results[t]["ord"]) if results[t]["status"]=="ok" and not
                  (volatile.search(t) or unordered_limit(t)) else ("literal",t) for t in m["texts"]]
        matrices[q["id"]] = m, labels, rendered-start, clock()-rendered
    setup_ns = clock()-setup_start
    journal=model.journal
    for rank,q in enumerate(qs):
        qid=q["id"]
        m, labels, render_ns, sql_ns = matrices[qid]
        ref=journal.get("prepaid_reference",qid)
        if ref is None:
            start = clock()
            target, scores = exhaustive(m,model,1,source_order=True)
            journal.add("prepaid_reference",qid,dict(id=qid,db=q["db"],winner=target,scores=scores,priors=m["priors"],
                       labels=[sha(serial(label)) for label in labels],tokens=[pk(k) for k in m["tokens"]],
                       literals=[sha(t.encode()) for t in m["texts"]],elapsed_ns=clock()-start,
                       render_ns=render_ns,sql_setup_ns=sql_ns))
        else:
            target,scores=ref["winner"],ref["scores"]
        order=list(permutations(("Full","G","R")))[rank%6]
        schedule=order+order[::-1]
        for position,arm in enumerate(schedule):
            old=journal.get("prepaid",[qid,position])
            if old is not None:
                elapsed[arm].append(old["elapsed_ns"]/1e6)
                paid[arm]+=old["paid"]
                continue
            model.torch.cuda.synchronize(0)
            start=clock()
            priors=[f32(x) for x in m["priors"]]
            token_keys=[tuple(ids) for ids in m["tokens"]]
            trace, logps, forward_ns=[],[],[]
            def buy(j):
                t=clock()
                score=model.one(m["tokens"][j])
                forward_ns.append(clock()-t)
                trace.append(j)
                logps.append(score)
                return score
            if arm=="Full":
                cache={}
                for i,k in enumerate(m["tokens"]):
                    if k not in cache:
                        cache[k]=buy(i)
                selected=max(range(len(m["tokens"])),key=lambda j:(f32(m["priors"][j]+cache[m["tokens"][j]]),-j))
            else:
                selected,_=shared(m["texts"],labels,priors,token_keys,buy,arm)
            sql = m["texts"][selected]
            model.torch.cuda.synchronize(0)
            span=clock()-start
            exact=sql==m["texts"][target]
            assert exact or arm=="G" and labels[selected]==labels[target]
            assert logps==[scores[j] for j in trace]
            elapsed[arm].append(span/1e6)
            paid[arm]+=len(trace)
            journal.add("prepaid",[qid,position],dict(id=qid,db=q["db"],position=position,rep=position//3,arm=arm,
                           selected=selected,target=target,exact=exact,elapsed_ns=span,paid=len(trace),
                           inputs=trace,scores=logps,forward_ns=forward_ns,literal=sha(sql.encode())))
    journal.export("prepaid_reference","reference.jsonl")
    journal.export("prepaid","services.jsonl")
    return dict(setup_ns=setup_ns,services=sum(map(len,elapsed.values())),
                per_arm={k:dict(latency_ms=distribution(v),purchases=paid[k]) for k,v in elapsed.items()})


def serve(q, b, arm, store, conns, model):
    def get(k):
        v,w=capture(k[1],conns[k[0]])
        return v,w["executed"]
    start=clock()
    m=render(q,model)
    rendered=clock()
    r=solve(q,m,b,arm,store,get,model.score)
    end=clock()
    return m,r,end-start,rendered-start


def batch(qs, conns, model, sigs, out, smoke):
    widths=(1,4) if smoke else WIDTHS
    reps=1 if smoke else 2
    metas,certs,refs=reference(qs,conns,model,widths,sigs,out)
    arms=("PG","PR","R","S","U")
    cells=defaultdict(list)
    journal=model.journal
    for rep in range(reps):
        layouts=[(b,a) for i,b in enumerate(widths) for a in arms[i:]+arms[:i]]
        for b,arm in layouts if rep==0 else reversed(layouts):
            store=dict(certs) if arm in ("PG","PR") else {}
            for q in qs:
                key=[rep,b,arm,q["id"]]
                old=journal.get("batch",key)
                if old is not None:
                    cells[b,arm].append(old["elapsed_ns"]/1e6)
                    for slot,certificate in old["added"]:
                        store[q["db"],q["programs"][slot]["code"]]=certificate
                    continue
                before=set(store) if arm in ("S","U") else set()
                prev=dict(store) if arm=="S" else {}
                m,r,span,prompt_ns=serve(q,b,arm,store,conns,model)
                target,scores=refs[q["id"],b]
                same=prove(q,m,r["slot"],target,arm,certs)
                for block in r["batches"]:
                    assert block["scores"]==[scores[j] for j in block["inputs"]]
                # Replay here uses already charged native scores to audit overshoot only.
                tape=dict(zip(m["tokens"],scores,strict=True))
                def replay(keys):
                    return [tape[k] for k in keys],0,0,0
                def acquired(key):
                    return certs[key],int(guard(key[1]) is None)
                virtual=prev if arm=="S" else dict(certs) if arm in ("PG","U") else {}
                audited=solve(q,m,b,arm,dict(virtual),acquired,replay,True)
                sequential=solve(q,m,1,arm,dict(virtual),acquired,replay)
                assert [z["inputs"] for z in audited["batches"]]==[z["inputs"] for z in r["batches"]]
                cnt=sum(len(z["inputs"]) for z in r["batches"])
                earliest=len(sequential["batches"])
                cells[b,arm].append(span/1e6)
                added=[[slots[0],store[q["db"],text]] for text,slots in indices_by_text(m["texts"]).items()
                       if arm in ("S","U") and (q["db"],text) in store and (q["db"],text) not in before]
                journal.add("batch",key,dict(**r,added=added,id=q["id"],db=q["db"],B=b,arm=arm,rep=rep,ref=target,exact=same,
                            paid=cnt,elapsed_ns=span,prompt_ns=prompt_ns,earliest_sequential=earliest,
                            overshoot=cnt-earliest,terminal_overshoot=sum(z["tail"] for z in audited["batches"]),
                            forward_ns=sum(z["forward_ns"] for z in r["batches"]),
                            wait_ns=sum(z["wait_ns"] for z in r["batches"])))
            print(f"batch pass {rep+1}/{reps} width {b} arm {arm}",flush=True)
    flat=[k for q in qs for k in metas[q["id"]]["order"]]
    for rep in range(reps):
        for b in widths if rep==0 else reversed(widths):
            for i in range(0,len(flat),b):
                group=flat[i:i+b]
                key=[rep,b,i]
                if journal.get("saturation",key) is not None:
                    continue
                _,span,_,pad=model.score(group)
                journal.add("saturation",key,dict(rep=rep,B=b,n=len(group),elapsed_ns=span,pad_tokens=pad))
    journal.export("batch","services.jsonl")
    journal.export("saturation","saturation.jsonl")
    return dict(services=sum(map(len,cells.values())),saturation_keys=len(flat),
                cells=[dict(B=b,arm=a,latency_ms=distribution(v)) for (b,a),v in cells.items()])

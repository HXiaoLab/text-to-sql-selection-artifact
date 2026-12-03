"""Restore the author-supplied external documents to the first archived projection."""
import json
from omni import BASE, HERE, PRED, QUEST, RUNTIME
from prepare import digest, save
from zip_source import archive


def main():
    old = [json.loads(s) for s in (BASE/'inputs.jsonl').read_text().splitlines()]
    with archive('data',RUNTIME) as z:
        rows=json.loads(z.read(QUEST))
    with archive('pred',RUNTIME) as z:
        pred=json.loads(z.read(PRED))
    documents=[]
    for item in old:
        i=item['index']; row=rows[i]
        assert item['db']==row['db_id'] and item['native_id']==row['instance_id'] and item['question']==row['question']
        assert item['sqls']==pred[i]['pred_sqls']
        evidence=row['external_knowledge']
        assert isinstance(evidence,str) and evidence in pred[i]['input_seq']
        item['evidence']=evidence
        documents.append(dict(qid=item['qid'],chars=len(evidence),sha=digest(evidence)))
    save(BASE/'inputs-v2.jsonl',old)
    save(HERE/'omni-evidence.jsonl',documents)
    print('nonempty attachments',sum(x['chars']>0 for x in documents),'input SHA',digest((BASE/'inputs-v2.jsonl').read_bytes()))


if __name__=='__main__':
    main()

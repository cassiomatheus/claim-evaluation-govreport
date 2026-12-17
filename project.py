import argparse, json, hashlib, re, urllib.request, os
from pathlib import Path
from collections import Counter
ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
RESULTS = ROOT / 'results'

def read(path):
    return [json.loads(x) for x in Path(path).read_text(encoding='utf8').splitlines() if x.strip()]

def write(path, rows):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows), encoding='utf8'); tmp.replace(path)

def key(r): return r['document_id'], int(r['sentence_id'])

def records():
    return {(r['document_id'], i): {'document_id':r['document_id'], 'sentence_id':i, 'sentence':s, 'summary':r['summary']} for r in read(DATA/'govreport_records.jsonl') for i,s in enumerate(r['sentences'])}

def ask(task, payload, model):
    prompt = (
        ROOT / "prompts" / f"{task}.txt"
    ).read_text(encoding="utf8")

    body = {
    "model": model,
    "stream": False,
    "think": False,
    "format": "json",
    "messages": [
        {
            "role": "system",
            "content": prompt
        },
        {
            "role": "user",
            "content": json.dumps(
                payload,
                ensure_ascii=False
            )
        }
    ],
    "options": {
        "temperature": 0,
        "seed": 42,
        "num_ctx": 8192,
        "num_predict": 4096
    }
}


    url = (
        os.getenv(
            "OLLAMA_URL",
            "http://localhost:11434"
        ).rstrip("/") + "/api/chat"
    )

    log_path = RESULTS / "inference_debug.jsonl"
    log_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    last_error = None

    for attempt in range(2):

        response = {}
        raw = ""

        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode(),
                headers={
                    "Content-Type": "application/json"
                }
            )

            with urllib.request.urlopen(
                req, timeout=300
            ) as resp:
                response = json.load(resp)

            raw = response.get(
                "message", {}
            ).get("content", "").strip()

            if not raw:
                raise ValueError(
                    "Empty model response"
                )

            # Remove Markdown fences, if present
            raw = re.sub(
                r"^```(?:json)?\s*",
                "",
                raw,
                flags=re.IGNORECASE
            )

            raw = re.sub(
                r"\s*```$",
                "",
                raw
            ).strip()

            parsed = json.loads(raw)

            if not isinstance(parsed, dict):
                raise ValueError(
                    "Expected a JSON object"
                )

            return parsed

        except Exception as exc:
            last_error = exc

            log = {
                "task": task,
                "model": model,
                "document_id": payload.get(
                    "document_id"
                ),
                "sentence_id": payload.get(
                    "sentence_id"
                ),
                "attempt": attempt + 1,
                "error": str(exc),
                "raw_content": raw,
                "response": response
            }

            with log_path.open(
                "a", encoding="utf8"
            ) as f:
                f.write(
                    json.dumps(
                        log,
                        ensure_ascii=False
                    ) + "\n"
                )

            print(
                f"[WARNING] {task} "
                f"attempt {attempt + 1}: {exc}",
                flush=True
            )

            body["options"]["seed"] = 43

    raise ValueError(
        f"Inference failed: {last_error}"
    )

def build(model, limit=None):
    out=[]
    for r in list(records().values())[:limit]:
        try:
            v=ask('elements',r,model); elements=v['elements']; assert isinstance(elements,list) and elements
            for i,e in enumerate(elements):
                assert e['verifiability'] in ('VERIFIABLE','UNVERIFIABLE')
                assert isinstance(e['text'],str) and e['text'].strip()
                assert isinstance(e['checkable_text'],str) and (e['verifiability']!='VERIFIABLE' or e['checkable_text'].strip())
                assert isinstance(e['source_spans'],list) and e['source_spans'] and all(isinstance(s,str) and s.strip() and s in r['sentence'] for s in e['source_spans'])
                e['id']=f'e{i}'
            status=v['status']; assert status in ('silver_candidate','needs_review')
            out.append({**r,'elements':elements,'status':status,'builder_model':model})
        except Exception as exc: out.append({**r,'elements':[],'status':'ERROR','error':str(exc),'builder_model':model})
        write(DATA/'reference_elements.jsonl',out)
        print(key(r),out[-1]['status'],flush=True)

def judgments(task,payload,model,ids,labels):
    if not ids: return []
    try:
        rows=ask(task,payload,model)['judgments']; assert isinstance(rows,list)
        assert len(rows)==len(ids) and {r['id'] for r in rows}==set(ids)
        for r in rows:
            assert r['label'] in labels and isinstance(r['reason'],str)
            if task=='coverage':
                assert isinstance(r['claim_ids'],list) and set(r['claim_ids']) <= {c['id'] for c in payload['claims']}
                assert r['label'] not in ('EXPLICIT','IMPLICIT') or r['claim_ids']
        return rows
    except Exception as exc: return [{'id':i,'label':'INCONCLUSIVE','reason':str(exc)} for i in ids]

def evaluate_one(r,e,p,model):
    claims=[{'id':f'c{i}','text':t} for i,t in enumerate(dict.fromkeys(p['claims']))]
    payload={**r,'claims':claims}; elements=e['elements']
    cov=judgments('coverage',{**payload,'elements':elements},model,[x['id'] for x in elements],{'EXPLICIT','IMPLICIT','NOT_COVERED','INCONCLUSIVE'}) if claims else [{'id':x['id'],'label':'NOT_COVERED','reason':'No extracted claims','claim_ids':[]} for x in elements]
    types={x['id']:x['verifiability'] for x in elements}
    for x in cov: x['verifiability']=types[x['id']]
    return {**r,'reference_status':e['status'],'prediction_status':p.get('status','ok'),'claims':claims,'coverage':cov,'entailment':judgments('entailment',payload,model,[c['id'] for c in claims],{'ENTAILED','NOT_ENTAILED','INCONCLUSIVE'}),'context':judgments('context',payload,model,[c['id'] for c in claims],{'SELF_CONTAINED','DEPENDENT','INCONCLUSIVE'}),'judge_model':model}

def metrics(rows):
    c=Counter(); f=Counter(); d=Counter()
    for r in rows:
        f.update(x['label'] for x in r['entailment']); d.update(x['label'] for x in r['context'])
        for x in r['coverage']:
            v=x['verifiability']=='VERIFIABLE'; l=x['label']
            c['INCONCLUSIVE_V' if v else 'INCONCLUSIVE_U']+=int(l=='INCONCLUSIVE')
            if l!='INCONCLUSIVE': c['TP' if v and l!='NOT_COVERED' else 'FN' if v else 'FP' if l=='EXPLICIT' else 'TN']+=1
    def rate(a,b): return a/b if b else None
    return {'sentences':len(rows),'empty_predictions':sum(not r['claims'] for r in rows),'fidelity':rate(f['ENTAILED'],f.total()),'coverage_verifiable':rate(c['TP'],c['TP']+c['FN']+c['INCONCLUSIVE_V']),'context_diagnostic':rate(d['SELF_CONTAINED'],d.total()),'coverage_precision_decided':rate(c['TP'],c['TP']+c['FP']),'coverage_counts':dict(c),'entailment_counts':dict(f),'context_counts':dict(d)}

def evaluate(model, limit=None):
    refs=read(DATA/'reference_elements.jsonl'); preds={key(x):x for x in read(DATA/'extracted_claims.jsonl')}; rs=records(); out=[]
    for e in refs[:limit]:
        k=key(e)
        if e['status']=='ERROR': continue
        if model==e['builder_model']: raise ValueError('Use a different judge model from builder for this experiment.')
        if k not in preds: raise ValueError(f'Missing prediction {k}')
        out.append(evaluate_one(rs[k],e,preds[k],model)); write(RESULTS/'judgments.jsonl',out); print(k,flush=True)
    report={'all':metrics(out),'core':metrics([r for r in out if r['reference_status']=='silver_candidate']),'reference_errors':sum(e['status']=='ERROR' for e in refs[:limit])}
    (RESULTS/'metrics.json').write_text(json.dumps(report,indent=2)); print(json.dumps(report,indent=2))

def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['build','evaluate']); p.add_argument('--model',required=True); p.add_argument('--limit',type=int); a=p.parse_args(); globals()[a.command](a.model,a.limit)
if __name__=='__main__': main()

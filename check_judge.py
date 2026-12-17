import argparse,json
from project import ROOT,RESULTS,read,evaluate_one,write
p=argparse.ArgumentParser(); p.add_argument('--model',required=True); a=p.parse_args(); rows=[]
for c in read(ROOT/'tests/controlled_cases.jsonl'):
    r={'sentence':c['sentence'],'summary':c.get('summary',c['sentence'])}
    e={'status':'controlled','elements':[{'id':f'e{i}','text':t,'checkable_text':t,'verifiability':'VERIFIABLE'} for i,t in enumerate(c['elements'])]}
    v=evaluate_one(r,e,{'claims':c['claims']},a.model)
    checks={}
    for field in ['entailment','coverage','context']:
        order={x['id']:x['label'] for x in v[field]}; prefix='e' if field=='coverage' else 'c'; actual=[order[f'{prefix}{i}'] for i in range(len(order))]
        if field=='coverage': actual=['COVERED' if x in ('EXPLICIT','IMPLICIT') else x for x in actual]
        checks[field]={'expected':c['expected_'+field],'actual':actual,'pass':actual==c['expected_'+field]}
    rows.append({'id':c['id'],'checks':checks,'judgments':v}); print(c['id'],{k:x['pass'] for k,x in checks.items()})
write(RESULTS/'controlled_judge.jsonl',rows)
print('Passed checks:',sum(x['pass'] for r in rows for x in r['checks'].values()),'/',3*len(rows))

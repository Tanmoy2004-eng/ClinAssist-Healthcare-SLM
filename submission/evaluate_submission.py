import csv, sys, pathlib, json
sys.path.insert(0,str(pathlib.Path.cwd()))
from clinassist.pipeline import explain
root=pathlib.Path(__file__).resolve().parent
rows=list(csv.DictReader((root/'test_set_100.csv').open(encoding='utf-8-sig')))
a=b=c=d=0
for i,r in enumerate(rows):
    rr=explain(r['input'])['results']; x=rr[0] if rr else {}
    exp=next((v['meaning'] for v in x.get('detected_abbreviations',[]) if v['short_form'].lower()==r['target_abbreviation'].lower() and not v.get('ambiguous')), '')
    if i<70: a+=exp.casefold()==r['expected_expansion'].casefold(); c+=x.get('simple_english')==r['expected_english']
    elif i<80: b+=exp.casefold()==r['expected_expansion'].casefold()
    else: d+=x.get('needs_human_review') is True
print(json.dumps(dict(dosing_exact=f'{a}/70',context_exact=f'{b}/10',rewrite_exact=f'{c}/70',review_flag=f'{d}/20'),indent=2))

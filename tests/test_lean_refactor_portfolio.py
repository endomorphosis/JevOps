"""The portfolio schedule is frozen before scoring and never claims a global winner."""
import json
from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import lean_refactor_portfolio as m
import validate_lean_refactor_portfolio as v

STATEMENT='theorem demo (n : Nat) : n + 0 = n'


def _sample(arm, source, order, outcome, heartbeats):
    report={'outcome':outcome,'raw_heartbeats':heartbeats,'heartbeats':heartbeats//1000,
            'type_preserved':outcome=='VERIFIED','target_absent_before':True,'axioms':[],'reference_axioms':[]}
    return {'arm':arm,'source':source,'branch_order':order,'repetition':0,'carried_verification':False,
            'receipt':{'outcome':outcome,'observations_json':json.dumps({'report':report})}}


def _schedule():
    return [{'arm':'original','source':'original-src'},{'arm':'incumbent','source':'incumbent-src'},
            {'arm':'simp','source':'simp-src'},{'arm':'extract','source':'extract-src'}]


def _samples(heartbeats):
    rows=[]
    for arm,source in ((item['arm'],item['source']) for item in _schedule()):
        for order in m.ORDERS:
            rows.append(_sample(arm,source,order,'VERIFIED',heartbeats[arm][order]))
    return rows


def test_live_dependencies_freeze_before_any_native_call():
    frozen=m.freeze_manifest(ROOT)
    assert frozen['global_shortest_claim'] is False and frozen['official_score'] is None
    assert frozen['denominator']==15 and len(frozen['unavailable_theorems'])==14
    assert frozen['entered_theorems']==[m.TARGET]
    assert [item['arm'] for item in frozen['schedule']]==['original','incumbent','simp','extract']
    assert frozen['coupled']['scheduled'] is False
    assert len({item['source_sha256'] for item in frozen['schedule']})==4


def test_shorter_tokens_without_lower_heartbeats_are_not_strict_dual(monkeypatch):
    monkeypatch.setattr(m.arena,'reference_tokens',lambda source, statement: {'original-src':222,'incumbent-src':174,
                         'simp-src':172,'extract-src':223}[source])
    monkeypatch.setattr(m.arena,'source_hash',lambda source: source)
    beats={'original':{'reference-first':100,'candidate-first':90},
           'incumbent':{'reference-first':120,'candidate-first':110},
           'simp':{'reference-first':110,'candidate-first':70},
           'extract':{'reference-first':50,'candidate-first':40}}
    scored=m.score_comparison(STATEMENT,_schedule(),_samples(beats))
    assert scored['shortest_verified_frontier']=={'arm':'simp','tokens':172,
            'scope':'freshly confirmed arms on '+m.TARGET,'global_shortest_claim':False}
    assert scored['strict_dual_arms']==[]
    assert scored['official_score'] is None and scored['global_shortest_claim'] is False
    assert 'extract' not in scored['shortest_verified_frontier']['arm']


def test_strict_dual_requires_both_orders_and_fewer_tokens(monkeypatch):
    monkeypatch.setattr(m.arena,'reference_tokens',lambda source, statement: {'original-src':222,'incumbent-src':174,
                         'simp-src':172,'extract-src':223}[source])
    monkeypatch.setattr(m.arena,'source_hash',lambda source: source)
    beats={'original':{'reference-first':100,'candidate-first':100},
           'incumbent':{'reference-first':90,'candidate-first':90},
           'simp':{'reference-first':80,'candidate-first':70},
           'extract':{'reference-first':50,'candidate-first':40}}
    scored=m.score_comparison(STATEMENT,_schedule(),_samples(beats))
    assert scored['strict_dual_arms']==['incumbent','simp']
    assert scored['order_noise']['simp']==10


def test_rejected_extract_stays_a_failed_arm_and_not_the_frontier(monkeypatch):
    monkeypatch.setattr(m.arena,'reference_tokens',lambda source, statement: {'original-src':222,'incumbent-src':174,
                         'simp-src':172,'extract-src':223}[source])
    monkeypatch.setattr(m.arena,'source_hash',lambda source: source)
    samples=_samples({arm:{order:10 for order in m.ORDERS} for arm in ('original','incumbent','simp','extract')})
    for sample in samples:
        if sample['arm']=='extract':
            sample['receipt']['outcome']='REJECTED'
            body=json.loads(sample['receipt']['observations_json'])
            body['report']['outcome']='REJECTED'
            sample['receipt']['observations_json']=json.dumps(body)
    scored=m.score_comparison(STATEMENT,_schedule(),samples)
    assert scored['failed_arms']==['extract'] and scored['control_verified'] is True
    assert scored['shortest_verified_frontier']['arm']=='simp'


def test_timeout_is_unjudged_and_does_not_select_a_frontier(monkeypatch):
    monkeypatch.setattr(m.arena,'reference_tokens',lambda source, statement: 10)
    monkeypatch.setattr(m.arena,'source_hash',lambda source: source)
    samples=_samples({arm:{order:10 for order in m.ORDERS} for arm in ('original','incumbent','simp','extract')})
    samples[-1]['receipt']['outcome']='TIMEOUT'
    body=json.loads(samples[-1]['receipt']['observations_json'])
    body['report']['outcome']='TIMEOUT'
    samples[-1]['receipt']['observations_json']=json.dumps(body)
    scored=m.score_comparison(STATEMENT,_schedule(),samples)
    assert scored['unjudged_arms']==['extract'] and scored['shortest_verified_frontier'] is None


@pytest.mark.parametrize('status',['CONFIRMATION_TIMEOUT','RESOURCE_WAIT','RUNNING','BLOCKED_CONTROL'])
def test_unjudged_portfolio_waits_instead_of_completing(status):
    with pytest.raises(v.c.GateWait,match='unjudged native result: '+status):
        v.validate(ROOT,{'status':status})


def test_global_or_official_claim_cannot_complete():
    with pytest.raises(ValueError,match='portfolio claim'):
        v.validate(ROOT,{'schema':m.SCHEMA,'status':'COMPARED','target':m.TARGET,'global_shortest_claim':True,
                         'official_score':None,'official_score_arm':None,'model_calls':0,'training_executed':False,
                         'promoted':False,**m.c.AUTH})
    with pytest.raises(ValueError,match='portfolio claim'):
        v.validate(ROOT,{'schema':m.SCHEMA,'status':'COMPARED','target':m.TARGET,'global_shortest_claim':False,
                         'official_score':1,'official_score_arm':'simp','model_calls':0,'training_executed':False,
                         'promoted':False,**m.c.AUTH})

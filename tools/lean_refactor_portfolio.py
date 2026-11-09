#!/usr/bin/env python3
"""Fresh confirmation of winners already frozen by JLR-018 through JLR-021.

The schedule is fixed from those result bytes before any native call. Original
and incumbent controls are measured again. Fourteen warmup theorems have no
frozen winner and stay in the denominator as unavailable. A shorter verified
arm is only the frontier among the arms this run confirms. Official score and
a global-shortest claim stay unset.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tools')]
import lean_refactor_execution_v2 as c
from lean_refactor_metric_audit import resource_snapshot
from jevops import arena,arena_lean
from jevops.lean import VersionPin
from jevops.seals import Fingerprinter

SEED='papers/completion/lean_refactor_arena/evidence/prefix-reference-strata-2026-09-25/solver-0.json'
TARGET='CallElimCorrect.extractedOldExprInVars'
SCHEMA='jevops.lean-refactor.fixed-winner-portfolio.v1'
ORDERS=('reference-first','candidate-first')
DEPS=('JLR-018','JLR-019','JLR-020','JLR-021')
WALL_SECONDS=780
MAX_NATIVE=16
PARTIAL=c.RUNTIME+'/JLR-022.partial.json'
CONTRACT={'action':'fixed_winner_portfolio','timeout':900,
          'argv':['tools/lean_refactor_portfolio.py','--produce'],
          'outputs':[c.RUNTIME+'/JLR-022.result.json',PARTIAL]}


def _documents(root):
    return {tid:c.read(root/c.RUNTIME/(tid+'.result.json')) for tid in DEPS}


def _blobs(value, found):
    if isinstance(value, dict):
        blob=value.get('observations_json')
        if isinstance(blob, str):
            found.add(blob)
        for item in value.values():
            _blobs(item, found)
    elif isinstance(value, list):
        for item in value:
            _blobs(item, found)


def dependency_observations(docs):
    found=set()
    for doc in docs.values():
        _blobs(doc, found)
    return found


def freeze_manifest(root):
    """Read the sealed dependency results and name every arm before native work."""
    docs=_documents(root)
    record=next(r for r in c.module(root,'lean_refactor_project_readiness.py').records() if r['name']==TARGET)
    pins=[VersionPin(tag,commit) for version in record['version_info'] for tag,commit in version.items()]
    c.require(len(pins)==1,'portfolio confirmation uses the target complete pin set')
    pin=pins[0].to_dict()
    metric,simp,coupled,extract=docs['JLR-018'],docs['JLR-019'],docs['JLR-020'],docs['JLR-021']
    c.require(metric.get('schema')=='jevops.lean-refactor.metric-audit.v1' and metric.get('official_score') is None,
              'metric census is not the sealed audit')
    rows=metric.get('token_rows')
    c.require(type(rows) is list and len(rows)==15 and len({row.get('name') for row in rows})==15,
              'whole-corpus denominator is the fifteen warmup theorems')
    c.require(TARGET in {row['name'] for row in rows},'confirmed target missing from the corpus denominator')
    c.require(simp.get('status')=='CONFIRMED' and simp.get('target')==TARGET and simp.get('pin')==pin
              and simp.get('official_score') is None,'simp winner is not a frozen confirmed arm')
    c.require(extract.get('status')=='CONFIRMED_EXTRACTION' and extract.get('target')==TARGET
              and extract.get('official_score') is None,'extract winner is not a frozen confirmed arm')
    extract_pins=extract.get('pins')
    c.require(type(extract_pins) is list and len(extract_pins)==1 and extract_pins[0]==pin,
              'extract confirmation pin differs')
    winner=extract.get('winner')
    c.require(type(winner) is dict and isinstance(winner.get('source'), str) and winner['source'],
              'extract winner source missing')
    seed=c.read(root/SEED)
    c.require(simp.get('incumbent')==seed.get('source') and simp.get('original_fallback')==record['src'],
              'incumbent or original control drifted')
    c.require(arena.intake_error(record['src'], record['statement']) is None
              and arena.intake_error(simp['incumbent'], record['statement']) is None
              and arena.intake_error(simp['winner'], record['statement']) is None
              and arena.intake_error(winner['source'], record['statement']) is None,
              'frozen arm changes the theorem envelope')
    schedule=[
        {'arm':'original','source':record['src']},
        {'arm':'incumbent','source':simp['incumbent']},
        {'arm':'simp','source':simp['winner']},
        {'arm':'extract','source':winner['source']},
    ]
    corpus=[]
    for row in rows:
        name=row['name']
        if name==TARGET:
            corpus.append({'name':name,'disposition':'entered'})
        else:
            corpus.append({'name':name,'disposition':'unavailable',
                           'reason':'no frozen winner in the completed dependency results'})
    return {'schema':'jevops.lean-refactor.fixed-winner-freeze.v1','target':TARGET,'pin':pin,
            'dependencies':{tid:c.sha(root/c.RUNTIME/(tid+'.result.json')) for tid in DEPS},
            'corpus':corpus,'denominator':15,'entered_theorems':[TARGET],
            'unavailable_theorems':[row['name'] for row in corpus if row['disposition']=='unavailable'],
            'schedule':[{'arm':item['arm'],'source':item['source'],
                         'source_sha256':arena.source_hash(item['source'])} for item in schedule],
            'coupled':{'arm':'coupled','scheduled':False,'status':coupled.get('status'),
                       'schema':coupled.get('schema'),
                       'reason':'qualification envelope is not a single source in this confirmation budget'},
            'orders':list(ORDERS),'global_shortest_claim':False,'official_score':None}


def score_comparison(statement, schedule, samples):
    """Score only the fresh samples. Callers reject a schedule chosen after the scores."""
    c.require(len(samples)==len(schedule)*len(ORDERS),'confirmation schedule incomplete')
    expected={item['arm']:item['source'] for item in schedule}
    seen={}
    for sample in samples:
        arm,order=sample['arm'],sample['branch_order']
        c.require(arm in expected and order in ORDERS and (arm,order) not in seen,'confirmation slot differs')
        c.require(sample['source']==expected[arm],'source changed after freeze')
        receipt=sample['receipt']
        observed=json.loads(receipt['observations_json'])['report']
        raw=observed['raw_heartbeats']
        c.require(type(raw) is int and not isinstance(raw, bool) and raw>=0,'native heartbeat missing')
        seen[(arm,order)]={'outcome':receipt['outcome'],'raw_heartbeats':raw,
                           'tokens':arena.reference_tokens(sample['source'], statement)}
    arms={}
    failed=[]
    unjudged=[]
    for item in schedule:
        arm=item['arm']
        orders={}
        verified=True
        for order in ORDERS:
            slot=seen[(arm,order)]
            orders[order]=slot
            if slot['outcome']=='VERIFIED':
                continue
            verified=False
            if slot['outcome']=='REJECTED':
                failed.append(arm)
            else:
                unjudged.append(arm)
        arms[arm]={'source_sha256':arena.source_hash(item['source']),
                   'tokens':arena.reference_tokens(item['source'], statement),
                   'orders':orders,'verified':verified}
    controls=all(arms[name]['verified'] for name in ('original','incumbent'))
    verified_arms=[arm for arm,row in arms.items() if row['verified']]
    frontier=None
    if controls and verified_arms and not unjudged:
        winner=min(verified_arms, key=lambda arm: (arms[arm]['tokens'], arm))
        frontier={'arm':winner,'tokens':arms[winner]['tokens'],
                  'scope':'freshly confirmed arms on '+TARGET,'global_shortest_claim':False}
    strict=[]
    if controls and not unjudged:
        original=arms['original']
        for arm,row in arms.items():
            if arm=='original' or not row['verified'] or not row['tokens']<original['tokens']:
                continue
            if all(row['orders'][order]['raw_heartbeats']<original['orders'][order]['raw_heartbeats']
                   for order in ORDERS):
                strict.append(arm)
    return {'arms':arms,'failed_arms':sorted(set(failed)),'unjudged_arms':sorted(set(unjudged)),
            'control_verified':controls,'shortest_verified_frontier':frontier,
            'strict_dual_arms':sorted(strict),
            'order_noise':{arm:abs(row['orders']['reference-first']['raw_heartbeats']
                                   -row['orders']['candidate-first']['raw_heartbeats'])
                           for arm,row in arms.items()},
            'global_shortest_claim':False,'official_score':None,'official_score_arm':None}


def _persist(root, report):
    report['wall_seconds']=time.monotonic()-report['_started']
    c.save(root/PARTIAL, {key:value for key,value in report.items() if key!='_started'})


def produce(root=ROOT):
    started=time.monotonic()
    resources=resource_snapshot(root)
    c.require(not c.held(root),'operator hold')
    report={'schema':SCHEMA,'status':'RUNNING','target':TARGET,'global_shortest_claim':False,
            'official_score':None,'official_score_arm':None,'model_calls':0,'training_executed':False,
            'promoted':False,'max_native_processes':MAX_NATIVE,'native_processes':0,
            'resources_before':resources,'confirmation':[],'_started':started,**c.AUTH}
    if not resources['eligible']:
        report['status']='RESOURCE_WAIT'
        _persist(root, report)
        return {key:value for key,value in report.items() if key!='_started'}
    frozen=freeze_manifest(root)
    report['freeze']=frozen
    report['pin']=frozen['pin']
    _persist(root, report)
    record=next(r for r in c.module(root,'lean_refactor_project_readiness.py').records() if r['name']==TARGET)
    pin=VersionPin(frozen['pin']['lean_tag'], frozen['pin']['git_commit'])
    ready=c.read(root/c.RUNTIME/'JLR-016.result.json')
    prior=c.read(root/c.RUNTIME/'JLR-017.result.json')
    c.require(any(r['name']==TARGET and r['lean_tag']==pin.lean_tag and r['git_commit']==pin.git_commit
                  and r['status']=='VERIFIED' for r in prior['rows']),'fresh native original baseline required')
    project=next(p for p in prior['projects'] if (p['repository'],p['lean_tag'],p['git_commit'])==
                 (record['url'],pin.lean_tag,pin.git_commit))
    binding=arena_lean.project_binding(record,pin,project,Path(ready['elan_home']))
    reader=Fingerprinter()
    guards={order:arena_lean.NativeLeanVerifier({pin:binding},max_processes=MAX_NATIVE,timeout=60,
            branch_order=order,fingerprinter=reader) for order in ORDERS}
    prior_observations=dependency_observations(_documents(root))

    def measure(arm, source, order):
        c.require(not c.held(root) and resource_snapshot(root)['eligible'],'CPU resource or operator gate')
        if time.monotonic()-started>=WALL_SECONDS or report['native_processes']>=MAX_NATIVE:
            return None
        guard=guards[order]
        context=guard.context(record)
        receipt=guard(arena.VerificationRequest(context,source,pin))
        sample={'arm':arm,'source':source,'branch_order':order,'repetition':0,'carried_verification':False,
                'context':asdict(context),'receipt':asdict(receipt)}
        report['native_processes']=sum(item.processes for item in guards.values())
        c.require(sample['receipt']['observations_json'] not in prior_observations,
                  'confirmation reused a dependency observation')
        return sample

    samples=[]
    for item in frozen['schedule']:
        for order in ORDERS:
            sample=measure(item['arm'], item['source'], order)
            if sample is None:
                report['status']='CONFIRMATION_TIMEOUT'
                report['confirmation']=samples
                _persist(root, report)
                return {key:value for key,value in report.items() if key!='_started'}
            samples.append(sample)
            report['confirmation']=list(samples)
            _persist(root, report)
    scored=score_comparison(record['statement'], frozen['schedule'], samples)
    report.update(scored)
    if scored['unjudged_arms']:
        report['status']='CONFIRMATION_TIMEOUT'
    elif not scored['control_verified']:
        report['status']='BLOCKED_CONTROL'
    else:
        report['status']='COMPARED'
    _persist(root, report)
    return {key:value for key,value in report.items() if key!='_started'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--produce',action='store_true',required=True)
    parser.parse_args()
    print(json.dumps(produce(),sort_keys=True,allow_nan=False))
    return 0

if __name__=='__main__':raise SystemExit(main())

"""Independent check of a fresh fixed-winner portfolio confirmation.

A copied dependency observation is not a new confirmation. A shorter arm is
not a global or official winner. Unjudged native calls stay waits.
"""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import lean_refactor_execution_v2 as c

_UNJUDGED={'CONFIRMATION_TIMEOUT','RESOURCE_WAIT','RUNNING','BLOCKED_CONTROL','BLOCKED_BASELINE'}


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


def validate(root, data):
    from jevops import arena,arena_lean
    from jevops.arena import ArenaContext,VerificationRequest
    from jevops.lean import VersionPin
    from jevops.proof_trust import STANDARD_AXIOMS
    from jevops.seals import Fingerprinter
    m=c.module(root,'lean_refactor_portfolio.py')
    status=data.get('status')
    if status in _UNJUDGED:
        raise c.GateWait('unjudged native result: '+status)
    c.require(data.get('schema')==m.SCHEMA and status=='COMPARED' and data.get('target')==m.TARGET,
              'portfolio comparison is not complete')
    c.require(data.get('global_shortest_claim') is False and data.get('official_score') is None
              and data.get('official_score_arm') is None and data.get('model_calls')==0
              and data.get('training_executed') is False and data.get('promoted') is False
              and all(data.get(key) is False for key in c.AUTH),
              'portfolio claim or authority differs')
    c.require(data.get('max_native_processes')==m.MAX_NATIVE and 0<data.get('wall_seconds',0)<=900,
              'portfolio wall or process budget differs')
    frozen=m.freeze_manifest(root)
    c.require(data.get('freeze')==frozen,'winners were not frozen from the current dependency bytes')
    c.require(frozen['denominator']==15 and len(frozen['unavailable_theorems'])==14
              and frozen['entered_theorems']==[m.TARGET] and frozen['coupled']['scheduled'] is False,
              'whole-corpus denominator changed')
    records=c.module(root,'lean_refactor_project_readiness.py').records()
    record=next(r for r in records if r['name']==m.TARGET)
    pins=[VersionPin(tag,commit) for version in record['version_info'] for tag,commit in version.items()]
    c.require(len(pins)==1 and data.get('pin')==pins[0].to_dict()==frozen['pin'],'complete target pin set required')
    pin=pins[0]
    ready=c.read(root/c.RUNTIME/'JLR-016.result.json')
    prior=c.read(root/c.RUNTIME/'JLR-017.result.json')
    project=next(p for p in prior['projects'] if (p['repository'],p['lean_tag'],p['git_commit'])==
                 (record['url'],pin.lean_tag,pin.git_commit))
    binding=arena_lean.project_binding(record,pin,project,Path(ready['elan_home']))
    reader=Fingerprinter(strict=True)
    guards={order:arena_lean.NativeLeanVerifier({pin:binding},max_processes=0,timeout=60,
            branch_order=order,fingerprinter=reader) for order in m.ORDERS}
    seen=set()
    for doc in m._documents(root).values():
        _blobs(doc, seen)
    schedule={item['arm']:item['source'] for item in frozen['schedule']}
    c.require(len(data.get('confirmation') or [])==len(schedule)*len(m.ORDERS),'fresh confirmation schedule missing')
    for sample in data['confirmation']:
        arm,order,source=sample.get('arm'),sample.get('branch_order'),sample.get('source')
        c.require(schedule.get(arm)==source and order in m.ORDERS and sample.get('carried_verification') is False
                  and sample.get('repetition')==0,'confirmation changed the frozen arm')
        context=sample['context']
        c.require(context['reference_source']==record['src'] and context['statement']==record['statement']
                  and arena.intake_error(source,record['statement']) is None,'source envelope changed')
        ctx=ArenaContext(**{**context,'versions':tuple(VersionPin(**p) for p in context['versions']),
            'dependency_digests':tuple(context['dependency_digests']),
            'allowed_axioms':tuple(context['allowed_axioms'])})
        request=VerificationRequest(ctx,source,pin)
        guards[order].validate_request(request)
        receipt=sample['receipt']
        observed=json.loads(receipt['observations_json'])
        report=observed['report']
        c.require(receipt['observations_json'] not in seen,'confirmation reused a dependency observation')
        seen.add(receipt['observations_json'])
        c.require(receipt['request_id']==request.request_id and receipt['candidate_sha256']==arena.source_hash(source)
                  and receipt['target']==record['name'] and receipt['outcome']==report['outcome'],
                  'native candidate identity changed')
        c.require(observed['driver_sha256']==arena.source_hash(arena_lean.DRIVER.read_text())
                  and observed['measurement']==arena_lean.METHOD and observed['branch_order']==order
                  and observed['dependency_digest']==ctx.dependency_digests[0]
                  and observed['lean_version']==pin.lean_tag.removeprefix('v'),
                  'candidate native observation changed')
        if receipt['outcome']=='VERIFIED':
            c.require(receipt['type_preserved'] is True and receipt['exit_code']==0 and report['type_preserved'] is True
                      and report['target_absent_before'] is True,'verified candidate check failed')
            c.require(set(report['axioms'])<=set(report['reference_axioms'])<=set(STANDARD_AXIOMS),
                      'candidate axiom growth')
        elif receipt['outcome']!='REJECTED':
            raise c.GateWait('unjudged native result: '+str(receipt['outcome']))
        raw=report['raw_heartbeats']
        c.require(type(raw) is int and not isinstance(raw, bool) and raw>=0
                  and report['heartbeats']==raw//1000,'candidate heartbeat units')
    scored=m.score_comparison(record['statement'], frozen['schedule'], data['confirmation'])
    c.require(scored['control_verified'] is True and not scored['unjudged_arms']
              and data['arms']==scored['arms'] and data['failed_arms']==scored['failed_arms']
              and data['shortest_verified_frontier']==scored['shortest_verified_frontier']
              and data['strict_dual_arms']==scored['strict_dual_arms']
              and data['order_noise']==scored['order_noise']
              and data['shortest_verified_frontier']['global_shortest_claim'] is False,
              'portfolio score does not match the fresh samples')
    c.require(8<=data['native_processes']<=m.MAX_NATIVE,'fresh native process count differs')
    c.require(c.read(root/m.PARTIAL)==data,'durable observations differ')
    frontier=data['shortest_verified_frontier']
    return {'denominator':15,'unavailable_theorems':14,'entered_theorems':1,
            'confirmed_processes':data['native_processes'],'failed_arms':data['failed_arms'],
            'frontier_arm':frontier['arm'],'frontier_tokens':frontier['tokens'],
            'strict_dual_arms':data['strict_dual_arms'],'official_score':None,
            'global_shortest_claim':False,'model_calls':0,**c.AUTH}

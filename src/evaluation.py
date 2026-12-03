"""Read-only, provenance-preserving evaluation of historical and instrumented runs."""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone

from src.analysis import percentile

KEY_FIELDS = ('run_id', 'model_id', 'case_id', 'repeat_id')
REQUIRED = KEY_FIELDS + ('execution_mode', 'experimental_group', 'oracle_correct')
SENSITIVE = re.compile(r'(api[_-]?key|authorization|secret|access[_-]?token)', re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def safe(value):
    """Strip credentials even from error messages and effective configuration snapshots."""
    if isinstance(value, dict):
        return {k: '[REDACTED]' if SENSITIVE.search(k) else safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [safe(v) for v in value]
    if isinstance(value, str):
        for k, v in os.environ.items():
            if SENSITIVE.search(k) and len(v) >= 8:
                value = value.replace(v, '[REDACTED]')
        value = re.sub(r'\b(?:gsk_|sk-)[A-Za-z0-9_-]{8,}', '[REDACTED]', value)
        value = re.sub(r'(?i)Bearer\s+[^\s"\',}]+', 'Bearer [REDACTED]', value)
        return value
    return value


def load_config(path):
    """JSON is a YAML 1.2 subset; shipped .yaml configs require no extra dependency."""
    raw = Path(path).read_text(encoding='utf-8')
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError as exc:
            raise ValueError('Use JSON-compatible YAML, or install PyYAML for other YAML syntax.') from exc
        return yaml.safe_load(raw)


def number(v):
    return v if type(v) in (int, float) and math.isfinite(v) and v >= 0 else None


def ratio(n, d):
    return n / d if d else None


def iso_time(v):
    try:
        d = datetime.fromisoformat(v)
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (TypeError, ValueError):
        return None


def describe(values, prefix):
    observed = [float(v) for v in values if number(v) is not None]
    return {prefix + '_n': len(observed), prefix + '_missing': len(values) - len(observed),
            prefix + '_mean': statistics.mean(observed) if observed else None,
            prefix + '_median': statistics.median(observed) if observed else None,
            prefix + '_p95': percentile(observed, 95) if observed else None,
            prefix + '_max': max(observed) if observed else None}


def read_inputs(root, config):
    cases_path = root / config['case_file']
    cases_bytes = cases_path.read_bytes()
    cases = json.loads(cases_bytes)
    if isinstance(cases, dict):
        cases = cases['cases']
    by_case = {c['case_id']: c for c in cases}
    case_manifest_path = root / config['case_manifest']
    case_manifest = json.loads(case_manifest_path.read_text())
    if digest(cases_bytes) != case_manifest['sha256']:
        raise ValueError('Evaluation dataset differs from frozen manifest')
    conditions = []
    for campaign in config['campaigns']:
        for relative in campaign['configs']:
            cfg = load_config(root / relative)
            profiles = cfg['models']
            if campaign.get('model_override'):
                profiles = [dict(campaign['model_override'])]
            run_id = campaign['run_id_template'].format(base_run_id=cfg['run_id'])
            for profile in profiles:
                conditions.append({'run_id': run_id, 'model_id': profile['model'],
                                   'group': cfg['experimental_group'], 'mode': cfg['execution_mode'],
                                   'prompt_version': cfg['prompt_version'], 'expected': len(cases)*config['repeats'],
                                   'configuration_source': relative})
    for relative in config.get('condition_manifests',[]):
        conditions.extend(load_config(root/relative)['expected_conditions'])
    return by_case, cases_bytes, case_manifest, conditions


def classification(path, record=None):
    name = path.name
    if record and (record.get('provider') == 'fake' or record.get('model_id') == 'fake'):
        return 'mock'
    if 'negative-controls' in name:
        return 'negative_control'
    if 'paper-eval-v1.jsonl' in name:
        return 'main'
    if 'smoke' in name:
        return 'smoke'
    if name.startswith(('hybrid-pilot', 'pilot-')) or 'full-rpm10-v1' in name or 'full-v1' in name:
        return 'pilot'
    return 'development_or_legacy'


def normalize(r, source, cases):
    case = cases.get(r.get('case_id'), {})
    output = r.get('executor_parsed')
    route = r.get('selected_route')
    if not isinstance(route, dict):
        plan = r.get('planner_parsed') or {}
        route = plan.get('route', plan if 'tool' in plan else {}) if isinstance(plan, dict) else {}
    calls = r.get('llm_calls')
    missing = {}
    def old_or_missing(field, default=None, reason='not_recorded_in_historical_schema'):
        val = r.get(field, default)
        if val is None:
            missing[field] = reason
        return val
    declared_roles = r.get('role_model_ids')
    item = {k: r.get(k) for k in KEY_FIELDS}
    item.update({
        'experiment_id': old_or_missing('experiment_id'),
        'group': r.get('experimental_group', r.get('group')),
        'mode': r.get('execution_mode'),
        'profile_id': r.get('profile_id') or r.get('model_id'),
        'function_id': case.get('oracle_case_id', r.get('oracle_case_id')),
        'variant_type': (case.get('contract') or {}).get('variant_type'),
        'attempt_id': old_or_missing('attempt_id'),
        'case_hash': old_or_missing('case_hash'),
        'prompt_version': old_or_missing('prompt_version'),
        'prompt_hash': old_or_missing('prompt_hash'),
        'code_revision': old_or_missing('code_revision'),
        'role_model_ids': declared_roles,
        'role_models_missing_reason': None if declared_roles else 'not_recorded; profile_label_is_not_actual_call_telemetry',
        'provider': old_or_missing('provider'),
        'effective_settings': old_or_missing('effective_settings'),
        'environment': r.get('environment', r.get('platform')),
        'raw_response_ref': dict(source),
        'parsed_result': output,
        'result_type': type(output.get('result')).__name__ if isinstance(output, dict) else None,
        'status': output.get('status') if isinstance(output, dict) else None,
        'oracle_expected': old_or_missing('oracle_expected'),
        'oracle_correct': r.get('oracle_correct') if type(r.get('oracle_correct')) is bool else None,
        'validator_decision': r.get('validator_decision'),
        'selected_function': route.get('tool'),
        'selected_arguments': r.get('selected_arguments'),
        'bound_arguments': route.get('arguments'),
        'selected_route': route.get('executor_type'),
        'actual_execution_model': r.get('actual_execution_model'),
        'failure_stage': r.get('failure_stage'),
        'error_type': r.get('error_type'),
        'error_message': safe(str(r.get('error_message', '')))[:500] or None,
        'retry_reason': old_or_missing('retry_reason'),
        'started_at': r.get('started_at'), 'ended_at': old_or_missing('ended_at'),
        'total_latency_ms': number(r.get('total_latency_ms')),
        'execution_latency_ms': number(r.get('execution_latency_ms')),
        'scoring_latency_ms': number(r.get('scoring_latency_ms')),
        'logical_llm_call_count': number(r.get('logical_llm_call_count')),
        'provider_request_count': number(r.get('provider_request_count')),
        'semantic_repair_calls': number(r.get('semantic_repair_calls')),
        'http_retries': number(r.get('http_retries')),
        'prompt_tokens': number(r.get('prompt_tokens')),
        'completion_tokens': number(r.get('completion_tokens')),
        'first_model_response_correct': r.get('first_model_response_correct'),
        'first_executor_response_correct': r.get('first_executor_response_correct'),
        'first_pipeline_correct': r.get('first_pipeline_correct'),
        'request_rejected': r.get('request_rejected'),
        'not_executed_due_to_provider_rejection': r.get('not_executed_due_to_provider_rejection'),
        'recorded_tool_correct': route.get('tool_selection_correct'),
        'recorded_route_correct': route.get('route_correct'),
        'sources': [source], 'missing_reason': missing,
    })
    if item['request_rejected'] is None and any(
            e.get('event')=='http_request_failed' and e.get('status')==400 and e.get('error_code')=='invalid_prompt'
            for call in r.get('response_trace',[]) for e in call.get('transport_events',[])):
        item['request_rejected']=True
    if not item['failure_stage'] and r.get('error_type'):
        trace = r.get('error_traceback', '')
        item['failure_stage'] = next((stage for marker, stage in [
            ('validator.py', 'validator'), ('bind_arguments', 'argument_binding'),
            ('planner.py', 'planner'), ('executor.py', 'executor')] if marker in trace), 'unknown')
    if calls:
        counts = [number((c.get('usage') or {}).get('_provider_request_count')) for c in calls]
        if item['http_retries'] is None and all(v is not None for v in counts):
            item['http_retries'] = sum(max(0, v-1) for v in counts)
        if item['semantic_repair_calls'] is None:
            item['semantic_repair_calls'] = sum(max(0, count-1) for count in Counter(c.get('role') for c in calls).values())
    for field in ('provider_latency_ms', 'rate_limit_wait_ms', 'retry_wait_ms'):
        values = [(c.get('usage') or {}).get('_'+field) for c in calls or []]
        item[field] = number(r.get(field))
        if item[field] is None:
            item[field] = sum(values) if values and all(number(v) is not None for v in values) else None
    for stage_name in ('planner','executor','validator','routing','argument_binding','tool_execution','scoring'):
        spans=[v.get('duration_ms') for v in r.get('stage_spans',[]) if v.get('stage')==stage_name]
        item['stage_'+stage_name+'_ms']=sum(spans) if spans and all(number(v) is not None for v in spans) else number(r.get(stage_name+'_latency_ms'))
    item['trace_logging_ms']=number(r.get('trace_logging_ms'))
    for field, val in list(item.items()):
        if val is None and field not in missing:
            missing[field] = 'not_recorded_or_not_applicable; not_imputed'
    item['_raw'] = r
    item['_source'] = source
    return item


def choose_attempts(records, issues):
    """Use append order in one file; cross-file order requires distinct timestamps."""
    groups = defaultdict(list)
    for r in records:
        basic = tuple(r.get(k) for k in ('run_id', 'model_id', 'case_id', 'repeat_id'))
        # Retain collision evidence rather than merging groups or role configurations.
        groups[basic].append(r)
    first, latest, extra, copies, conflicts = [], [], 0, 0, 0
    for basic, rows in sorted(groups.items(), key=lambda x: str(x[0])):
        identities = {(r['group'], r['mode'], r['profile_id'], canonical(r.get('role_model_ids')),r.get('dataset_id'),r.get('prompt_version')) for r in rows}
        if len(identities) > 1:
            issues.append(dict(rows[0]['_source'], issue='key_profile_collision', detail=str(basic)))
        subgroups = defaultdict(list)
        for r in rows:
            subgroups[(r['group'], r['mode'], r['profile_id'], canonical(r.get('role_model_ids')),r.get('dataset_id'),r.get('prompt_version'))].append(r)
        for subgroup in subgroups.values():
            unique = {}
            for r in subgroup:
                signature = digest(canonical(r['_raw']).encode())
                # Exact copies across files are not new attempts. Within-file copies are attempts.
                existing = unique.get(signature)
                if existing and existing['_source']['source_file'] != r['_source']['source_file']:
                    existing['sources'].extend(r['sources']); copies += 1
                    issues.append(dict(r['_source'], issue='cross_file_copy', detail=signature))
                else:
                    unique[signature + (':'+str(r['_source']) if existing else '')] = r
            values = list(unique.values())
            extra += len(values)-1
            files = {r['_source']['source_file'] for r in values}
            if len(files) == 1:
                ordered = sorted(values, key=lambda r: r['_source']['source_line'])
            else:
                times = [iso_time(r.get('started_at')) for r in values]
                if None in times or len(set(times)) != len(times):
                    conflicts += 1
                    for r in values:
                        issues.append(dict(r['_source'], issue='attempt_order_conflict', detail=str(basic)))
                    conflict = dict(values[0], oracle_correct=None, parsed_result=None, error_type=None,
                                    validator_decision=None, total_latency_ms=None, ordering_conflict=True)
                    conflict['sources'] = [src for r in values for src in r['sources']]
                    first.append(conflict); latest.append(conflict)
                    continue
                ordered = sorted(values, key=lambda r: iso_time(r['started_at']))
            first.append(ordered[0]); latest.append(ordered[-1])
            for r in ordered[1:]:
                issues.append(dict(r['_source'], issue='additional_saved_attempt', detail=str(basic)))
    return first, latest, {'additional_attempts': extra, 'cross_file_copies': copies, 'ordering_conflicts': conflicts}


def condition_key(r):
    # Different prompt versions and groups are never silently pooled.
    return r['run_id'], r['group'], r['profile_id'], r.get('prompt_version')


def condition_id(k):
    return digest(canonical(k).encode())[:16]


def result_signature(r):
    if r.get('error_type'):
        return canonical(['failure', r.get('failure_stage'), r['error_type']])
    output = r.get('parsed_result')
    if not isinstance(output, dict) or 'result' not in output:
        return canonical(['missing', r.get('ordering_conflict', False)])
    value = output['result']
    return canonical(['result', type(value).__name__, value, output.get('status')])


def metric_row(rows):
    n = len(rows)
    correct = sum(r['oracle_correct'] is True for r in rows)
    graded = sum(type(r['oracle_correct']) is bool for r in rows)
    # Known execution failures are wrong even if an old producer omitted oracle_correct.
    failures_ungraded = sum(r['oracle_correct'] is None and bool(r.get('error_type')) for r in rows)
    graded += failures_ungraded
    out = {'attempts': n, 'correct': correct, 'gradable': graded, 'ungradable': n-graded,
           'confirmed_correct_all_attempts': ratio(correct,n), 'accuracy_gradable': ratio(correct,graded),
           'execution_failures': sum(bool(r.get('error_type')) for r in rows),
           'provider_skipped_cases':sum(r.get('not_executed_due_to_provider_rejection') is True for r in rows),
           'provider_rejected_requests':sum(r.get('request_rejected') is True and r.get('not_executed_due_to_provider_rejection') is not True for r in rows),
           'execution_failures_excluding_provider_skips':sum(bool(r.get('error_type')) and r.get('not_executed_due_to_provider_rejection') is not True for r in rows),
           'provider_rejection_flags_observed':sum(type(r.get('request_rejected')) is bool for r in rows),
           'provider_skip_flags_observed':sum(type(r.get('not_executed_due_to_provider_rejection')) is bool for r in rows),
           'normal_return_wrong': sum(r['oracle_correct'] is False and not r.get('error_type') for r in rows),
           'first_model_response_correct_observed': sum(type(r.get('first_model_response_correct')) is bool for r in rows),
           'first_executor_correct_n': sum(type(r.get('first_executor_response_correct')) is bool for r in rows),
           'first_executor_correct': sum(r.get('first_executor_response_correct') is True for r in rows),
           'first_pipeline_correct_n': sum(type(r.get('first_pipeline_correct')) is bool for r in rows),
           'first_pipeline_correct': sum(r.get('first_pipeline_correct') is True for r in rows),
           'recovered_by_repair_n':sum(type(r.get('recovered_by_repair')) is bool for r in rows),
           'recovered_by_repair':sum(r.get('recovered_by_repair') is True for r in rows) if any(type(r.get('recovered_by_repair')) is bool for r in rows) else None,
           'correct_became_wrong_n':sum(type(r.get('correct_became_wrong')) is bool for r in rows),
           'correct_became_wrong':sum(r.get('correct_became_wrong') is True for r in rows) if any(type(r.get('correct_became_wrong')) is bool for r in rows) else None}
    out.update(describe([r.get('total_latency_ms') for r in rows], 'latency_ms'))
    actual=[r for r in rows if r.get('not_executed_due_to_provider_rejection') is not True]
    out['actually_attempted']=len(actual)
    out['accuracy_actually_attempted']=ratio(sum(r['oracle_correct'] is True for r in actual),len(actual))
    out.update(describe([r.get('total_latency_ms') for r in rows if not r.get('error_type') and not r.get('ordering_conflict')], 'successful_execution_ms'))
    for field in ('execution_latency_ms','scoring_latency_ms','trace_logging_ms')+tuple('stage_'+name+'_ms' for name in ('planner','executor','validator','routing','argument_binding','tool_execution','scoring')):
        out.update(describe([r.get(field) for r in rows],field))
    for field in ('logical_llm_call_count','provider_request_count','prompt_tokens','completion_tokens',
                  'semantic_repair_calls','http_retries','provider_latency_ms','rate_limit_wait_ms','retry_wait_ms'):
        vals = [r.get(field) for r in rows]
        observed = [v for v in vals if number(v) is not None]
        out[field+'_n'] = len(observed)
        out[field+'_missing'] = len(vals)-len(observed)
        out[field+'_total'] = sum(observed) if observed else None
    return out


def confusion(rows):
    counts = Counter()
    for r in rows:
        if type(r.get('oracle_correct')) is not bool:
            counts['oracle_ungradable'] += 1
        elif r.get('validator_decision') not in ('valid','invalid'):
            counts['validator_missing_or_failed'] += 1
        else:
            counts[('correct' if r['oracle_correct'] else 'wrong')+'_'+r['validator_decision']] += 1
    cv, ci, wv, wi = (counts[k] for k in ('correct_valid','correct_invalid','wrong_valid','wrong_invalid'))
    wrong = sum(r['oracle_correct'] is False for r in rows)
    right = sum(r['oracle_correct'] is True for r in rows)
    approved = sum(r.get('validator_decision') == 'valid' for r in rows)
    valid_decisions = sum(r.get('validator_decision') in ('valid','invalid') for r in rows)
    return dict(correct_valid=cv,correct_invalid=ci,wrong_valid=wv,wrong_invalid=wi,
                oracle_wrong_denominator=wrong,oracle_correct_denominator=right,
                approved_denominator=approved,validator_available_denominator=valid_decisions,
                wrong_acceptance_rate=ratio(wv,wrong), correct_rejection_rate=ratio(ci,right),
                approved_error_fraction=ratio(wv,approved), approval_rate=ratio(approved,valid_decisions),
                validator_missing_or_failed=counts['validator_missing_or_failed'],
                oracle_ungradable=counts['oracle_ungradable'])


def bootstrap_pairs(left, right, iterations=10000, seed=42, population='all_saved'):
    """Pair exact case/repeat/hash units; resample whole functions, not individual trials."""
    if population not in ('all_saved','same_attempted_units'):raise ValueError('Unknown paired population')
    if population=='same_attempted_units':
        left=[r for r in left if r.get('not_executed_due_to_provider_rejection') is not True]
        right=[r for r in right if r.get('not_executed_due_to_provider_rejection') is not True]
    def index(rows):
        return {(r['case_id'], r['repeat_id'], r.get('case_hash')): r for r in rows}
    li, ri = index(left), index(right)
    common = sorted(li.keys() & ri.keys(), key=str)
    clusters = defaultdict(list)
    for k in common:
        a,b = li[k],ri[k]
        if type(a['oracle_correct']) is bool and type(b['oracle_correct']) is bool and a.get('function_id'):
            clusters[a['function_id']].append(int(b['oracle_correct'])-int(a['oracle_correct']))
    values = list(clusters.values())
    n = sum(map(len,values))
    if not n:
        return dict(paired_n=0,cluster_n=0,difference_pp=None,ci95_low_pp=None,ci95_high_pp=None)
    point = 100*sum(map(sum,values))/n
    included=[k for k in common if type(li[k]['oracle_correct']) is bool and type(ri[k]['oracle_correct']) is bool and li[k].get('function_id')]
    left_correct=sum(li[k]['oracle_correct'] for k in included)
    right_correct=sum(ri[k]['oracle_correct'] for k in included)
    samples=[]; rng=random.Random(seed)
    stats=[(sum(v),len(v)) for v in values]
    if len(values)>=2:
        for _ in range(iterations):
            selected = rng.choices(stats,k=len(stats))
            samples.append(100*sum(x[0] for x in selected)/sum(x[1] for x in selected))
        samples.sort()
    return dict(paired_n=n,population=population,left_common_correct=left_correct,right_common_correct=right_correct,
                left_common_accuracy=left_correct/n,right_common_accuracy=right_correct/n,
                common_units=len(common),left_units=len(li),right_units=len(ri),
                cluster_n=len(values),difference_pp=point,
                ci95_low_pp=samples[math.floor((len(samples)-1)*.025)] if samples else None,
                ci95_high_pp=samples[math.ceil((len(samples)-1)*.975)] if samples else None,
                comparison_scope='complete_common_set' if len(li)==len(ri)==n else 'common_subset',
                iterations=iterations,seed=seed)


def write_csv(path, rows, minimum_fields=()):
    fields = list(dict.fromkeys(list(minimum_fields)+[k for row in rows for k in row]))
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: canonical(safe(v)) if isinstance(v,(dict,list,tuple)) else safe(v) for k,v in row.items()})


def evaluate(root, config, audit_only=False):
    root=Path(root).resolve()
    cases, cases_bytes, case_manifest, expected = read_inputs(root,config)
    delegation_spec={}
    if config.get('delegation_spec'):
        delegation_spec=load_config(root/config['delegation_spec'])
        if delegation_spec.get('reviewed') and not delegation_spec.get('reviewed_by'):
            raise ValueError('Reviewed delegation spec must identify its human reviewer')
        if delegation_spec.get('reviewed') and delegation_spec.get('dataset_sha256')!=digest(cases_bytes):
            raise ValueError('Reviewed delegation spec belongs to a different dataset')
    analysis_id=config['analysis_id']
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',analysis_id):
        raise ValueError('Invalid analysis_id')
    out=root/config.get('output_root','results/evaluation')/analysis_id
    rawdir=(root/'results/raw').resolve()
    if out.resolve()==rawdir or rawdir in out.resolve().parents:
        raise ValueError('Analysis output cannot be written into raw input directory')
    if out.exists() and any(out.iterdir()):
        raise FileExistsError('Choose a new analysis_id; existing analysis is preserved: '+str(out))
    out.mkdir(parents=True,exist_ok=True)
    issues=[];inventory=[];normalized=[];all_inputs=[]
    paths=sorted({p for pattern in config.get('input_globs',['results/raw/*.jsonl']) for p in root.glob(pattern)})
    expected_identities={(e['run_id'],e['model_id']) for e in expected}
    for path in paths:
        data=path.read_bytes();sha=digest(data);relative=str(path.relative_to(root))
        all_inputs.append({'path':relative,'sha256':sha,'bytes':len(data)})
        inv={'source_file':relative,'sha256':sha,'bytes':len(data),'category':classification(path),
             'raw_rows':0,'valid_json_rows':0,'damaged_rows':0,'main_rows':0}
        try:
            lines=data.decode('utf-8').splitlines()
        except UnicodeDecodeError:
            lines=data.decode('utf-8',errors='replace').splitlines()
            issues.append(dict(source_file=relative,source_line=None,source_sha256=sha,issue='invalid_utf8',detail='replacement decoding used'))
        model_counts=Counter()
        for line_no,line in enumerate(lines,1):
            if not line.strip():continue
            inv['raw_rows']+=1
            source=dict(source_file=relative,source_line=line_no,source_sha256=sha)
            try:
                r=json.loads(line,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('non-finite JSON')))
                if not isinstance(r,dict):raise ValueError('row is not object')
            except (ValueError,TypeError):
                inv['damaged_rows']+=1
                issues.append(dict(source,issue='damaged_json',detail='raw row retained by source reference; not copied'))
                continue
            inv['valid_json_rows']+=1
            model_counts[str(r.get('model_id'))]+=1
            is_main=classification(path,r)=='main' or (r.get('run_id'),r.get('model_id')) in expected_identities
            if not is_main:continue
            if r.get('phase')=='improvement':inv['category']='improvement'
            inv['main_rows']+=1
            absent=[k for k in REQUIRED if r.get(k) is None]
            if absent:issues.append(dict(source,issue='missing_required_fields',detail=','.join(absent)))
            if any(r.get(k) is None for k in KEY_FIELDS):continue
            if any(not isinstance(r.get(k),str) for k in ('run_id','model_id','case_id')) or type(r.get('repeat_id')) is not int:
                issues.append(dict(source,issue='invalid_identity_types',detail='IDs must be strings and repeat_id integer'))
                continue
            if r.get('case_id') not in cases:
                issues.append(dict(source,issue='unknown_case',detail=str(r.get('case_id'))))
            else:
                actual_case_hash=digest(json.dumps(cases[r['case_id']],ensure_ascii=False,sort_keys=True).encode())
                if r.get('case_hash')!=actual_case_hash:
                    issues.append(dict(source,issue='case_hash_mismatch',detail='missing or differs from configured frozen dataset'))
            item=normalize(r,source,cases)
            item['recovered_by_repair']=r.get('recovered_by_repair')
            item['correct_became_wrong']=r.get('correct_became_wrong')
            rule=delegation_spec.get('rules',{}).get(r.get('case_id'),{}) if delegation_spec.get('reviewed') else {}
            item['human_function_correct']=item['selected_function'] in rule['allowed_functions'] if rule.get('allowed_functions') and item['selected_function'] else None
            expected_args=(rule.get('arguments_by_function') or {}).get(item['selected_function'])
            alternatives=expected_args if isinstance(expected_args,list) else [expected_args]
            item['human_binding_correct']=any(canonical(item['bound_arguments'])==canonical(v) for v in alternatives) if expected_args is not None and item['bound_arguments'] is not None else None
            terms=rule.get('required_instruction_terms')
            item['instruction_terms_pass']=all(term in str(r.get('planner_raw','')) for term in terms) if terms else None
            item['human_route_correct']=item['selected_route'] in rule['allowed_routes'] if rule.get('allowed_routes') and item['selected_route'] else None
            item['dataset_id']=case_manifest.get('dataset_id')
            item['dataset_verified']=r.get('case_id') in cases and r.get('case_hash')==digest(json.dumps(cases[r['case_id']],ensure_ascii=False,sort_keys=True).encode())
            if not item['dataset_verified']:
                # Preserve damaged/mismatched records in normalized/integrity, not primary comparisons.
                item['dataset_id']='unverified:'+str(r.get('case_hash'))
            if number(r.get('total_latency_ms')) is None:
                issues.append(dict(source,issue='missing_latency',detail='not imputed'))
            if r.get('error_type'):
                issues.append(dict(source,issue='execution_error',detail=safe(str(r['error_type'])+': '+str(r.get('error_message','')))[:500]))
            if type(r.get('oracle_correct')) is not bool:
                issues.append(dict(source,issue='ungradable',detail='oracle_correct is not boolean'))
            normalized.append(item)
        inv['actual_model_ids']=dict(model_counts)
        if 'qwen2-5-3b' in path.name and any('llama3.2' in m for m in model_counts):
            issues.append(dict(source_file=relative,source_line=None,source_sha256=sha,issue='filename_model_mismatch',detail='filename is not a reliable model identity; use model_id'))
        inventory.append(inv)
    first,latest,dups=choose_attempts(normalized,issues)
    # Include dataset identity in conditions to avoid pooling incompatible specifications.
    def ck(r):return condition_key(r)+(r.get('dataset_id'),)
    all_conditions=defaultdict(dict)
    for strategy,rows in [('first_saved_attempt',first),('latest_saved_attempt',latest)]:
        buckets=defaultdict(list)
        for r in rows:buckets[ck(r)].append(r)
        all_conditions[strategy]=buckets
    conditions=[];case_rows=[];validator_rows=[];route_rows=[];failure_rows=[]
    for strategy,buckets in all_conditions.items():
        for k,rows in sorted(buckets.items(),key=lambda x:str(x[0])):
            base=dict(selection=strategy,condition_id=condition_id(k),run_id=k[0],group=k[1],profile_id=k[2],prompt_version=k[3],dataset_id=k[4])
            exp=next((e for e in expected if (e['run_id'],e['model_id'])==(k[0],rows[0]['model_id'])),None)
            observed_expected=sum(r['case_id'] in cases and r['repeat_id'] in range(1,config['repeats']+1) for r in rows)
            metrics=metric_row(rows)
            cases_by_id=defaultdict(list)
            for r in rows:cases_by_id[r['case_id']].append(r)
            conditions.append(dict(base,**metrics,expected_attempts=exp['expected'] if exp else None,
                                   missing_attempts=max(0,exp['expected']-observed_expected) if exp else None,
                                   completion_rate=ratio(observed_expected,exp['expected']) if exp else None,
                                   case_n=len(cases_by_id),dataset_verified=all(r['dataset_verified'] for r in rows)))
            validator_rows.append(dict(base,**confusion(rows)))
            for case_id,rs in sorted(cases_by_id.items()):
                signatures=Counter(result_signature(r) for r in rs)
                mode_sig,mode_n=signatures.most_common(1)[0]
                case_rows.append(dict(base,case_id=case_id,function_id=rs[0]['function_id'],variant_type=rs[0]['variant_type'],
                                      **metric_row(rs),consistency=mode_n/len(rs),modal_result_signature=mode_sig,
                                      repeated_same_wrong=mode_n==len(rs) and all(r['oracle_correct'] is False and not r.get('error_type') for r in rs),
                                      repeated_same_failure=mode_n==len(rs) and all(bool(r.get('error_type')) for r in rs),
                                      incomplete={r['repeat_id'] for r in rs}!=set(range(1,config['repeats']+1))))
            route_groups=defaultdict(list)
            for r in rows:
                route_groups[(r.get('selected_route') or ('tool' if k[1]=='B' else 'not_recorded'),r.get('selected_function'))].append(r)
            for (route,tool),rs in sorted(route_groups.items(),key=str):
                route_rows.append(dict(base,route=route,selected_function=tool,route_share=len(rs)/len(rows),
                                      **metric_row(rs),recorded_tool_correct_n=sum(type(r.get('recorded_tool_correct')) is bool for r in rs),
                                      recorded_tool_correct=sum(r.get('recorded_tool_correct') is True for r in rs),
                                      human_function_n=sum(type(r.get('human_function_correct')) is bool for r in rs),
                                      human_function_accuracy=ratio(sum(r.get('human_function_correct') is True for r in rs),sum(type(r.get('human_function_correct')) is bool for r in rs)),
                                      human_binding_n=sum(type(r.get('human_binding_correct')) is bool for r in rs),
                                      human_binding_accuracy=ratio(sum(r.get('human_binding_correct') is True for r in rs),sum(type(r.get('human_binding_correct')) is bool for r in rs)),
                                      human_route_n=sum(type(r.get('human_route_correct')) is bool for r in rs),
                                      human_route_accuracy=ratio(sum(r.get('human_route_correct') is True for r in rs),sum(type(r.get('human_route_correct')) is bool for r in rs)),
                                      instruction_terms_observed=sum(type(r.get('instruction_terms_pass')) is bool for r in rs),
                                      instruction_terms_pass=sum(r.get('instruction_terms_pass') is True for r in rs),
                                      human_spec_missing_reason=None if delegation_spec.get('reviewed') else 'requires_reviewed_allowed_functions_and_argument_mapping',
                                      semantic_instruction_preservation=None,manual_review_required=k[1]=='C'))
            if strategy=='latest_saved_attempt':
                for r in rows:
                    if r['oracle_correct'] is not True or r.get('error_type') or k[1]=='C':
                        failure_rows.append(dict(base,case_id=r['case_id'],function_id=r['function_id'],repeat_id=r['repeat_id'],
                                                 oracle_correct=r['oracle_correct'],failure_stage=r['failure_stage'],error_type=r['error_type'],
                                                 error_message=r['error_message'],parsed_result=r['parsed_result'],selected_function=r['selected_function'],
                                                 bound_arguments=r['bound_arguments'],route=r['selected_route'],sources=r['sources'],
                                                 manual_instruction_review=k[1]=='C',instruction_terms_pass=r.get('instruction_terms_pass'),raw_response=None,raw_response_missing_reason='see_sources; raw_text_not_copied'))
    observed={(r['run_id'],r['model_id'],r['case_id'],r['repeat_id']) for r in latest}
    missing_total=0
    for e in expected:
        absent=[(cid,rep) for cid in cases for rep in range(1,config['repeats']+1)
                if (e['run_id'],e['model_id'],cid,rep) not in observed]
        missing_total+=len(absent)
        if absent:
            issues.append(dict(source_file=None,source_line=None,source_sha256=None,issue='unexecuted',
                               detail={'run_id':e['run_id'],'model_id':e['model_id'],'missing_count':len(absent)}))
        if not any((r['run_id'],r['model_id'])==(e['run_id'],e['model_id']) for r in latest):
            conditions.append(dict(selection='latest_saved_attempt',run_id=e['run_id'],group=e['group'],profile_id=e['model_id'],
                                   condition_id=condition_id([e['run_id'],e['group'],e['model_id'],e['prompt_version'],case_manifest.get('dataset_id')]),
                                   expected_attempts=e['expected'],attempts=0,correct=0,ungradable=0,completion_rate=0,missing_attempts=e['expected'],
                                   confirmed_correct_all_attempts=None,accuracy_gradable=None,status='unexecuted'))
    paired=[]
    if not audit_only:
        candidates=list(all_conditions['latest_saved_attempt'].items())
        for (lk,left),(rk,right) in itertools.combinations(candidates,2):
            if lk[1]!=rk[1] or lk[3]!=rk[3] or lk[4]!=rk[4]:continue
            if not all(r['dataset_verified'] and not r.get('ordering_conflict') for r in left+right):continue
            def direction(m):
                if '__to__' not in m:return 'single'
                return 'qwen2_router' if m.startswith('qwen2.5:3b__to__') else 'qwen2_executor'
            if direction(lk[2])!=direction(rk[2]):continue
            version_order=config.get('comparison_versions',[])
            if version_order:
                def rank(key):
                    found=[i for i,v in enumerate(version_order) if '-'+v+'-' in key[0]]
                    if len(found)!=1:raise ValueError('Cannot identify a unique comparison version: '+key[0])
                    return found[0]
                if rank(lk)>rank(rk):lk,rk,left,right=rk,lk,right,left
            paired.append(dict(left_condition=condition_id(lk),right_condition=condition_id(rk),group=lk[1],
                               left_profile=lk[2],right_profile=rk[2],direction=direction(lk[2]),
                               **bootstrap_pairs(left,right,config.get('bootstrap_iterations',10000),config.get('seed',42),config.get('paired_population','all_saved')),
                               limitation='descriptive; function clusters are few; historical effective settings/code versions may be absent'))
    write_csv(out/'inventory.csv',inventory,['source_file'])
    write_csv(out/'integrity.csv',issues,['source_file','source_line','source_sha256','issue','detail'])
    mapping={
        'group':'experimental_group, fallback group', 'profile_id':'profile_id, fallback model_id (label only)',
        'function_id':'verified cases.oracle_case_id, fallback oracle_case_id', 'variant_type':'cases.contract.variant_type',
        'raw_response':'raw_response_ref -> source_file/source_line/source_sha256; text not copied',
        'parsed_result':'executor_parsed', 'result_type':'Python type of parsed_result.result; no coercion',
        'status':'executor_parsed.status', 'selected_function':'selected_route.tool or planner_parsed.tool',
        'selected_arguments':'recorded selected_arguments; null for deterministic payload binding',
        'bound_arguments':'selected_route.arguments or planner_parsed.arguments',
        'actual_execution_model':'recorded actual_execution_model only; no historical inference',
        'role_model_ids':'recorded role_model_ids only; not reconstructed from current configs',
        'failure_stage':'recorded failure_stage; otherwise traceback markers labelled by location',
        'http_retries':'recorded http_retries or sum(usage._provider_request_count-1) over recorded calls',
        'semantic_repair_calls':'recorded count or repeated role calls in llm_calls',
        'total_latency_ms':'stored total_latency_ms; legacy includes different timing boundaries',
        'rate_limit_wait_ms':'recorded measurement or sum of recorded llm_calls usage._rate_limit_wait_ms',
        'first_model_response_correct':'recorded only; historical first_saved_attempt is not substituted',
        'missing_reason':'null values retain not_recorded/not_applicable reasons; zero is not imputed'}
    write_csv(out/'schema_mapping.csv',[{'standard_field':k,'source_and_policy':v} for k,v in mapping.items()])
    for name,rows,fields in [('condition_summary',conditions,['condition_id','selection']),('case_summary',case_rows,['condition_id','case_id']),
                             ('validator_confusion',validator_rows,['condition_id']),('route_summary',route_rows,['condition_id']),
                             ('failure_cases',failure_rows,['condition_id','case_id']),('paired_comparisons',paired,['left_condition','right_condition'])]:
        write_csv(out/(name+'.csv'),rows,fields)
    # Finer correctness strata without re-scoring historical observations.
    strata=[]
    for k,rows in all_conditions['latest_saved_attempt'].items():
        for field in ('function_id','variant_type'):
            values=defaultdict(list)
            for r in rows:values[r.get(field)].append(r)
            for value,rs in sorted(values.items(),key=str):
                strata.append(dict(condition_id=condition_id(k),stratum=field,stratum_value=value,**metric_row(rs)))
    write_csv(out/'stratified_summary.csv',strata,['condition_id','stratum'])
    with (out/'normalized_records.jsonl').open('w',encoding='utf-8') as f:
        for r in normalized:
            f.write(json.dumps(safe({k:v for k,v in r.items() if not k.startswith('_')}),ensure_ascii=False)+'\n')
    source_files=sorted((root/'src').glob('*.py'))+sorted((root/'scripts').glob('*.py'))
    config_files={root/p for c in config['campaigns'] for p in c['configs']}
    if config.get('delegation_spec'):config_files.add(root/config['delegation_spec'])
    code_hashes={str(p.relative_to(root)):digest(p.read_bytes()) for p in source_files}
    config_hashes={str(p.relative_to(root)):digest(p.read_bytes()) for p in sorted(config_files)}
    main_raw_count=sum(v['raw_rows'] if v['category']=='main' else v['main_rows'] for v in inventory)
    counts=dict(main_raw_rows=main_raw_count,normalized_main_rows=len(normalized),unassigned_main_rows=main_raw_count-len(normalized),unique_latest_keys=len(latest),latest_execution_errors=sum(bool(r['error_type']) for r in latest),
                latest_correct=sum(r['oracle_correct'] is True for r in latest),unexecuted=missing_total,**dups)
    groq=[r for r in latest if 'groq' in str(r['run_id'])]
    counts['groq_keys']=len(groq);counts['groq_correct']=sum(r['oracle_correct'] is True for r in groq)
    expected_reference=config.get('reference_counts',{})
    checks={k:{'expected':v,'actual':counts.get(k),'matches':counts.get(k)==v} for k,v in expected_reference.items()}
    result_manifest=dict(analysis_id=analysis_id,created_at=datetime.now(timezone.utc).isoformat(),analysis_config=safe(config),
                         audit_only=audit_only,inputs=all_inputs,dataset_sha256=digest(cases_bytes),dataset_manifest=case_manifest,
                         source_code_sha256=code_hashes,configuration_sha256=config_hashes,counts=counts,reference_checks=checks,
                         policy={'raw_inputs':'read_only','attempts':'append_order_within_file; timestamp_order_across_files; unresolved_conflicts_not_selected',
                                 'missing':'null_not_zero','oracle':'stored_judgments_only; no_regrading',
                                 'p95':'sorted(x)[ceil((n-1)*0.95)]','bootstrap':'paired function clusters; fixed seed; 10000 draws by default',
                                 'paired_population':config.get('paired_population','all_saved'),
                                 'cost':'no_price_assumed','delegation':'no_human_ground_truth_claim_without_reviewed_spec'})
    (out/'manifest.json').write_text(json.dumps(result_manifest,ensure_ascii=False,indent=2))
    summary=['# LLM 함수 위임 최종 평가', '', '분석은 모델 API를 호출하지 않고 기존 원시 로그만 읽었습니다.', '']
    if case_manifest.get('evaluation_use')=='exploratory':
        summary += ['이 결과는 탐색 실험입니다. 사람 검토 완료나 미공개 독립 평가를 의미하지 않습니다. '
                    f"원 데이터 상태: {case_manifest.get('source_dataset_status')}; 검토자: {case_manifest.get('reviewed_by') or '미기록'}.", '']
    if case_manifest.get('review_authority')=='ai_self_review':
        summary += ['AI 자체검토 자료를 사용한 탐색 실험입니다. 사람 검토는 수행하지 않았으며 독립 사람 정답 명세의 효과로 해석하지 않습니다.', '']
    summary += ['## 집계 범위', '', '| 항목 | 값 |','|---|---:|']
    summary += [f'| {k} | {v} |' for k,v in counts.items()]
    summary += ['', '현재 A는 역할별 다중 호출, B는 기존 함수, C는 두 모델 위임, D는 적응형 경로입니다. 코드 생성 실행 및 별도 7,200건 계획과 혼동하지 않습니다.',
                '', '## 조건별 최신 저장 시도', '', '| 그룹 | 프로필 | 기록 | 정답 | 확인된 정답/전체 | 평균 ms | P95 ms |', '|---|---|---:|---:|---:|---:|---:|']
    for r in conditions:
        if r['selection']!='latest_saved_attempt':continue
        fmt=lambda v:'null' if v is None else f'{v:.4f}'
        summary.append(f"| {r['group']} | {r['profile_id']} | {r['attempts']} | {r['correct']} | {fmt(r.get('confirmed_correct_all_attempts'))} | {fmt(r.get('latency_ms_mean'))} | {fmt(r.get('latency_ms_p95'))} |")
    summary += ['', '## 해석과 한계', '',
                '- first_saved_attempt는 첫 모델 응답과 다릅니다. 기존 로그에서 first_model_response는 복원하지 않습니다.',
                '- 실패·정상 오답·채점 불가를 구분했습니다. 무결성 문제와 추가 시도는 integrity.csv에 보존했습니다.',
                '- execution_failures는 기록된 실패 결과 전체이며 알려진 공급자 거절 미실행도 포함합니다. CSV의 provider_skipped_cases, provider_rejected_requests, execution_failures_excluding_provider_skips로 분리하고 관측된 플래그 수를 함께 표시합니다. 전체 결과 대비 정답률의 분모는 바꾸지 않았습니다.',
                '- 일관성은 값·자료형·상태 및 실패 단계·유형을 포함하며 5회 미만은 incomplete입니다.',
                '- Groq 지연에는 429 대기와 재시도가 포함됩니다. 기록되지 않은 처리시간·토큰·비용은 추정하지 않습니다.',
                '- 성공 실행 지연은 예외 없는 실행이며 정답 실행만을 뜻하지 않습니다.',
                '- Validator 비율은 각 CSV의 명시된 분모를 사용합니다. 누락·미호출은 별도 집계합니다.',
                ('- 검토된 사람 명세를 기준으로 허용 함수·인자 지표를 산출합니다. C 계획의 의미 보존은 별도 사람 검토가 필요합니다.' if delegation_spec.get('reviewed') else '- B 인자 연결·허용 함수 대안 및 C 의미 보존은 검토된 사람 명세가 없어 독립 정확도를 산출하지 않았습니다.'),
                '- D의 기록된 route_correct는 개발용 규칙입니다. 독립 정답 경로로 주장하지 않고 경로 비중과 결과를 보고했습니다.',
                '- paired_comparisons.csv는 같은 그룹·방향·프롬프트 버전·해시가 일치하는 공통 문항/반복을 사용합니다.',
                f"- 짝 비교 모집단: {config.get('paired_population','all_saved')}. 정확도 차이·구간과 동일한 분모는 paired_n이며, left_common_correct/right_common_correct 및 left_common_accuracy/right_common_accuracy를 함께 확인합니다. 조건 전체 비율과 공통 집합 비율을 혼용하지 않습니다.",
                f'- 기능 단위 bootstrap은 반복을 독립 표본으로 간주하지 않습니다. 데이터의 기능 수 {len({c.get("oracle_case_id") for c in cases.values()})}개와 기록되지 않은 환경 차이에 따른 한계가 남습니다.',
                '- 대규모 지연은 latency_ms_max로 유지하며 제외하지 않았습니다. 파일럿·개발·mock·변조 대조군은 inventory에서 구분합니다.',
                '- 신규 개선 실험은 별도 실행기와 새 데이터 검토·동결을 사용해야 합니다. 기존 자료 분석만으로 개선 효과를 주장하지 않습니다.',
                '', '## 기준 수치 대조', '', canonical(checks), '',
                '## 재현', '', 'manifest.json에 입력 해시·코드 해시·설정·결측·선택 정책을 저장했습니다. 동일 설정에서 analysis_id만 바꾸면 시간성 메타데이터 외 CSV는 재현됩니다.',
                'audit-only는 integrity 집계와 기본 표를 출력하고 bootstrap 비교를 생략합니다.' if audit_only else '모든 산출물은 같은 입력 스냅샷을 사용합니다.']
    (out/'summary.md').write_text('\n'.join(summary)+'\n',encoding='utf-8')
    return out,counts

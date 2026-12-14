#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analysis import load_jsonl, summarize
from src.backend import SharedBackend
from src.case_loader import load_cases
from src.experiment_loop import ExperimentLoop


def resolve(path_value: str) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else ROOT / path


def main() -> int:
    parser = argparse.ArgumentParser(description='Gate and run the full hybrid experiment.')
    parser.add_argument('--config', default='config/full_experiment.json')
    parser.add_argument('--execute', action='store_true', help='Actually run; without this flag only validate and print the plan.')
    args = parser.parse_args()

    config_path = resolve(args.config)
    config = json.loads(config_path.read_text(encoding='utf-8'))
    if config.get('execution_mode') != 'hybrid':
        raise SystemExit('Refusing full run: execution_mode must be hybrid.')
    if config.get('phase') != 'main':
        raise SystemExit('Refusing full run: phase must be main.')

    cases = load_cases(resolve(config['case_file']))
    total = len(cases) * int(config['repeats']) * len(config['models'])
    expected = int(config.get('expected_total_runs', total))
    if total != expected:
        raise SystemExit(f'Run-count mismatch: calculated={total}, expected={expected}.')

    pilot_path = resolve(config['pilot_evidence'])
    if not pilot_path.exists():
        raise SystemExit(f'Pilot evidence not found: {pilot_path}')
    pilot = summarize(load_jsonl(pilot_path), config.get('quality_thresholds'))
    required_models = {model['model'] for model in config['models']}
    missing = required_models - set(pilot)
    failed = {model for model in required_models if model in pilot and not pilot[model]['quality_gate']['passed']}
    if missing or failed:
        raise SystemExit(f'Pilot gate failed: missing={sorted(missing)}, failed={sorted(failed)}')

    output = resolve(config.get('raw_dir', 'results/raw')) / f"{config['run_id']}.jsonl"
    print(json.dumps({
        'status': 'ready' if not args.execute else 'starting',
        'config': str(config_path),
        'pilot_evidence': str(pilot_path),
        'output': str(output),
        'models': sorted(required_models),
        'cases': len(cases),
        'repeats': config['repeats'],
        'total_runs': total,
    }, ensure_ascii=False, indent=2))
    if not args.execute:
        print('Dry run only. Add --execute to start the full experiment.')
        return 0

    runtime_config = dict(config)
    runtime_config['case_file'] = str(resolve(config['case_file']))
    runtime_config['raw_dir'] = str(resolve(config.get('raw_dir', 'results/raw')))
    backend = SharedBackend()
    try:
        saved = ExperimentLoop(backend, runtime_config).run()
    finally:
        backend.close()

    result = summarize(load_jsonl(saved), config.get('quality_thresholds'))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    passed = all(result.get(model, {}).get('quality_gate', {}).get('passed', False) for model in required_models)
    print(f'FULL_EXPERIMENT_GATE={"PASS" if passed else "FAIL"}')
    if not passed:return 2
    negative_output=Path(saved).with_name(Path(saved).stem+'-negative-controls.jsonl')
    negative=subprocess.run([sys.executable,str(ROOT/'scripts/run_negative_controls.py'),'--input',str(saved),'--output',str(negative_output)],check=False)
    return negative.returncode


if __name__ == '__main__':
    raise SystemExit(main())

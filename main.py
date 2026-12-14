import argparse,json
from pathlib import Path
from src.backend import SharedBackend
from src.experiment_loop import ExperimentLoop
from src.analysis import load_jsonl,summarize

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['run','analyze']);p.add_argument('--config',default='config/experiment.json');p.add_argument('--input');args=p.parse_args()
    if args.command=='analyze':
        if not args.input:p.error('--input required')
        config=json.loads(Path(args.config).read_text(encoding='utf-8'))
        print(json.dumps(summarize(load_jsonl(args.input),config.get('quality_thresholds')),ensure_ascii=False,indent=2));return
    config=json.loads(Path(args.config).read_text(encoding='utf-8'))
    backend=SharedBackend()
    try:print('Saved:',ExperimentLoop(backend,config).run())
    finally:backend.close()
if __name__=='__main__':main()

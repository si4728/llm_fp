#!/usr/bin/env python3
"""Evaluate saved logs without importing or calling a model backend."""
import argparse
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.evaluation import evaluate,load_config


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',default='configs/evaluation.yaml')
    parser.add_argument('--audit-only',action='store_true')
    parser.add_argument('--analysis-id',help='New output directory; existing analyses are never overwritten')
    args=parser.parse_args()
    config=load_config(ROOT/args.config)
    if args.analysis_id:config['analysis_id']=args.analysis_id
    out,counts=evaluate(ROOT,config,args.audit_only)
    print('Saved:',out)
    print(counts)


if __name__=='__main__':main()

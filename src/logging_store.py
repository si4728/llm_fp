import json,os
from pathlib import Path
class JSONLLogger:
    def __init__(self,path):self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
    def append(self,record):
        with self.path.open('a',encoding='utf-8') as f:
            f.write(json.dumps(record,ensure_ascii=False,default=str)+'\n');f.flush();os.fsync(f.fileno())
    def completed_keys(self, include_errors=False):
        keys=set()
        if not self.path.exists():return keys
        for line in self.path.read_text(encoding='utf-8').splitlines():
            try:
                r=json.loads(line)
                if include_errors or not r.get('error_type'):
                    keys.add((r['model_id'],r['case_id'],r['repeat_id']))
            except (ValueError,KeyError):continue
        return keys

import time
from src.planner import Planner
from src.executor import Executor
from src.validator import Validator
from src.oracle import Oracle
from src.request_input import case_data,oracle_case_id
class Runner:
    def __init__(self,backend,model_spec):
        self.planner=Planner(backend,model_spec);self.executor=Executor(backend,model_spec);self.validator=Validator(backend,model_spec);self.oracle=Oracle()
    def run_case(self,case):
        request,payload,oracle_payload=case_data(case)
        plan=self.planner.plan(request,payload)
        executed=self.executor.execute(request,payload,plan['parsed'])
        validation=self.validator.validate(request,payload,executed['parsed'])
        oracle=self.oracle.judge(oracle_case_id(case),oracle_payload,executed['parsed'],case.get('contract'))
        return {'planner':plan,'executor':executed,'validator':validation,'oracle':oracle}

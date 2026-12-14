from src.executor import Executor
from src.oracle import Oracle
from src.planner import Planner
from src.validator import Validator
from src.request_input import case_data,oracle_case_id


class MultiLLMRunner:
    """Planner/Executor/Validator roles may use different model specifications."""
    def __init__(self,backend,profile):
        self.planner=Planner(backend,profile['router_model'])
        self.executor=Executor(backend,profile['executor_model'])
        self.validator=Validator(backend,profile.get('validator_model',profile['router_model']))
        self.oracle=Oracle()

    def run_case(self,case):
        request,payload,oracle_payload=case_data(case)
        plan=self.planner.plan(request,payload)
        executed=self.executor.execute(request,payload,plan['parsed'])
        validation=self.validator.validate(request,payload,executed['parsed'])
        oracle=self.oracle.judge(oracle_case_id(case),oracle_payload,executed['parsed'],case.get('contract'))
        return {'planner':plan,'executor':executed,'validator':validation,'oracle':oracle}

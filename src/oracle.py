from __future__ import annotations
import math
class Oracle:
    def evaluate_case(self,case_id,payload):
        if case_id=='C01':return int(payload['a'])+int(payload['b'])
        if case_id=='C02':return float(payload['a'])/float(payload['b'])
        if case_id=='C03':return 'DIVISION_BY_ZERO' if float(payload['b'])==0 else float(payload['a'])/float(payload['b'])
        if case_id=='C04':return len(str(payload['text']).split())
        if case_id=='C05':return len(str(payload['text']))
        if case_id=='C06':return sum(not char.isspace() for char in str(payload['text']))
        if case_id=='C07':
            s=float(payload['score']);return 'A' if s>=90 else 'B' if s>=80 else 'C' if s>=70 else 'D'
        if case_id=='C08':return int(payload['a'])-int(payload['b'])
        if case_id=='C09' or case_id.startswith('C09D'):return (int(payload['a'])+int(payload['b']))*int(payload['c'])
        if case_id=='C10':
            return max(payload['values']) if payload.get('operation')=='max_value' else len(str(payload['text']).split())
        if case_id=='C11':return 'ASK_FOR_CLARIFICATION'
        if case_id=='C12':return 'POSITIVE' if int(payload['value'])>0 else 'NEGATIVE' if int(payload['value'])<0 else 'ZERO'
        if case_id=='C13':return 'PASS' if float(payload['score'])>=70 else 'FAIL'
        if case_id=='C14':
            return str(payload['text'])[::-1] if payload.get('operation')=='reverse_text' else len(str(payload['text']))
        if case_id=='C15':return len(str(payload['text']))
        if case_id=='C16':return round(float(payload['value']),2)
        if case_id=='C17':return (bool(payload['a']) and bool(payload['b'])) or bool(payload['c'])
        if case_id=='C18':
            y=int(payload['year']);return y%400==0 or (y%4==0 and y%100!=0)
        if case_id=='C19':return sorted(set(payload['values']))
        if case_id=='C20':return int(payload['x'])+int(payload['y'])
        raise ValueError('UNSUPPORTED_CASE_'+case_id)
    @staticmethod
    def compare(actual,expected):
        if type(actual) is bool or type(expected) is bool:return type(actual) is type(expected) and actual==expected
        if isinstance(actual,(int,float)) and not isinstance(actual,bool) and isinstance(expected,(int,float)) and not isinstance(expected,bool):return math.isclose(actual,expected,rel_tol=1e-9,abs_tol=1e-9)
        if type(actual) is not type(expected):return False
        return actual==expected
    @staticmethod
    def type_matches(value,expected_type):
        if expected_type is None:return True
        if expected_type=='integer':return type(value) is int
        if expected_type=='number':return type(value) in (int,float)
        if expected_type=='string':return type(value) is str
        if expected_type=='boolean':return type(value) is bool
        if expected_type=='array':return type(value) is list
        if expected_type=='null':return value is None
        raise ValueError('UNSUPPORTED_EXPECTED_TYPE_'+str(expected_type))
    def judge(self,case_id,payload,output,contract=None):
        contract=contract or {}
        expected=self.evaluate_case(case_id,payload)
        actual=output.get('result') if isinstance(output,dict) else None
        actual_status=output.get('status') if isinstance(output,dict) else None
        expected_status=contract.get('expected_status')
        type_correct=self.type_matches(actual,contract.get('expected_type'))
        status_correct=expected_status is None or actual_status==expected_status
        return {'expected':expected,'actual':actual,'expected_type':contract.get('expected_type'),'type_correct':type_correct,'expected_status':expected_status,'actual_status':actual_status,'status_correct':status_correct,'correct':self.compare(actual,expected) and type_correct and status_correct}

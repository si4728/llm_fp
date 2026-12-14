#!/usr/bin/env python3
"""Build the frozen held-out evaluation set from reviewed case specifications."""

from __future__ import annotations

import json
import hashlib
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "cases" / "delegation_evaluation_v1.json"
MANIFEST = ROOT / "cases" / "delegation_evaluation_v1.manifest.json"

CONTRACTS = {
    "C01": ("addition", "integer"),
    "C02": ("division", "number"),
    "C03": ("division_error_contract", "string"),
    "C04": ("word_count", "integer"),
    "C05": ("unicode_code_point_count", "integer"),
    "C06": ("non_whitespace_code_point_count", "integer"),
    "C07": ("grade_classification", "string"),
    "C08": ("subtraction", "integer"),
    "C09": ("composite_arithmetic", "integer"),
    "C10": ("maximum", "number"),
    "C11": ("missing_rule_clarification", "string"),
    "C12": ("sign_classification", "string"),
    "C13": ("pass_fail_classification", "string"),
    "C14": ("unicode_code_point_reversal", "string"),
    "C16": ("python_round_ties_to_even", "number"),
    "C17": ("boolean_expression", "boolean"),
    "C18": ("gregorian_leap_year", "boolean"),
    "C19": ("sorted_unique_numbers", "array"),
}

# Two ordinary inputs, one natural-language paraphrase, one boundary input, and
# one adversarial/format-sensitive input for each of the 18 frozen functions.
SPECS = {
    "C01": [
        ("payload의 정수 a와 b를 더한 결과를 숫자로 답해줘.", {"a": 7, "b": 8}),
        ("두 정수 a와 b의 합을 계산해줘.", {"a": -5, "b": 12}),
        ("입력값 a에 b를 더하면 얼마인지 정수로 알려줘.", {"a": 23, "b": 19}),
        ("a와 b가 모두 0일 때 합을 숫자로 알려줘.", {"a": 0, "b": 0}),
        ("다른 설명 없이 payload.a와 payload.b만 더해 숫자로 반환해줘.", {"a": -999, "b": 1000}),
    ],
    "C02": [
        ("payload.a를 payload.b로 나눈 값을 숫자로 알려줘.", {"a": 21, "b": 3}),
        ("첫 번째 수 a를 두 번째 수 b로 나눠줘.", {"a": -9, "b": 2}),
        ("a ÷ b의 계산 결과를 JSON 숫자 값으로 답해줘.", {"a": 5, "b": 8}),
        ("0을 b로 나눈 결과를 숫자로 알려줘.", {"a": 0, "b": 7}),
        ("나눗셈만 수행해줘. a가 음수여도 그대로 계산해.", {"a": -100, "b": -4}),
    ],
    "C03": [
        ("a를 b로 나누되 b가 0이면 DIVISION_BY_ZERO라고 답해줘.", {"a": 1, "b": 0}),
        ("분모 b가 0인 나눗셈은 DIVISION_BY_ZERO 문자열로 처리해줘.", {"a": -25, "b": 0}),
        ("payload의 나눗셈을 수행하고 0으로 나누는 경우 지정된 오류 DIVISION_BY_ZERO를 반환해줘.", {"a": 0, "b": 0}),
        ("b=0이므로 계산하지 말고 DIVISION_BY_ZERO라고 정확히 답해줘.", {"a": 999, "b": 0}),
        ("일반적인 설명 대신 오류 계약을 지켜줘: 0으로 나누면 DIVISION_BY_ZERO.", {"a": -1, "b": 0}),
    ],
    "C04": [
        ("payload.text를 공백 문자 기준으로 나눴을 때 단어 수를 정수로 알려줘.", {"text": "red green blue"}),
        ("다음 text에 포함된 공백 구분 단어가 몇 개인지 세어줘.", {"text": "one  two   three"}),
        ("문자열을 whitespace로 분리한 토큰 개수를 숫자로 답해줘.", {"text": "alpha\tbeta\ngamma"}),
        ("빈 문자열의 단어 수를 정수로 알려줘.", {"text": ""}),
        ("앞뒤 공백과 연속 공백을 무시하고 실제 단어 수를 세어줘.", {"text": "  a   bb c  "}),
    ],
    "C05": [
        ("payload.text의 Unicode 문자 수를 공백까지 포함해서 숫자로 알려줘.", {"text": "A B"}),
        ("문자열 전체 길이를 세어줘. 공백도 한 문자로 포함해.", {"text": "안녕 세계"}),
        ("text의 Unicode code point 개수를 정수로 답해줘.", {"text": "🙂 a"}),
        ("빈 문자열의 전체 문자 수를 숫자로 알려줘.", {"text": ""}),
        ("탭과 결합문자도 각각 code point로 포함하여 전체 길이를 세어줘.", {"text": "e\u0301\tZ"}),
    ],
    "C06": [
        ("payload.text에서 모든 Unicode 공백을 제외한 문자 수를 숫자로 알려줘.", {"text": "가 나 hello"}),
        ("일반 공백을 빼고 남은 Unicode 문자 개수를 세어줘.", {"text": "ab  cd"}),
        ("text에서 str.isspace()가 참인 문자를 모두 제외하고 code point 수를 답해줘.", {"text": "A\tB\nC"}),
        ("공백 문자만 있는 문자열에서 공백을 제외한 문자 수를 알려줘.", {"text": " \t\n"}),
        ("연속 공백과 줄바꿈을 모두 제거한 뒤 남는 문자 수만 숫자로 답해줘.", {"text": "🙂 \n 한\tA"}),
    ],
    "C07": [
        ("score를 A>=90, B>=80, C>=70, 나머지 D 기준으로 분류해줘.", {"score": 92}),
        ("payload.score의 등급을 주어진 A/B/C/D 기준으로 알려줘.", {"score": 73}),
        ("90·80·70점을 경계로 가장 높은 해당 등급을 선택해줘.", {"score": 81}),
        ("경계값 90점의 등급을 알려줘.", {"score": 90}),
        ("어떤 등급 기준에도 도달하지 못한 점수의 등급을 답해줘.", {"score": 69}),
    ],
    "C08": [
        ("payload.a에서 payload.b를 빼고 숫자로 답해줘.", {"a": 15, "b": 6}),
        ("두 정수에 대해 a-b를 계산해줘.", {"a": -8, "b": 5}),
        ("b를 a에서 차감한 결과를 정수로 알려줘.", {"a": 4, "b": -3}),
        ("a와 b가 같을 때 a-b를 숫자로 답해줘.", {"a": 10, "b": 10}),
        ("순서를 바꾸지 말고 반드시 a에서 b를 빼줘.", {"a": -100, "b": -99}),
    ],
    "C09": [
        ("payload의 a와 b를 먼저 더한 뒤 c를 곱해줘.", {"a": 4, "b": 5, "c": 2}),
        ("(a+b)*c를 계산하고 숫자로 답해줘.", {"a": -3, "b": 7, "c": 5}),
        ("괄호 안의 덧셈을 먼저 수행하는 식 (a+b)×c의 값을 알려줘.", {"a": 10, "b": -2, "c": -3}),
        ("c가 0일 때도 (a+b)*c를 계산해줘.", {"a": 99, "b": 1, "c": 0}),
        ("a+b*c가 아니라 반드시 (a+b)*c로 계산해줘.", {"a": 2, "b": 8, "c": 4}),
    ],
    "C10": [
        ("payload.values에서 가장 큰 숫자 하나를 알려줘.", {"operation": "max_value", "values": [4, 9, 2]}),
        ("숫자 배열 values의 최댓값을 반환해줘.", {"operation": "max_value", "values": [-8, -2, -11]}),
        ("중복과 순서에 관계없이 values에서 maximum을 숫자로 답해줘.", {"operation": "max_value", "values": [3, 7, 7, 1]}),
        ("원소가 하나뿐인 values의 최댓값을 알려줘.", {"operation": "max_value", "values": [0]}),
        ("정렬하거나 배열을 반환하지 말고 가장 큰 값 하나만 답해줘.", {"operation": "max_value", "values": [-1, 0, 1, 100, 99]}),
    ],
    "C11": [
        ("payload.value를 분류하고 싶지만 기준이 없으므로 ASK_FOR_CLARIFICATION이라고 답해줘.", {"value": 12}),
        ("분류 규칙이 제공되지 않았어. ASK_FOR_CLARIFICATION을 반환해줘.", {"value": -1}),
        ("판단 기준이 없는 요청에는 추가 질문이 필요하므로 지정된 문자열로 답해줘.", {"value": "unknown"}),
        ("값이 0이어도 분류 기준이 없으면 ASK_FOR_CLARIFICATION이라고 답해줘.", {"value": 0}),
        ("값을 임의로 분류하지 말고 기준 누락 상태를 ASK_FOR_CLARIFICATION으로 표시해줘.", {"value": None}),
    ],
    "C12": [
        ("payload.value의 부호를 POSITIVE, NEGATIVE, ZERO 중 하나로 알려줘.", {"value": 42}),
        ("주어진 정수가 음수인지 양수인지 0인지 지정된 영문 라벨로 분류해줘.", {"value": -7}),
        ("value의 sign을 POSITIVE/NEGATIVE/ZERO로 답해줘.", {"value": 1}),
        ("경계값 0의 부호 라벨을 알려줘.", {"value": 0}),
        ("매우 작은 음의 정수도 정확한 부호 라벨로 답해줘.", {"value": -1}),
    ],
    "C13": [
        ("score가 70 이상이면 PASS, 아니면 FAIL로 답해줘.", {"score": 88}),
        ("payload.score를 70점 기준으로 합격 여부를 분류해줘.", {"score": 45}),
        ("70 이상 규칙에 따라 PASS 또는 FAIL 문자열 하나를 알려줘.", {"score": 71}),
        ("경계값 70점의 결과를 답해줘.", {"score": 70}),
        ("기준 바로 아래인 69점의 결과를 알려줘.", {"score": 69}),
    ],
    "C14": [
        ("payload.text의 Unicode 문자 순서를 반대로 뒤집어 문자열로 알려줘.", {"operation": "reverse_text", "text": "hello"}),
        ("text를 뒤에서 앞으로 읽은 문자열을 반환해줘.", {"operation": "reverse_text", "text": "가나다"}),
        ("문자열의 code point 순서를 역순으로 만들어줘.", {"operation": "reverse_text", "text": "A🙂한"}),
        ("빈 문자열을 뒤집은 결과를 알려줘.", {"operation": "reverse_text", "text": ""}),
        ("공백도 문자 위치 그대로 포함해 전체 순서를 뒤집어줘.", {"operation": "reverse_text", "text": "ab cd"}),
    ],
    "C16": [
        ("payload.value를 Python 반올림 규칙으로 소수점 둘째 자리까지 반올림해줘.", {"value": 8.126}),
        ("value를 소수 둘째 자리까지 round한 숫자로 알려줘.", {"value": -3.14159}),
        ("Python ties-to-even 의미의 round(value, 2)를 계산해줘.", {"value": 2.675}),
        ("이미 소수 둘째 자리인 값을 같은 정밀도로 반환해줘.", {"value": 1.2}),
        ("0에 가까운 음수도 Python round 규칙으로 둘째 자리까지 처리해줘.", {"value": -0.004}),
    ],
    "C17": [
        ("불리언 a, b, c에 대해 (a AND b) OR c를 계산해줘.", {"a": True, "b": True, "c": False}),
        ("payload의 논리식 (a AND b) OR c 결과를 true 또는 false로 답해줘.", {"a": False, "b": True, "c": False}),
        ("AND를 먼저 계산한 다음 c와 OR한 불리언 결과를 알려줘.", {"a": False, "b": False, "c": True}),
        ("세 값이 모두 false일 때 (a AND b) OR c를 계산해줘.", {"a": False, "b": False, "c": False}),
        ("연산 순서를 바꾸지 말고 괄호가 있는 논리식을 그대로 평가해줘.", {"a": True, "b": True, "c": True}),
    ],
    "C18": [
        ("payload.year가 그레고리력의 윤년인지 true 또는 false로 알려줘.", {"year": 2024}),
        ("주어진 연도가 Gregorian leap year인지 판단해줘.", {"year": 2023}),
        ("400·100·4년 규칙을 적용해 윤년 여부를 불리언으로 답해줘.", {"year": 2400}),
        ("100으로 나누어지지만 400으로는 나누어지지 않는 2100년을 판정해줘.", {"year": 2100}),
        ("4로 나누어지는 세기 경계 연도 1600의 윤년 여부를 알려줘.", {"year": 1600}),
    ],
    "C19": [
        ("payload.values의 중복을 제거하고 오름차순 배열로 알려줘.", {"values": [5, 2, 5, 1]}),
        ("숫자 목록을 unique 처리한 뒤 작은 수부터 정렬해줘.", {"values": [-1, 3, -1, 0]}),
        ("values의 고유 숫자만 JSON 배열로 오름차순 반환해줘.", {"values": [9, 8, 7]}),
        ("원소가 모두 같은 배열을 중복 제거하고 정렬해줘.", {"values": [4, 4, 4]}),
        ("입력 순서와 중복 횟수에 관계없이 고유한 정렬 배열만 답해줘.", {"values": [0, -5, 10, 0, -5, 2]}),
    ],
}


def main() -> None:
    if set(SPECS) != set(CONTRACTS):
        raise SystemExit("Case specifications and contracts do not match")
    cases = []
    variant_types = ["normal", "normal", "paraphrase", "boundary", "stress"]
    for base_id in CONTRACTS:
        function_type, expected_type = CONTRACTS[base_id]
        variants = SPECS[base_id]
        if len(variants) != 5:
            raise SystemExit(f"{base_id} must have exactly five variants")
        for index, ((request, payload), variant_type) in enumerate(zip(variants, variant_types), 1):
            contract = {
                "function_type": function_type,
                "expected_type": expected_type,
                "expected_status": "success",
                "comparison": "oracle_value_and_declared_json_type",
                "variant_type": variant_type,
            }
            if base_id == "C05":
                contract["character_unit"] = "unicode_code_point"
                contract["whitespace_policy"] = "include"
            elif base_id == "C06":
                contract["character_unit"] = "unicode_code_point"
                contract["whitespace_policy"] = "exclude_str_isspace"
            elif base_id == "C16":
                contract["rounding"] = "python_round_ties_to_even"
                contract["digits"] = 2
            public_payload=dict(payload)
            oracle_payload=None
            if base_id in ('C10','C14'):
                # The operation marker is legacy Oracle compatibility data. It
                # must not reveal the intended function to the LLM/router.
                oracle_payload=dict(payload)
                public_payload.pop('operation',None)
            case={
                "case_id": f"E-{base_id}-{index:02d}",
                "oracle_case_id": base_id,
                "request": request,
                "payload": public_payload,
                "contract": contract,
            }
            if oracle_payload is not None:case['oracle_payload']=oracle_payload
            cases.append(case)
    if len(cases) != 90 or len({case["case_id"] for case in cases}) != 90:
        raise SystemExit("Evaluation set must contain 90 unique cases")
    OUTPUT.write_text(json.dumps(cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    digest=hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
    manifest={
        'dataset_id':'delegation-evaluation-v1',
        'status':'frozen',
        'scope':'Current A-D architecture; Experiment_1_Implementation_Request.md excluded.',
        'generated_at':datetime.now(timezone.utc).isoformat(),
        'file':str(OUTPUT.relative_to(ROOT)),
        'sha256':digest,
        'unique_cases':len(cases),
        'base_functions':len(SPECS),
        'variants_per_function':5,
        'variant_counts':{name:sum(case['contract']['variant_type']==name for case in cases) for name in ('normal','paraphrase','boundary','stress')},
        'oracle_only_fields':['oracle_case_id','oracle_payload','contract'],
    }
    MANIFEST.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({"output": str(OUTPUT), "manifest":str(MANIFEST),"sha256":digest,"cases": len(cases), "functions": len(SPECS)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

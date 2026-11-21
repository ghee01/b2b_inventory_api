# STOCKFLOW Agent

팀 프로젝트로 만든 B2B 재고 관리 API([STOCKFLOW](../README.md))를 도구로 호출하는 AI Agent입니다.
재고 조회, 수요 예측, 발주 추천 질문에 LangGraph로 도구를 골라 호출하며 답합니다.
LLM/Agent를 학습하려고 만든 개인 프로젝트이고, AI의 도움으로 설계와 코드 초안을 만든 뒤
직접 실행하고 수정하며 공부했습니다.
`agent/`와 `tests/test_agent.py`가 팀 프로젝트에 추가한 개인 확장입니다.

## 구조

```
START → planner → agent ↔ tools → END
                       \→ limit → END   (도구 호출 횟수 초과)
```

| 노드 | 역할 |
|---|---|
| planner | 질문을 단계로 분해 (LLM 1회, `USE_PLANNER=false`로 끌 수 있음) |
| agent | 도구 선택 또는 최종 답변 작성 |
| tools | 도구 실행 |
| limit | `MAX_AGENT_STEPS` 초과 시 안내 후 종료 |

## 도구 (조회 전용)

| 도구 | 호출 API |
|---|---|
| `search_products` | `GET /products` |
| `get_inventory` | `GET /inventory` |
| `get_forecast` | `GET /forecasts/products/{id}` |
| `get_replenishment` | `GET /replenishment` |

- API 응답은 필요한 값만 추려서 LLM에 전달합니다 (예측 응답의 12주 실적 원본은 제외).
- `get_forecast`는 최근 4주 평균(`recent_4wk_avg`), 예측 주평균(`forecast_weekly_avg`), 증가율(`change_pct`)을 코드에서 계산해 함께 돌려줍니다. LLM이 직접 계산하지 않게 하려는 것입니다 (점검 기록 2라운드 참고).
- API 오류(404/409/422 등)는 예외가 아니라 `{"error": true, ...}`로 돌려줘서 Agent가 이유를 설명하게 합니다.
- 주문 생성, 재고 조정, 발주서 작성은 하지 않습니다.

## 실행

모든 명령은 프로젝트 최상위 폴더(`app/`과 `agent/`가 있는 곳)에서 실행합니다.

```bash
pip install -r agent/requirements.txt
cp agent/.env.example 로 .env 항목 추가 (GEMINI_API_KEY 등)

uvicorn app.main:app            # 터미널 1: STOCKFLOW API
python -m agent.cli -v          # 터미널 2: Agent (-v: 도구 호출 과정 출력)
python -m agent.cli -q "지금 발주해야 할 상품 알려줘"
```

## 테스트

```bash
python -m pytest tests/test_agent.py -q
```

실제 LLM과 API 서버 없이 실행됩니다. 도구는 가짜 API 응답으로, 그래프는 정해 둔 답을 내놓는 가짜 LLM으로 확인합니다.
LLM이 도구를 올바르게 고르는지는 이 테스트로 알 수 없어서 아래 시나리오로 직접 점검합니다.

## 점검 기록

점검 시나리오 3개를 직접 실행해 답변을 확인하고, 문제를 찾아 프롬프트(`prompts.py`)와 도구(`tools.py`)를 고치는 과정을 3라운드에 걸쳐 기록했습니다.

### 점검 시나리오와 도구 호출 변화

| 질문 | 기대하는 도구 호출 | 수정 전 | 수정 후 (1라운드) |
|---|---|---|---|
| 지금 발주해야 할 상품 알려줘 | get_replenishment | get_replenishment | get_replenishment |
| 서보 모터 다음 달 수요 어때? | search_products → get_forecast | search_products → get_forecast | search_products → get_forecast |
| 재고 부족한데 수요도 많은 상품 있어? | get_inventory → get_forecast (여러 번) | get_replenishment → get_inventory → get_forecast (2번) | get_inventory → get_replenishment → get_inventory → get_forecast (4번) |

도구 호출 순서는 맞았지만, 답변 내용에서 문제가 발견되었습니다. 이후 라운드는 질문 3 중심으로 진행했습니다.

---

### 1라운드: 근거 없는 표현 정리

**1. 시스템에 없는 메뉴를 지어냄** (질문 1)
- "해당 메뉴에서 직접 진행해 주시기 바랍니다" -> '해당 메뉴'는 시스템에 존재하지 않음

```python
# 규칙 4에 추가
어디서 하라고 안내하지 않는다.
```

**2. 서보 모터를 "예측 불가 (주문 이력 부족)"이라고 부정확하게 설명** (질문 2)
- 서버 메시지는 "주문이 있었던 주가 59%라서"였다. 이력이 짧은 게 아니라 **주문이 드문 상품이라 제외된 것**
- 이력 부족은 409 쪽 사유이고, 둘은 이유가 다름

```python
# AGENT_PROMPT 규칙 3
# 수정 전
3. 도구가 error를 돌려주면 추측으로 메우지 말고 message의 이유를 쉽게 풀어서 설명한다.
   (예: 주문이 드문 상품은 예측 대상에서 제외되어 재고 기준으로만 판단된다.)

# 수정 후
3. 도구가 error를 돌려주면 추측으로 메우지 말고 message의 이유를 쉽게 풀어서 설명한다.
   - status_code 409: 주문 이력이 부족해서 예측할 수 없는 경우
   - status_code 422: 주문이 드문 상품이라 예측 대상에서 제외된 경우 (이력 부족이라고 말하지 않는다)
   message에 있는 수치(예: 59%, 기준 80%)는 그대로 인용한다.
```

**3. 확인하지 않은 상품을 단정함** (질문 3)
- 표 제목 "수요 높음 & 품절 임박" -> 산업용 릴레이와 케이블 하네스는 `get_forecast`를 부르지 않아 2주 예상 수요가 `-`
- 수요가 높다고 확인된 적이 없는데 제목이 4개 상품을 한꺼번에 묶음

```python
# 규칙 1 뒤에 추가
도구로 확인하지 않은 항목(예: 예측을 조회하지 않은 상품)은 '미확인'으로 표시하고, 수요가 높다 같은 판단을 하지 않는다.
```

**수정 후 결과**: 질문 1의 '메뉴' 안내가 사라졌고, 질문 2는 "주문이 드문 상품" 설명과 58%/80% 수치 인용이 정확해졌습니다. 질문 3은 4개 상품 모두 `get_forecast`를 조회했습니다.

---

### 2라운드: 예측 오차와 "수요가 많다"의 기준

**1. WAPE가 답변에서 사라짐** (질문 3)
- 실제 값은 베어링 0.264, M12 0.578, 릴레이 0.623, 케이블 하네스 0.486으로, 셋은 오차가 50~60%
- 그런데 답변은 "높은 수요로 인해 품절 예상"이라고 단정
- 원인: 규칙 5가 WAPE >= 1일 때만 경고하도록 되어 있어 문턱이 너무 높았음

```python
# 규칙 5에 추가
예측을 보여줄 때는 상품마다 backtest_wape를 오차(%)로 같이 표시한다.
0.4 이상이면 '오차가 커서 참고용'이라고 덧붙이고, 1 이상이면 믿기 어렵다고 알린다.
```

**2. "수요가 많다"의 기준이 없음** (질문 3)
- 답변이 베어링과 M12를 "특히 높은 수요"라고 했지만, 베어링은 최근 평균보다 오히려 소폭 낮았음 (최근 4주 평균 880 -> 예측 주평균 약 851)
- 절대량이 커서 "높다"고 한 것으로 추정되나, 기준을 밝히지 않음

**3. 표에 근거 수치가 없음** (질문 3)
- 규칙 7의 "근거 수치를 함께 보여준다"를 지키지 못함

**수정: 증가율 계산을 LLM이 아니라 코드로 이동**
- LLM의 산수는 틀릴 수 있고, 규칙 1(숫자는 도구 결과에서만)과도 맞지 않아 `get_forecast`가 직접 계산하도록 함

```python
# agent/tools.py의 get_forecast 반환값
recent = round(sum(history) / len(history), 1) if history else None
weekly_avg = round(sum(p['quantity'] for p in forecast) / len(forecast), 1) if forecast else None
return {
    ...
    'recent_4wk_avg': recent,
    'forecast_weekly_avg': weekly_avg,
    'change_pct': round((weekly_avg / recent - 1) * 100, 1) if recent and weekly_avg is not None else None,
    'forecast': forecast,
    'forecast_total': round(sum(p['quantity'] for p in forecast), 1),
}
```

```python
# 새 규칙 8
8. '수요가 많다/늘었다' 같은 표현은 change_pct로만 판단한다.
   - change_pct가 +20% 이상일 때만 '증가'라고 말하고, 그 미만이면 '비슷하다/감소'로 쓴다. None이면 판단하지 않는다.
   - 예측을 보여주는 표에는 recent_4wk_avg, forecast_weekly_avg, change_pct를 함께 넣는다.
   - 일부 상품만 해당하면 소제목·문장에 그 상품명만 쓰고, 전체를 일반화하지 않는다.
```

**수정 후 결과**: 질문 3에서 `get_inventory`가 0건이라는 결과만 보고 답변이 끝나버렸습니다. 예측 값은 아예 조회되지 않아 이번 수정은 검증하지 못했고, 3라운드에서 원인을 해결했습니다.

```text
현재 시스템 기준 재주문 수치 이하로 **재고가 부족한 상품은 없습니다** (0건).

추가로 전체 재고 현황이나 발주 추천 목록이 필요하시면 말씀해 주세요.
```

---

### 3라운드: 도구 결과가 0건이면 멈추는 문제

**문제**: `get_inventory`가 0건이면 거기서 답변이 끝남 (질문 3)
- 질문의 핵심은 "재고 부족 **+ 수요 많음**"인데, 모델이 "재고 부족 = 재주문점 이하"로만 해석하고 수요는 확인하지 않음
- 모델의 도구 선택은 실행마다 달라질 수 있어, 이전에 잘 풀린 건 우연일 수 있었음

```python
# 새 규칙 9
9. '재고 부족'은 두 가지 기준으로 본다.
   - 재주문점 이하: get_inventory(low_stock_only=true)
   - 수요 대비 품절 임박: get_replenishment의 예상 품절일, status(urgent/order_now)
   재고 부족과 수요를 함께 묻는 질문은 get_inventory가 0건이어도
   get_replenishment를 확인하고, 해당 상품의 get_forecast로 수요를 확인한 뒤 답한다.
   두 기준 중 어느 쪽에 해당하는지 구분해서 말한다.
   사용자가 요청한 조건을 한 도구의 결과가 0건이라는 이유로 확인하지 않고 끝내지 않는다.
```

**수정 후 결과** (질문 3)
- "재주문점 이하는 없지만, 수요 대비 품절 임박 상품은 있다"로 두 기준을 구분해 답변
- `get_forecast`가 반환한 `change_pct`(M12 +30.1%, 산업용 릴레이 +54.8%, 케이블 하네스 +21.7%, 베어링 -3.3%)가 그대로 표에 표시됨
- 3개 상품은 WAPE가 40% 이상이라 "오차가 커서 참고용"이 함께 표시됨

| 질문 | 기대하는 도구 호출 | 실제 결과 |
|---|---|---|
| 재고 부족한데 수요도 많은 상품 있어? | get_inventory → get_replenishment → get_forecast (여러 번) | get_inventory → get_replenishment → get_inventory → get_forecast (4번) ← 수정 후 1라운드와 동일하게 적혀 있음, 실행 로그로 확인 필요 |

---

### 결론

질문 3에서 두 기준 구분, 증가율 표시, WAPE 경고가 모두 확인되었습니다.

## 알려진 한계

- 무료 등급 LLM은 호출 한도가 작습니다. 확인한 프로젝트 기준으로 Gemini 3.6 Flash는 하루 20회, 분당 5회였고, planner와 도구 호출이 많은 질문은 LLM을 여러 번 부르기 때문에 429가 나거나 503/504가 날 수 있습니다.
- 모델에 따라 도구를 부르는 범위가 달라질 수 있습니다 (같은 질문에도 어떤 모델은 `get_inventory`만 부르고 끝냄).
- WAPE가 40% 이상인 상품은 참고용으로만 표시합니다. 일부 상품은 증가율이 예측 오차보다 작아 "증가"로 단정하기 어렵습니다.
- 예측 첫 호출은 상품별 모델 학습 때문에 느릴 수 있습니다 (`API_TIMEOUT`).
- 대화 기록은 CLI 프로세스 메모리에만 유지됩니다.
- 품절 임박 상품이 증가율 기준에 밀려 표에서 빠질 수 있습니다.
- 증가율이 WAPE보다 작아도 "증가"로 표시될 수 있습니다.
- 표 열 이름에 영문 필드명이 노출될 수 있습니다.
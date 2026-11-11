"""
STOCKFLOW API 호출 래퍼

예외를 던지지 않고 에러도 dict로 돌려준다.
→ Agent가 "이력 부족(409)", "예측 제외 상품(422)" 같은 상황 설명 가능
"""
import requests
from agent import config

def _detail_to_text(response: requests.Response) -> str:
    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        return response.text[:300]
    return detail if isinstance(detail, str) else str(detail)[:300]

def get(path: str, params: dict | None=None):
    """GET 요청. 성공하면 JSON 그대로, 실패하면 {"error": True, ...} 반환."""
    try:
        response = requests.get(
            f'{config.API_BASE_URL}{path}',
            params=params,
            timeout=config.API_TIMEOUT
        )
    except requests.RequestException as exc:
        return {
            'error':True,
            'status_code':None,
            'message':f'API 서버에 연결하지 못했습니다 ({config.API_BASE_URL}). 서버가 켜져 있는지 확인하세요.',
            'detail':str(exc)[:200]
        }

    if response.status_code >= 400:
        return {
            'error':True,
            'status_code':response.status_code,
            'message':_detail_to_text(response)
        }
    return response.json()
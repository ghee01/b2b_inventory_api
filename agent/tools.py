"""
Agent가 쓰는 도구 4개. 모두 조회 전용이다.

원칙
- API 응답을 그대로 LLM에 넘기지 않고 필요한 값만 추린다 (토큰 절약 + 답변 정확도).
- 실패는 {"error": True, ...}로 돌려준다 (api_client 참고).
"""
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from agent import api_client

MAX_ROWS = 30

class SearchProductsInput(BaseModel):
    keyword: str = Field(description="상품명 또는 SKU의 일부. 예: '서보', 'P-006'")

class InventoryInput(BaseModel):
    low_stock_only: bool = Field(
        default=False,
        description='true면 재주문 기준 이하인 재고 부족 상품만 조회'
    )

class ForecastInput(BaseModel):
    product_id: int = Field(description='상품 ID. 모르면 search_products로 먼저 찾을 것')
    weeks: int = Field(default=4, ge=1, le=12, description='앞으로 몇 주를 예측할지')

class ReplenishmentInput(BaseModel):
    needs_order_only: bool = Field(
        default=False,
        description='true면 발주가 필요한(urgent, order_now) 상품만 조회'
    )
    lead_time_days: int = Field(
        default=7, ge=0, le=28,
        description='발주 후 입고까지 걸리는 일수'
    )
    cover_days: int = Field(
        default=14, ge=1, le=28,
        description='이번 발주로 추가 확보할 재고 일수'
    )

@tool(args_schema=SearchProductsInput)
def search_products(keyword: str):
    """
    상품명/SKU로 상품을 검색해 product_id, SKU, 현재 재고를 찾는다.
    사용자가 상품을 이름으로 말했을 때 다른 도구를 쓰기 전에 먼저 호출한다.
    """
    data = api_client.get('/products', {'search':keyword, 'limit':10})
    if isinstance(data, dict):  # 에러
        return data
    if not data:
        return {'found':0, 'message':f'"{keyword}"와 일치하는 상품이 없습니다.'}
    return {
        'found':len(data),
        'products':[
            {
                'product_id':p['id'],
                'sku':p['sku'],
                'name':p['name'],
                'stock_quantity':p['stock_quantity'],
                'reorder_point':p['reorder_point']
            }
            for p in data
        ]
    }

@tool(args_schema=InventoryInput)
def get_inventory(low_stock_only: bool = False):
    """현재 재고 현황을 조회한다. low_stock_only=true면 재주문 기준 이하인 상품만 나온다."""
    data = api_client.get('/inventory', {'low_stock_only':low_stock_only})
    if isinstance(data, dict):
        return data
    return {
        'count':len(data),
        'items':[
            {
                'product_id':i['product_id'],
                'sku':i['sku'],
                'name':i['name'],
                'quantity':i['quantity'],
                'reorder_point':i['reorder_point'],
                'needs_reorder':i['needs_reorder']
            }
            for i in data[:MAX_ROWS]
        ]
    }

@tool(args_schema=ForecastInput)
def get_forecast(product_id: int, weeks: int = 4):
    """
    상품 하나의 주간 수요 예측을 조회한다 (상품별 RandomForest 모델).
    주문이 드문 상품이나 이력이 부족하면 예측 대상이 아니라는 에러가 반환된다.
    """
    data = api_client.get(
        f'/forecasts/products/{product_id}',
        {'weeks':weeks, 'history_weeks':4}
    )
    if 'error' in data:
        return data

    history = [p['quantity'] for p in data['history']]
    forecast = [
        {'week_start':p['week_start'], 'quantity':round(p['quantity'], 1)}
        for p in data['forecast']
    ]
    recent = round(sum(history) / len(history), 1) if history else None
    weekly_avg = round(sum(p['quantity'] for p in forecast) / len(forecast), 1) if forecast else None
    return {
        'product_id':data['product_id'],
        'sku':data['sku'],
        'name':data['name'],
        'model':data['model'],
        'backtest_wape':data['backtest_wape'],
        'active_week_ratio':data['active_week_ratio'],
        'recent_4wk_avg':round(sum(history) / len(history), 1) if history else None,
        'forecast_weekly_avg': weekly_avg,
        'change_pct': round((weekly_avg / recent - 1) * 100, 1) if recent and weekly_avg is not None else None,
        'forecast':forecast,
        'forecast_total':round(sum(p['quantity'] for p in forecast), 1)
    }

@tool(args_schema=ReplenishmentInput)
def get_replenishment(
    needs_order_only: bool = False, lead_time_days: int = 7, cover_days: int = 14
):
    """
    수요 예측과 현재 재고를 결합한 발주 추천을 조회한다.
    상품별 상태(urgent/order_now/ok), 예상 품절일, 발주 기한, 추천 발주량이 나온다.
    조회만 하며 실제 발주서는 만들지 않는다.
    """
    data = api_client.get(
        '/replenishment',
        {
            'needs_order_only':needs_order_only,
            'lead_time_days':lead_time_days,
            'cover_days':cover_days
        }
    )
    if 'error' in data:
        return data
    keep = (
        'product_id', 'sku', 'name', 'method', 'status', 'current_stock',
        'stockout_date', 'order_by_date', 'recommended_qty', 'reorder_level', 'note'
    )
    return {
        'as_of':data['as_of'],
        'lead_time_days':data['lead_time_days'],
        'cover_days':data['cover_days'],
        'count':len(data['items']),
        'items':[{k: item.get(k) for k in keep} for item in data['items'][:MAX_ROWS]]
    }

TOOLS = [search_products, get_inventory, get_forecast, get_replenishment]
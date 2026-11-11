"""Agent 설정. 값은 환경변수(.env)에서 읽는다."""
import os
from dotenv import load_dotenv

load_dotenv()

# STOCKFLOW(FastAPI) 주소. Docker Compose 안에서는 http://api:8000
API_BASE_URL = os.getenv('STOCKFLOW_API_URL', 'http://localhost:8000').rstrip('/')

# 예측 첫 호출은 상품별 모델을 학습해서 오래 걸릴 수 있다.
API_TIMEOUT = float(os.getenv('API_TIMEOUT', '120'))

# 모델 이름은 바뀔 수 있으니 코드에 박지 말고 환경변수로 바꾼다.
# AI Studio에서 현재 무료로 쓸 수 있는 모델 이름을 확인해서 .env에 넣을 것.
GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-3.5-flash')

# langchain-google-genai는 GOOGLE_API_KEY를 읽는다. GEMINI_API_KEY로 넣어도 되게 맞춰 준다.
_key = os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY')
if _key:
    os.environ['GOOGLE_API_KEY'] = _key

# planner는 LLM 호출이 1번 더 든다. 무료 등급은 분당 호출 수가 적어서 끌 수 있게 했다.
USE_PLANNER = os.getenv('USE_PLANNER', 'true').lower() in ('1', 'true', 'yes')

# 도구 호출 루프 최대 횟수 (무한 반복 방지)
MAX_AGENT_STEPS = int(os.getenv('MAX_AGENT_STEPS', '8'))
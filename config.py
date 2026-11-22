import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MODELS_FOLDER = os.path.join(BASE_DIR, 'kobold_ai_models')
KOBOLDCPP_EXE = os.path.join(BASE_DIR, 'koboldcpp.exe')

KOBOLD_API_PORT = 5001
KOBOLD_API_URL = f"http://localhost:{KOBOLD_API_PORT}/api/v1/generate"

FLASK_HOST = '127.0.0.1'
FLASK_PORT = 5000

DEFAULT_GENERATION_PARAMS = {
    "max_length": 80,
    "temperature": 0.7,
    "top_p": 0.9,
    "rep_pen": 1.1,
}
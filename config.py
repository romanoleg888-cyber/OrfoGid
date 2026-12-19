import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MODELS_FOLDER = os.path.join(BASE_DIR, 'kobold_ai_models')
KOBOLDCPP_EXE = os.path.join(BASE_DIR, 'koboldcpp.exe')

KOBOLD_API_PORT = 5001
KOBOLD_API_URL = f"http://localhost:{KOBOLD_API_PORT}/api/v1/chat/completions"

FLASK_HOST = '127.0.0.1'
FLASK_PORT = 5000

DEFAULT_CPU_ONLY = True
DEFAULT_GPULAYERS = 0
DEFAULT_CONTEXTSIZE = 4096
DEFAULT_THREADS = 0

DEFAULT_GENERATION_PARAMS = {
    "max_tokens": 1500,
    "temperature": 0.05,
    "top_p": 0.9,
    "repeat_penalty": 1.05,
    "stop": ["<|eot_id|>", "<|end_of_text|>", "<|end_of_turn|>", "<|im_end|>"]
}

import subprocess
import sys
import time
import os
import requests
from config import KOBOLDCPP_EXE, KOBOLD_API_PORT, MODELS_FOLDER


class KoboldManager:
    def __init__(self):
        self.process = None
        self.current_model = None

    def get_available_models(self):
        if not os.path.exists(MODELS_FOLDER):
            return []
        return [f for f in os.listdir(MODELS_FOLDER) if f.endswith('.gguf')]

    def start_model(self, model_name):
        model_path = os.path.join(MODELS_FOLDER, model_name)
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Модель {model_path} не найдена")

        self.stop()

        cmd = [
            KOBOLDCPP_EXE,
            "--model", model_path,
            "--port", str(KOBOLD_API_PORT),
            "--host", "127.0.0.1",
            "--usecublas", "0",
            "--gpulayers", "0",
            "--contextsize", "4096",
            "--nommap",
            "--unbantoken"
        ]

        if sys.platform.startswith('win'):
            self.process = subprocess.Popen(
                cmd,
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
        else:
            self.process = subprocess.Popen(cmd)

        self.current_model = model_name

        for _ in range(30):
            if self.is_api_ready():
                return True
            time.sleep(1)

        raise TimeoutError("KoboldCPP не запустился за 30 секунд")

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.process = None
            self.current_model = None

    def is_api_ready(self):
        try:
            r = requests.get(f"http://localhost:{KOBOLD_API_PORT}/api/v1/model", timeout=2)
            return r.status_code == 200
        except:
            return False

    def get_status(self):
        if self.process is None:
            return 'stopped'
        poll = self.process.poll()
        if poll is None:
            return 'running'
        return f'stopped (exit code {poll})'
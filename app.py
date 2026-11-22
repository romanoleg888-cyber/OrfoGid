import os
import re
import json
import io
import difflib
import subprocess
import sys
import requests
from flask import Flask, request, jsonify, render_template, send_file

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KOBOLD_API_PORT = 5001
KOBOLD_API_URL = f"http://localhost:{KOBOLD_API_PORT}/api/v1/generate"
MODELS_FOLDER = os.path.join(BASE_DIR, 'kobold_ai_models')
KOBOLDCPP_EXE = os.path.join(BASE_DIR, 'koboldcpp.exe')

CORRECTOR_PROMPT = """<|begin_of_text|><|start_header_id|>system<|end_header_id|>
Ты — корректор русской орфографии. Ты исправляешь ТОЛЬКО орфографические ошибки: неправильные буквы в слове.
Ты НЕ заменяешь слова на синонимы, НЕ переставляешь, НЕ переписываешь предложения, НЕ меняешь формы слов, если они уже правильные.
Примеры правильных правок: карова → корова, шол → шёл, сабака → собака.
Примеры ЗАПРЕЩЁННЫХ правок: шол → ходил, прахожих → пешеходов, картошкай → картофель.
Верни ответ СТРОГО в виде JSON-массива:
[{"ошибка": "карова", "исправление": "корова"}]
Если ошибок нет — верни ровно: []
<|eot_id|><|start_header_id|>user<|end_header_id|>
{TEXT}
<|eot_id|><|start_header_id|>assistant<|end_header_id|>
"""

CORRECTOR_PARAMS = {
    "max_length": 1500,
    "temperature": 0.05,
    "top_p": 0.9,
    "rep_pen": 1.1,
    "stop": ["<|eot_id|>", "<|end_of_text|>"]
}

kobold_process = None
current_model_name = ""


@app.route('/')
def index():
    models = []
    if os.path.exists(MODELS_FOLDER):
        models = sorted([f for f in os.listdir(MODELS_FOLDER) if f.endswith('.gguf')])

    kobold_ready = False
    try:
        r = requests.get(f"http://localhost:{KOBOLD_API_PORT}/api/v1/model", timeout=1)
        if r.status_code == 200:
            kobold_ready = True
    except:
        pass

    return render_template('index.html',
                           models=models,
                           kobold_ready=kobold_ready,
                           current_model=current_model_name)


@app.route('/api/start_model', methods=['POST'])
def start_model():
    global kobold_process, current_model_name
    data = request.get_json()
    model_name = data.get('model', '').strip()
    gpulayers = int(data.get('gpulayers', 0))
    cpu_only = data.get('cpu_only', True)
    contextsize = int(data.get('contextsize', 4096))

    if not model_name:
        return jsonify({'error': 'Модель не указана'}), 400

    model_path = os.path.join(MODELS_FOLDER, model_name)
    if not os.path.exists(model_path):
        return jsonify({'error': 'Файл модели не найден'}), 400

    if kobold_process and kobold_process.poll() is None:
        kobold_process.terminate()
        try:
            kobold_process.wait(timeout=3)
        except:
            kobold_process.kill()
        kobold_process = None

    cmd = [
        KOBOLDCPP_EXE,
        "--model", model_path,
        "--port", str(KOBOLD_API_PORT),
        "--host", "127.0.0.1",
        "--usecublas", "normal",
        "--gpulayers", str(gpulayers),
        "--contextsize", str(contextsize),
        "--nommap",
        "--highpriority"
    ]
    if cpu_only:
        cmd.extend(["--gpulayers", "0", "--usecublas", "0"])

    bat_content = '@echo off\n'
    bat_content += ' '.join(f'"{arg}"' if ' ' in arg else arg for arg in cmd) + '\npause'
    bat_path = os.path.join(os.path.dirname(__file__), '_start_kobold.bat')
    with open(bat_path, 'w', encoding='utf-8') as f:
        f.write(bat_content)

    try:
        if sys.platform.startswith('win'):
            kobold_process = subprocess.Popen(
                ['cmd', '/c', bat_path],
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
        else:
            kobold_process = subprocess.Popen(['sh', bat_path])
        current_model_name = model_name
        return jsonify({'status': 'ok', 'message': f'{model_name} запущена (GPU={gpulayers}, ctx={contextsize})'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/stop_model', methods=['POST'])
def stop_model():
    global kobold_process, current_model_name

    if kobold_process and kobold_process.poll() is None:
        if sys.platform.startswith('win'):
            subprocess.call(
                ['taskkill', '/F', '/T', '/PID', str(kobold_process.pid)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        else:
            kobold_process.terminate()
            try:
                kobold_process.wait(timeout=3)
            except:
                kobold_process.kill()

    kobold_process = None
    current_model_name = ''

    if sys.platform.startswith('win'):
        subprocess.call(
            ['taskkill', '/F', '/IM', 'koboldcpp.exe'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    return jsonify({'status': 'ok'})


@app.route('/api/status')
def api_status():
    ready = False
    model = current_model_name
    try:
        r = requests.get(f"http://localhost:{KOBOLD_API_PORT}/api/v1/model", timeout=1)
        if r.status_code == 200:
            ready = True
            if not model:
                model = r.json().get('result', '').rsplit('/', 1)[-1]
    except:
        pass
    return jsonify({'ready': ready, 'model': model})


@app.route('/check', methods=['POST'])
def check_text():
    text = ""
    if 'file' in request.files and request.files['file'].filename:
        f = request.files['file']
        name = f.filename.lower()
        if name.endswith('.txt'):
            text = f.read().decode('utf-8', errors='ignore')
        elif name.endswith('.docx'):
            try:
                from docx import Document
                doc = Document(f)
                text = "\n".join(p.text for p in doc.paragraphs)
            except Exception as e:
                return jsonify({'error': f'Не удалось прочитать .docx: {e}'}), 400
        else:
            return jsonify({'error': 'Поддерживаются только .txt и .docx'}), 400
    else:
        data = request.get_json(silent=True) or {}
        text = data.get('text', '')

    if not text.strip():
        return jsonify({'error': 'Пустой текст'}), 400

    try:
        r = requests.get(f"http://localhost:{KOBOLD_API_PORT}/api/v1/model", timeout=2)
        if r.status_code != 200:
            return jsonify({'error': 'Нейросеть не запущена'}), 503
    except:
        return jsonify({'error': 'Нейросеть недоступна'}), 503

    paragraphs = [p for p in text.split('\n') if p.strip()]
    all_errors = []

    for p in paragraphs:
        prompt = CORRECTOR_PROMPT.replace("{TEXT}", p)
        try:
            r = requests.post(KOBOLD_API_URL,
                              json={"prompt": prompt, **CORRECTOR_PARAMS},
                              timeout=180)
            r.raise_for_status()
            result = r.json()
            raw = result['results'][0]['text'].strip()
        except Exception:
            app.logger.exception("KoboldCpp generation request failed")
            return jsonify({'error': 'Не удалось обработать текст моделью KoboldCpp'}), 502

        for marker in ["<|eot_id|>", "<|end_of_text|>", "<|start_header_id|>"]:
            if marker in raw:
                raw = raw.split(marker)[0]

        for candidate in parse_json_errors(raw):
            source_word = candidate['ошибка']
            if re.search(r'\b' + re.escape(source_word) + r'\b', p, flags=re.IGNORECASE):
                all_errors.append(candidate)

    errors = dedupe_errors(all_errors)
    corrected = apply_errors(text, errors)

    return jsonify({
        'text': text,
        'corrected': corrected,
        'errors': errors
    })


def parse_json_errors(raw):
    errors = []
    try:
        start = raw.find('[')
        end = raw.rfind(']')
        if start == -1 or end == -1:
            return errors

        data = json.loads(raw[start:end + 1])

        for item in data:
            if not isinstance(item, dict):
                continue
            o = str(item.get('ошибка', '')).strip()
            c = str(item.get('исправление', '')).strip()

            if not o or not c:
                continue
            if o.lower() == c.lower():
                continue
            if ' ' in o or ' ' in c:
                continue
            if len(c) > 25 or len(o) > 25:
                continue

            ratio = difflib.SequenceMatcher(None, o.lower(), c.lower()).ratio()
            if ratio < 0.6:
                continue

            errors.append({'ошибка': o, 'исправление': c})
    except:
        pass
    return errors


def dedupe_errors(errors):
    seen = set()
    result = []
    for e in errors:
        # Keep one suggestion per source word. The model can return several
        # competing replacements for the same typo in one response.
        key = e['ошибка'].casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(e)
    return result


def apply_errors(text, errors):
    result = text
    for err in errors:
        o = err['ошибка']
        c = err['исправление']
        if not o or not c or o.casefold() == c.casefold():
            continue

        def preserve_case(match):
            original = match.group(0)
            if original.isupper():
                return c.upper()
            if original[:1].isupper():
                return c[:1].upper() + c[1:]
            return c

        result = re.sub(
            r'\b' + re.escape(o) + r'\b',
            preserve_case,
            result,
            flags=re.IGNORECASE
        )
    return result


@app.route('/download', methods=['POST'])
def download():
    data = request.get_json()
    fixed_text = data.get('text', '')
    fmt = data.get('format', 'txt')

    if fmt == 'txt':
        buf = io.BytesIO(fixed_text.encode('utf-8'))
        buf.seek(0)
        return send_file(buf, as_attachment=True,
                         download_name='fixed.txt',
                         mimetype='text/plain')
    elif fmt == 'docx':
        try:
            from docx import Document
        except ImportError:
            return jsonify({'error': 'python-docx не установлен'}), 500
        doc = Document()
        for line in fixed_text.split('\n'):
            doc.add_paragraph(line)
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        return send_file(
            buf,
            as_attachment=True,
            download_name='fixed.docx',
            mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        )

    return jsonify({'error': 'Неизвестный формат'}), 400


if __name__ == '__main__':
    print("ОрфоГид готов к работе")
    app.run(host='127.0.0.1', port=5000, debug=False)
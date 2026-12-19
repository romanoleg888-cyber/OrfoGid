import os
import re
import json
import io
import difflib
import subprocess
import sys
import requests
from functools import lru_cache
from flask import Flask, request, jsonify, render_template, send_file
from spellchecker import SpellChecker
import pymorphy3

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KOBOLD_API_PORT = 5001
KOBOLD_CHAT_URL = f"http://localhost:{KOBOLD_API_PORT}/api/v1/chat/completions"
KOBOLD_GEN_URL = f"http://localhost:{KOBOLD_API_PORT}/api/v1/generate"
KOBOLD_MODEL_URL = f"http://localhost:{KOBOLD_API_PORT}/api/v1/model"
MODELS_FOLDER = os.path.join(BASE_DIR, 'kobold_ai_models')
KOBOLDCPP_EXE = os.path.join(BASE_DIR, 'koboldcpp.exe')

spell = SpellChecker(language='ru')
morph = pymorphy3.MorphAnalyzer()

WORD_RE = re.compile(r'[А-Яа-яЁё]+')
CYR_RE = re.compile(r'^[А-Яа-яЁё\-]+$')

DEFAULT_PASSES = 3
MAX_PASSES = 5
PASS_TEMPERATURES = [0.0, 0.2, 0.4, 0.5, 0.5]
CHUNK_MAX_CHARS = 600

BAD_CANDIDATES = {
    'какова', 'такова', 'какой', 'какая', 'какое', 'какие', 'каков', 'таков',
    'каковы', 'таковы', 'сколько', 'столько', 'несколько'
}
DICT_OVERRIDES = {}



def _norm(word: str) -> str:
    return word.lower().replace('ё', 'е')

ALPHABET = 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя'
HUSH = set('жшчщц')


@lru_cache(maxsize=65536)
def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(
                prev[j] + 1,
                cur[j - 1] + 1,
                prev[j - 1] + (ca != cb)
            ))
        prev = cur
    return prev[-1]


def edit1_variants(word: str):
    w = word.lower()
    n = len(w)
    for i in range(n):
        for ch in ALPHABET:
            if ch != w[i]:
                yield w[:i] + ch + w[i + 1:]
        if n > 3:
            yield w[:i] + w[i + 1:]
    for i in range(n + 1):
        for ch in ALPHABET:
            yield w[:i] + ch + w[i:]


def yo_bonus(orig: str, cand: str) -> int:
    """0, если кандидат ставит ё там, где в оригинале о после шипящей."""
    o = orig.lower()
    c = cand.lower()
    if len(o) != len(c):
        return 1
    for i, (a, b) in enumerate(zip(o, c)):
        if a == 'о' and b == 'ё' and i > 0 and o[i - 1] in HUSH:
            return 0
    return 1

KNOWN_GOOD_NORMS = {_norm(v) for v in DICT_OVERRIDES.values()}


@lru_cache(maxsize=16384)
def is_known_word_form(word: str) -> bool:
    """True, если слово — валидная словоформа русского языка (из словаря pymorphy3)."""
    w = word.lower().replace('ё', 'е')
    if len(w) < 2 or not CYR_RE.fullmatch(w):
        return False
    for p in morph.parse(w):
        if p.is_known:
            return True
    return False


CORRECTOR_SYSTEM = """Ты — корректор русской орфографии. Твоя единственная задача — исправлять неправильные буквы внутри слов.

ЖЁСТКИЕ ПРАВИЛА:
1. НЕ меняй грамматическую форму слова: падеж, число, род, время, лицо. Если слово написано без ошибок в данной форме — оставь его как есть, даже если другая форма встречается чаще.
2. НЕ заменяй слова на синонимы, НЕ переставляй слова, НЕ переписывай предложения.
3. НЕ меняй пунктуацию, если она верна.
4. Если сомневаешься — не трогай слово.
5. Меняй ТОЛЬКО буквы внутри одного слова.

Примеры правильных правок: карова → корова, сабака → собака, молако → молоко, машына → машина, школлу → школу, учиник → ученик, интерестный → интересный, обезательно → обязательно, жыраф → жираф, свежый → свежий, зделал → сделал, пажалуйста → пожалуйста, превет → привет, вагзал → вокзал, севодня → сегодня, расказала → рассказала, девчёнка → девчонка, забар → забор, инжыниром → инженером, дарага → дорога.

Примеры ЗАПРЕЩЁННЫХ правок: урока → урок, лугу → луг, рюкзаком → рюкзак, калитки → клетки, бутылкам → бутылка, лаяла → лайла, знакомого → знакомое, короткую → короткий, русского → мужского, паслась → послать, вечером → вечере, у ворот → у ворота.

Верни ответ СТРОГО в виде JSON-массива без пояснений и без markdown:
[{"ошибка": "карова", "исправление": "корова"}]

Если ошибок нет — верни ровно: []"""

CORRECTOR_PARAMS = {
    "max_tokens": 1500,
    "temperature": 0.05,
    "top_p": 0.9,
    "repeat_penalty": 1.05,
    "stop": ["<|eot_id|>", "<|end_of_text|>", "<|end_of_turn|>", "<|im_end|>"]
}

kobold_process = None
current_model_name = ""


def _freq(cand: str) -> int:
    try:
        return spell.word_frequency[cand]
    except KeyError:
        return 0


def dict_candidates(paragraph: str):
    out = []
    for m in WORD_RE.finditer(paragraph):
        w = m.group(0)
        if len(w) < 3:
            continue
        if w[0].isupper():
            before = paragraph[:m.start()].rstrip()
            if before and before[-1] not in '.!?\n"»':
                continue
        lw = _norm(w)
        if is_known_word_form(w):
            continue

        candidates = set()
        for c in (spell.candidates(lw) or []):
            if c and c != lw:
                candidates.add(c.lower())
        for v in edit1_variants(w.lower()):
            if v != w.lower():
                candidates.add(v)

        best = None
        best_key = None
        for cand in candidates:
            cand_l = cand.lower()
            if cand_l in BAD_CANDIDATES:
                continue
            if not (is_known_word_form(cand_l) or cand_l in spell):
                continue
            d = levenshtein(lw, _norm(cand_l))
            if d == 0 or d > 2:
                continue

            freq = 0
            for key in (cand_l, _norm(cand_l)):
                try:
                    freq = max(freq, spell.word_frequency[key])
                except KeyError:
                    pass
            if not freq:
                for p in morph.parse(cand_l):
                    if p.is_known:
                        lemma = p.normal_form
                        for key in (lemma, _norm(lemma)):
                            try:
                                freq = max(freq, spell.word_frequency[key])
                            except KeyError:
                                pass
                        break

            ratio = difflib.SequenceMatcher(None, lw, _norm(cand_l)).ratio()
            key = (d, yo_bonus(w, cand_l), -freq, -ratio)
            if best_key is None or key < best_key:
                best_key = key
                best = cand_l

        if best:
            out.append({'ошибка': w, 'исправление': best})
    return out


def merge_errors(llm_errors, dict_errors):
    merged = {}
    for e in llm_errors:
        merged[e['ошибка'].casefold()] = {
            'ошибка': e['ошибка'], 'исправление': e['исправление']
        }
    for e in dict_errors:
        k = e['ошибка'].casefold()
        if k not in merged:
            merged[k] = {
                'ошибка': e['ошибка'], 'исправление': e['исправление']
            }
    return list(merged.values())


def split_into_chunks(text: str, max_chars: int = CHUNK_MAX_CHARS):
    chunks = []
    for para in text.split('\n'):
        para = para.strip()
        if not para:
            continue
        if len(para) <= max_chars:
            chunks.append(para)
        else:
            sentences = re.split(r'(?<=[.!?…])\s+', para)
            current = ""
            for sent in sentences:
                if current and len(current) + len(sent) + 1 > max_chars:
                    chunks.append(current.strip())
                    current = sent
                else:
                    current = (current + " " + sent).strip() if current else sent
            if current:
                chunks.append(current.strip())
    return chunks


def _pass_temperature(i: int) -> float:
    if i < len(PASS_TEMPERATURES):
        return PASS_TEMPERATURES[i]
    return PASS_TEMPERATURES[-1]


def call_llm(paragraph: str, dict_hits, temperature: float = None):
    hints = ""
    if dict_hits:
        pairs = ", ".join(f"{h['ошибка']} → {h['исправление']}" for h in dict_hits)
        hints = f"Подозрительные слова (проверь каждое обязательно): {pairs}\n\n"
    user_msg = hints + paragraph

    params = dict(CORRECTOR_PARAMS)
    if temperature is not None:
        params['temperature'] = temperature

    payload = {
        "messages": [
            {"role": "system", "content": CORRECTOR_SYSTEM},
            {"role": "user", "content": user_msg}
        ],
        **params
    }
    try:
        r = requests.post(KOBOLD_CHAT_URL, json=payload, timeout=600)
        if r.status_code == 200:
            data = r.json()
            return data['choices'][0]['message']['content'].strip()
        app.logger.warning("chat completions returned %s, falling back to generate", r.status_code)
    except Exception as e:
        app.logger.warning("chat completions failed: %s, falling back to generate", e)

    fallback_prompt = (
        "<|begin_of_text|><|start_header_id|>system<|end_header_id|>\n"
        + CORRECTOR_SYSTEM
        + "<|eot_id|><|start_header_id|>user<|end_header_id|>\n"
        + user_msg
        + "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n"
    )
    gen_payload = {
        "prompt": fallback_prompt,
        "max_length": params["max_tokens"],
        "temperature": params["temperature"],
        "top_p": params["top_p"],
        "rep_pen": params["repeat_penalty"],
        "stop": params["stop"]
    }
    r = requests.post(KOBOLD_GEN_URL, json=gen_payload, timeout=600)
    r.raise_for_status()
    return r.json()['results'][0]['text'].strip()


def _strip_markers(raw: str) -> str:
    for marker in ["<|eot_id|>", "<|end_of_text|>", "<|start_header_id|>",
                   "<|end_of_turn|>", "<|im_end|>", "<|im_start|>"]:
        if marker in raw:
            raw = raw.split(marker)[0]
    return raw.strip()


@app.route('/')
def index():
    models = []
    if os.path.exists(MODELS_FOLDER):
        models = sorted([f for f in os.listdir(MODELS_FOLDER) if f.endswith('.gguf')])

    kobold_ready = False
    try:
        r = requests.get(KOBOLD_MODEL_URL, timeout=1)
        if r.status_code == 200:
            kobold_ready = True
    except:
        pass

    return render_template('index.html',
                           models=models,
                           kobold_ready=kobold_ready,
                           current_model=current_model_name)


def _build_kobold_cmd(model_path, gpulayers=0, contextsize=4096, threads=0, cpu_only=True):
    cmd = [
        KOBOLDCPP_EXE,
        "--model", model_path,
        "--port", str(KOBOLD_API_PORT),
        "--host", "127.0.0.1",
        "--contextsize", str(contextsize),
        "--smartcontext",
        "--jinja",
    ]
    if cpu_only:
        cmd += ["--usecpu", "--gpulayers", "0"]
        if threads and threads > 0:
            cmd += ["--threads", str(threads)]
    else:
        cmd += ["--usecuda", "--gpulayers", str(gpulayers)]
    return cmd


@app.route('/api/start_model', methods=['POST'])
def start_model():
    global kobold_process, current_model_name
    data = request.get_json()
    model_name = data.get('model', '').strip()
    gpulayers = int(data.get('gpulayers', 0))
    cpu_only = data.get('cpu_only', True)
    contextsize = int(data.get('contextsize', 4096))
    threads = int(data.get('threads', 0))

    if not model_name:
        return jsonify({'error': 'Модель не указана'}), 400

    model_path = os.path.join(MODELS_FOLDER, model_name)
    if not os.path.exists(model_path):
        return jsonify({'error': 'Файл модели не найден'}), 400

    if kobold_process and kobold_process.poll() is None:
        kobold_process.terminate()
        try:
            kobold_process.wait(timeout=5)
        except:
            kobold_process.kill()
        kobold_process = None

    cmd = _build_kobold_cmd(model_path, gpulayers, contextsize, threads, cpu_only)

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
        return jsonify({'status': 'ok', 'message': f'{model_name} запущена (CPU={cpu_only}, ctx={contextsize})'})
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
                kobold_process.wait(timeout=5)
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

@app.route('/api/reset', methods=['POST'])
def api_reset():
    is_known_word_form.cache_clear()
    return jsonify({'status': 'ok'})

@app.route('/api/status')
def api_status():
    ready = False
    model = current_model_name
    try:
        r = requests.get(KOBOLD_MODEL_URL, timeout=1)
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
    passes = DEFAULT_PASSES

    if 'file' in request.files and request.files['file'].filename:
        f = request.files['file']
        try:
            passes = int(request.form.get('passes', DEFAULT_PASSES))
        except (ValueError, TypeError):
            passes = DEFAULT_PASSES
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
        try:
            passes = int(data.get('passes', DEFAULT_PASSES))
        except (ValueError, TypeError):
            passes = DEFAULT_PASSES

    passes = max(1, min(passes, MAX_PASSES))

    if not text.strip():
        return jsonify({'error': 'Пустой текст'}), 400

    try:
        r = requests.get(KOBOLD_MODEL_URL, timeout=2)
        if r.status_code != 200:
            return jsonify({'error': 'Нейросеть не запущена'}), 503
    except:
        return jsonify({'error': 'Нейросеть недоступна'}), 503

    chunks = split_into_chunks(text)
    all_errors = []

    for chunk in chunks:
        dict_hits = dict_candidates(chunk)
        passes_results = []

        for i in range(passes):
            temp = _pass_temperature(i)
            try:
                raw = call_llm(chunk, dict_hits, temperature=temp)
            except Exception as e:
                app.logger.warning("Chunk pass %d failed: %s", i, e)
                continue

            raw = _strip_markers(raw)
            pass_errors = []
            for candidate in parse_json_errors(raw):
                if re.search(r'\b' + re.escape(candidate['ошибка']) + r'\b',
                             chunk, flags=re.IGNORECASE):
                    pass_errors.append(candidate)
            passes_results.append(pass_errors)

        llm_final = aggregate_llm_errors(passes_results)
        all_errors.extend(merge_errors(llm_final, dict_hits))

    errors = dedupe_errors(all_errors)
    corrected = apply_errors(text, errors)

    return jsonify({
        'text': text,
        'corrected': corrected,
        'errors': errors
    })


def aggregate_llm_errors(passes_results):
    votes = {}
    for pass_errors in passes_results:
        for e in pass_errors:
            w = e['ошибка'].casefold()
            c = e['исправление']
            c_key = c.casefold()
            if w not in votes:
                votes[w] = {}
            if c_key not in votes[w]:
                votes[w][c_key] = {
                    'count': 0,
                    'wrong': e['ошибка'],
                    'correct': c
                }
            votes[w][c_key]['count'] += 1

    result = []
    for w, corrections in votes.items():
        best = max(corrections.values(), key=lambda x: x['count'])
        result.append({'ошибка': best['wrong'], 'исправление': best['correct']})
    return result


def _extract_json_arrays(raw: str):
    items = []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return parsed
    except Exception:
        pass
    for m in re.finditer(r'\[', raw):
        start = m.start()
        depth = 0
        for i in range(start, len(raw)):
            ch = raw[i]
            if ch == '[':
                depth += 1
            elif ch == ']':
                depth -= 1
                if depth == 0:
                    chunk = raw[start:i+1]
                    try:
                        parsed = json.loads(chunk)
                        if isinstance(parsed, list):
                            items.extend(parsed)
                    except Exception:
                        pass
                    break
    return items


def parse_json_errors(raw):
    errors = []
    try:
        data = _extract_json_arrays(raw)
        for item in data:
            if not isinstance(item, dict):
                continue
            o = str(item.get('ошибка', item.get('wrong', ''))).strip()
            c = str(item.get('исправление', item.get('fix', item.get('correct', '')))).strip()

            if not o or not c:
                continue
            if o.lower() == c.lower():
                continue
            if ' ' in o or ' ' in c:
                continue
            if len(c) > 25 or len(o) > 25:
                continue
            if len(o) < 3 or len(c) < 3:
                continue
            if not CYR_RE.fullmatch(o) or not CYR_RE.fullmatch(c):
                continue
            # Оригинал — валидная словоформа? Значит это не опечатка.
            if is_known_word_form(o):
                continue
            if c.lower() in BAD_CANDIDATES:
                continue
            # Коррекция должна быть валидным словом (или известным override).
            if not is_known_word_form(c) and not spell.known([_norm(c)]) and _norm(c) not in KNOWN_GOOD_NORMS:
                continue
            ratio = difflib.SequenceMatcher(None, o.lower(), c.lower()).ratio()
            if ratio < 0.6:
                continue
            errors.append({'ошибка': o, 'исправление': c})
    except Exception:
        pass
    return errors


def dedupe_errors(errors):
    seen = set()
    result = []
    for e in errors:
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
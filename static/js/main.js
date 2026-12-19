const modelSelect = document.getElementById('model-select');
const startModelBtn = document.getElementById('start-model-btn');
const stopModelBtn = document.getElementById('stop-model-btn');
const statusBadge = document.getElementById('status-badge');
const modelStatusDiv = document.getElementById('model-status');
const gpulayersInput = document.getElementById('gpulayers-input');
const cpuOnlyCheckbox = document.getElementById('cpu-only-checkbox');
const contextsizeInput = document.getElementById('contextsize-input');
const gpuModeSelect = document.getElementById('gpu-mode');

const fileInput = document.getElementById('file-input');
const textInput = document.getElementById('text-input');
const checkBtn = document.getElementById('check-btn');
const checkStatus = document.getElementById('check-status');
const resultSection = document.getElementById('result-section');
const errorsList = document.getElementById('errors-list');
const fixedPreview = document.getElementById('fixed-preview');
const fixedTextArea = document.getElementById('fixed-text');
const downloadTxtBtn = document.getElementById('download-txt-btn');
const downloadDocxBtn = document.getElementById('download-docx-btn');

let currentText = '';
let currentErrors = [];

function updateStatus() {
    fetch('/api/status')
        .then(res => res.json())
        .then(data => {
            if (data.ready) {
                statusBadge.textContent = '🟢 Модель активна';
                statusBadge.style.background = '#27ae60';
                modelStatusDiv.textContent = 'Статус: активна (' + (data.model || '') + ')';
                if (data.model) {
                    const opt = modelSelect.querySelector('option[value="' + data.model + '"]');
                    if (opt) modelSelect.value = data.model;
                }
            } else {
                statusBadge.textContent = '🔴 Модель остановлена';
                statusBadge.style.background = '#555';
                modelStatusDiv.textContent = 'Статус: остановлена';
            }
        })
        .catch(err => console.error(err));
}

gpuModeSelect.addEventListener('change', function () {
    const mode = this.value;
    if (mode === 'gpu') {
        gpulayersInput.value = 999;
        cpuOnlyCheckbox.value = 'false';
    } else if (mode === 'mixed') {
        gpulayersInput.value = 12;
        cpuOnlyCheckbox.value = 'false';
    } else if (mode === 'cpu') {
        gpulayersInput.value = 0;
        cpuOnlyCheckbox.value = 'true';
    }
});

startModelBtn.addEventListener('click', async () => {
    const model = modelSelect.value;
    if (!model) {
        alert('Выберите модель');
        return;
    }
    const gpulayers = parseInt(gpulayersInput.value) || 0;
    const cpuOnly = cpuOnlyCheckbox.value === 'true';
    const contextsize = parseInt(contextsizeInput.value) || 4096;

    startModelBtn.disabled = true;
    try {
        const res = await fetch('/api/start_model', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({model, gpulayers, cpu_only: cpuOnly, contextsize})
        });
        const data = await res.json();
        if (data.error) {
            alert(data.error);
        } else {
            alert(data.message);
            updateStatus();
        }
    } catch (e) {
        alert('Ошибка запуска модели');
    }
    startModelBtn.disabled = false;
});

stopModelBtn.addEventListener('click', async () => {
    await fetch('/api/stop_model', {method: 'POST'});
    updateStatus();
});

checkBtn.addEventListener('click', async () => {
    checkStatus.textContent = 'Проверяю...';
    checkBtn.disabled = true;

    try {
        let res;
        if (fileInput.files.length > 0) {
            const formData = new FormData();
            formData.append('file', fileInput.files[0]);
            res = await fetch('/check', {method: 'POST', body: formData});
        } else if (textInput.value.trim()) {
            res = await fetch('/check', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({text: textInput.value.trim()})
            });
        } else {
            checkStatus.textContent = 'Введите текст или загрузите файл';
            checkBtn.disabled = false;
            return;
        }

        const data = await res.json();
        if (data.error) {
            checkStatus.textContent = 'Ошибка: ' + data.error;
            checkBtn.disabled = false;
            return;
        }

        currentText = data.text;
        currentErrors = data.errors || [];
        resultSection.style.display = 'block';
        fixedPreview.style.display = 'block';
        renderErrors();
        checkStatus.textContent = 'Найдено ошибок: ' + currentErrors.length;
    } catch (e) {
        checkStatus.textContent = 'Ошибка сети';
    }
    checkBtn.disabled = false;
});

function renderErrors() {
    errorsList.innerHTML = '';
    if (currentErrors.length === 0) {
        errorsList.textContent = 'Все ошибки обработаны.';
    } else {
        currentErrors.forEach((err, i) => {
            const div = document.createElement('div');
            div.className = 'error-item';

            const wrong = document.createElement('span');
            wrong.className = 'wrong';
            wrong.textContent = err.ошибка;

            const right = document.createElement('span');
            right.className = 'right';
            right.textContent = err.исправление;

            const applyButton = document.createElement('button');
            applyButton.className = 'apply-btn';
            applyButton.textContent = 'Принять';
            applyButton.addEventListener('click', () => applyFix(i));

            const rejectButton = document.createElement('button');
            rejectButton.className = 'reject-btn';
            rejectButton.textContent = 'Отклонить';
            rejectButton.addEventListener('click', () => rejectFix(i));

            div.append(wrong, document.createTextNode(' → '), right,
                document.createTextNode(' '), applyButton, rejectButton);
            errorsList.appendChild(div);
        });
    }
    fixedTextArea.value = currentText;
}

function applyFix(i) {
    const err = currentErrors[i];
    if (!err) return;

    const escaped = err.ошибка.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const pattern = new RegExp(
        `(^|[^\\p{L}\\p{N}_])(${escaped})(?=$|[^\\p{L}\\p{N}_])`,
        'giu'
    );

    currentText = currentText.replace(pattern, (match, prefix, word) => {
        let replacement = err.исправление;
        if (word === word.toUpperCase()) {
            replacement = replacement.toUpperCase();
        } else if (word[0] === word[0].toUpperCase()) {
            replacement = replacement[0].toUpperCase() + replacement.slice(1);
        }
        return prefix + replacement;
    });

    currentErrors.splice(i, 1);
    renderErrors();
}

function rejectFix(i) {
    currentErrors.splice(i, 1);
    renderErrors();
}

downloadTxtBtn.addEventListener('click', () => downloadFile('txt'));
downloadDocxBtn.addEventListener('click', () => downloadFile('docx'));

async function downloadFile(fmt) {
    const res = await fetch('/download', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({text: currentText, format: fmt})
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fmt === 'docx' ? 'fixed.docx' : 'fixed.txt';
    a.click();
    URL.revokeObjectURL(url);
}

document.addEventListener('DOMContentLoaded', () => {
    updateStatus();
    setInterval(updateStatus, 5000);

    const nextTextBtn = document.getElementById('next-text-btn');
    if (nextTextBtn) {
        nextTextBtn.addEventListener('click', async () => {
            textInput.value = '';
            fileInput.value = '';
            fixedTextArea.value = '';

            currentText = '';
            currentErrors = [];
            errorsList.innerHTML = '';
            resultSection.style.display = 'none';
            fixedPreview.style.display = 'none';
            checkStatus.textContent = '';
            checkBtn.disabled = false;

            try {
                await fetch('/api/reset', { method: 'POST' });
            } catch (e) {}
        });
    }
});
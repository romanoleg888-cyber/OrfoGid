from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

base = Path(__file__).resolve().parent
doc = Document()
section = doc.sections[0]
section.top_margin = Inches(.65)
section.bottom_margin = Inches(.65)
section.left_margin = Inches(.8)
section.right_margin = Inches(.8)

styles = doc.styles
styles["Normal"].font.name = "Arial"
styles["Normal"].font.size = Pt(10)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("ОТЧЁТ О ПОДКЛЮЧЕНИИ МОДЕЛИ\nИ СОСТОЯНИИ ПРОЕКТА «ОРФОГИД»")
r.bold = True
r.font.size = Pt(16)
p = doc.add_paragraph("МДК.01.13 «Управление программными проектами» · Пара 11")
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p = doc.add_paragraph("Автор: Кузьминых Роман Олегович\nДата: 22 ноября 2026 года")
p.alignment = WD_ALIGN_PARAGRAPH.CENTER

doc.add_heading("1. Проект и команда", level=1)
doc.add_paragraph("«ОрфоГид» — локальный веб-сервис для проверки орфографических ошибок в русских текстах. Пользователь может вставить текст или загрузить файл .txt либо .docx, посмотреть варианты исправления, принять или отклонить каждый вариант и скачать результат. Проект выполняется индивидуально.")

doc.add_heading("2. Текущая реализация", level=1)
doc.add_paragraph("Веб-приложение использует Flask. Поддержаны текстовый ввод, загрузка .txt и .docx, список предложений модели, принятие и отклонение исправлений и выгрузка результата в .txt или .docx. Из документа .docx извлекаются абзацы; изображения и исходное форматирование не сохраняются.")
doc.add_paragraph("Локальная языковая модель подключена через KoboldCpp API: генерация — http://localhost:5001/api/v1/generate; веб-приложение — http://127.0.0.1:5000. Модель: Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf.")
doc.add_paragraph("Исправлена обработка ответа: исходный текст остаётся до решения пользователя, регистр учитывается, предложения для отсутствующих слов отбрасываются, повторные варианты одного слова удаляются.")

doc.add_heading("3. Git", level=1)
doc.add_paragraph("Приватный репозиторий создан из шаблона College-UPP-26/project-template: https://github.com/romanoleg888-cyber/OrfoGid. Ветка main, коммит c73cd1e содержит код и отчёты. Преподавателю els108 отправлено приглашение с правом записи; принятие приглашения ещё ожидается. Скриншот GitHub-страницы требуется приложить отдельно.")

doc.add_heading("4. Пример вызова модели", level=1)
p = doc.add_paragraph()
p.style = "No Spacing"
run = p.add_run('r = requests.post(\n    KOBOLD_API_URL,\n    json={"prompt": prompt, **CORRECTOR_PARAMS},\n    timeout=180\n)\nr.raise_for_status()\nraw = r.json()["results"][0]["text"].strip()')
run.font.name = "Consolas"
run.font.size = Pt(9)

doc.add_heading("5. Демонстрационный сценарий", level=1)
doc.add_paragraph("На вход подана фраза «Карова паслась на лугу.». KoboldCpp вернул вариант «карова → корова», endpoint POST /check ответил HTTP 200. После нажатия «Принять» результат стал «Корова паслась на лугу.».")

for title, filename, caption in [
    ("Модель предложила исправление", "demo-kobold-suggestion.png", "Исходная фраза и вариант, предложенный KoboldCpp."),
    ("Исправление принято", "demo-kobold-accepted.png", "Результат после принятия варианта пользователем.")
]:
    doc.add_heading(title, level=2)
    img = base / filename
    if img.exists():
        doc.add_picture(str(img), width=Inches(5.8))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        p = doc.add_paragraph(caption)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        doc.add_paragraph(f"Скриншот не найден: {filename}")

doc.add_heading("6. Проверка на 30 текстах", level=1)
doc.add_paragraph("Проверены 20 предложений с одной заранее размеченной ошибкой и 10 правильных контрольных предложений. Успех засчитывался только при полном совпадении текста с эталоном.")
table = doc.add_table(rows=1, cols=2)
table.style = "Light Shading Accent 1"
table.rows[0].cells[0].text = "Показатель"
table.rows[0].cells[1].text = "Результат"
for a, b in [
    ("Успешные HTTP-ответы", "30 из 30"),
    ("Полное совпадение", "20 из 30 (66,7%)"),
    ("Ошибочные фразы исправлены точно", "12 из 20 (60%)"),
    ("Правильные фразы оставлены без изменений", "8 из 10 (80%)"),
    ("Время прогона", "118,5 секунды")
]:
    cells = table.add_row().cells
    cells[0].text = a
    cells[1].text = b
doc.add_paragraph("Целевой уровень 85% на этом наборе не достигнут. Были пропуски ошибок, лишние изменения правильных слов и форм, а также один некорректный символ в исправлении. Поэтому модель предлагает варианты, которые пользователь должен проверять; автоматическое применение пока не подходит.")
doc.add_paragraph("Размеченный набор, подробные ответы и скрипт повторного прогона находятся в папке docs проекта.")

doc.add_heading("7. Ограничения и следующие действия", level=1)
doc.add_paragraph("Нужно улучшить промпт и фильтрацию, затем повторить проверку на фиксированном наборе и на новых примерах. GitHub-репозиторий создан, код загружен, преподавателю отправлено приглашение. Для закрытия задания по доске нужно заполнить YouGile карточками и приложить скриншоты. Скриншот GitHub-страницы также требуется. Текущая сумма связанных WBS-пакетов для цели первого спринта составляет 15 SP и превышает указанный для одного участника лимит 6–10 SP; оценку нужно пересмотреть при планировании.")
doc.save(base / "UPP-11-report.docx")
print(base / "UPP-11-report.docx")

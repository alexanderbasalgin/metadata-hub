FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# Слой зависимостей можно использовать повторно.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Общий код для интерфейса и сервисов.
COPY app app
COPY ui.py sources.json ./

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MH_HOST=0.0.0.0 MH_PORT=8080
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check -r requirements.txt
COPY mhub ./mhub
COPY selftest.py .
USER nobody
EXPOSE 8080
CMD ["python", "-m", "mhub"]

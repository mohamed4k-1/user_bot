FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY userbot/ ./userbot/
COPY main.py export_session.py setup_wizard.py ./

CMD ["python", "main.py"]

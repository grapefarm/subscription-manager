FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "gmail_worker.py", "--user-id", "00000000-0000-0000-0000-000000000001", "--input-json", "sample_messages.json", "--dry-run"]

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py automatic_history.py assets.py index.html lab-plan.webp ./
USER 65534
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--threads", "4", "app:app"]

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py panel.html ./
EXPOSE 5020 8090
CMD ["python", "-u", "app.py"]

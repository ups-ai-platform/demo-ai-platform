FROM python:3.12-slim

# Variables necesarias para que Textual renderice bien en terminal Docker
ENV TERM=xterm-256color \
    PYTHONUNBUFFERED=1 \
    OLLAMA_URL=http://ollama:11434 \
    MODEL_NAME=tinyllama

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

# La TUI requiere terminal real: docker run -it
ENTRYPOINT ["python", "main.py"]

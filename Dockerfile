FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ben && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY billmil billmil
COPY api api
COPY data data
COPY demo demo
COPY eval/results eval/results
RUN useradd app
USER app
ENV HOST=0.0.0.0
EXPOSE 8000
CMD ["python", "-m", "api.main"]

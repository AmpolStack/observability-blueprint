FROM python:3.12-slim

WORKDIR /app
COPY loadgen.py ./
RUN pip install --no-cache-dir httpx==0.28.1

CMD ["python", "loadgen.py"]

FROM python:3.13-slim
WORKDIR /app
COPY domain.py planning.py versions.py server.py dashboard.html ./
CMD ["python", "-B", "server.py"]

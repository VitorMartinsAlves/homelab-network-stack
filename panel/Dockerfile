FROM python:3.12-slim
WORKDIR /app
COPY panel/server.py panel/index.html ./
USER 65534:65534
EXPOSE 8088
CMD ["python", "-B", "server.py"]

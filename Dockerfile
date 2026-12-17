FROM python:3.12-slim

COPY app/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app/banque.py /app/banque.py

ARG VERSION=mini-1
ENV VERSION=${VERSION} ROLE=ecrans PORT=8080 PYTHONUNBUFFERED=1

USER 10001
EXPOSE 8080
ENTRYPOINT ["python", "/app/banque.py"]

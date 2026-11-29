FROM python:3.12-slim

WORKDIR /app
COPY solaris-coin /app/solaris-coin
COPY solaris-clientes /app/solaris-clientes

WORKDIR /app/solaris-clientes
RUN pip install --no-cache-dir -r requirements.txt

ENV HOST=0.0.0.0
ENV PORT=8080
EXPOSE 8080

CMD ["python", "server.py"]

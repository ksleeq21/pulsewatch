FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install --no-cache-dir .

ENV PULSEWATCH_HOST=0.0.0.0
ENV PULSEWATCH_PORT=8080
ENV PULSEWATCH_DB_PATH=/data/pulsewatch.db

VOLUME ["/data"]
EXPOSE 8080

CMD ["pulsewatch", "server", "start"]

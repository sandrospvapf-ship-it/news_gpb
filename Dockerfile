FROM python:3.12.16-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=America/Sao_Paulo
WORKDIR /app
RUN groupadd --gid 10001 monitor && useradd --uid 10001 --gid monitor --no-create-home monitor
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p runtime logs exports && chown -R monitor:monitor /app
ENV MONITOR_ENV_FILE=/app/runtime/.env
USER monitor
EXPOSE 8150
CMD ["python", "-m", "services.supervisor_service"]

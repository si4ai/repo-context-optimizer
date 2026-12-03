FROM python:3.12-slim AS app
WORKDIR /srv
COPY app/ ./app/
EXPOSE 8000
CMD ["python", "-m", "app.main"]

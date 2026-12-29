FROM python:3.12-slim
WORKDIR /app
COPY . /app
ENV PORT=7860 BELEGBUCH_DB=/tmp/ledger.sqlite3 BELEGBUCH_DAILY_TOKEN_CAP=200000
RUN pip install --no-cache-dir pillow
EXPOSE 7860
CMD ["python", "-m", "belegbuch"]

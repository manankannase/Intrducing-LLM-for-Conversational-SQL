FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends mariadb-server \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 user

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY --chown=user . .

USER user
ENV HOME=/home/user
# The demo database is public sample data and the account can only SELECT on it.
ARG DEMO_DB_PASSWORD=college-readonly
RUN DEMO_DB_PASSWORD="$DEMO_DB_PASSWORD" bash docker/init-db.sh

ENV DB_HOST=127.0.0.1 DB_PORT=3306 DB_USER=readonly DB_PASSWORD=$DEMO_DB_PASSWORD DB_NAME=college \
    AUTO_CONNECT=1 STREAMLIT_SERVER_PORT=7860
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/_stcore/health', timeout=4)"
CMD ["bash", "docker/start.sh"]

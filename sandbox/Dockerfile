# Image the ETL agent's generated pandas code runs in. Build once:
#   docker build -t etl-sandbox sandbox
FROM python:3.12-slim
RUN pip install --no-cache-dir "pandas==3.0.*" "pyarrow==25.0.*"
USER 1000
WORKDIR /tmp

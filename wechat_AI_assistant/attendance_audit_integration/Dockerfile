FROM python:3.9-slim-bullseye

WORKDIR /app

ENV PYTHONUNBUFFERED=1
ENV TZ=Asia/Shanghai
# config.py derives ROOT_DIR (where .env/data/logs live) from its own file
# location assuming the src/attendance_audit_integration/../.. layout under
# /app; `pip install .` alone would put the package under site-packages at a
# different nesting depth and silently break ROOT_DIR (and .env loading).
# Keep /app/src ahead of site-packages on the import path so the mounted
# source tree (not the installed copy) is what actually runs.
ENV PYTHONPATH=/app/src

# All runtime dependencies in pyproject.toml (including psycopg2-binary,
# pydantic-core, pycryptodome) ship prebuilt Linux wheels; no apt gcc/libpq-dev
# needed (avoids Debian bullseye-security EOL 404s).
COPY pyproject.toml .
COPY src/ /app/src/
COPY docs/report_templates/ /app/docs/report_templates/
RUN pip install --no-cache-dir -i https://mirrors.aliyun.com/pypi/simple/ .

EXPOSE 8000

# Run uvicorn FastAPI server
CMD ["uvicorn", "attendance_audit_integration.main:app", "--host", "0.0.0.0", "--port", "8000"]

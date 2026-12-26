FROM python:3.13-slim

# Show log messages right away instead of holding them in a buffer.
ENV PYTHONUNBUFFERED=1 \
    FLOODMAP_DATABASE=/data/floodmap.db \
    GUNICORN_CMD_ARGS="--bind 0.0.0.0:8000 --workers 2 --threads 4 --access-logfile - --no-control-socket"

WORKDIR /app
# Installed first, so that changing the code does not reinstall them.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml README.md start-both.sh ./
COPY src ./src
RUN pip install --no-cache-dir --no-deps . && rm -rf build && pip check

# Run as a regular user, who can write only to the data folder.
RUN useradd --system app && mkdir /data && chown app /data
USER app

EXPOSE 8000

# The website. Compose runs the collector from this same image.
CMD ["gunicorn", "floodmap.web.app:create_app()"]

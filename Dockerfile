FROM python:3.13-slim

# Show log messages right away instead of holding them in a buffer.
ENV PYTHONUNBUFFERED=1 \
    FLOODMAP_DATABASE=/data/floodmap.db

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[server]" && rm -rf build

# Run as a regular user, who can write only to the data folder.
RUN useradd --system app && mkdir /data && chown app /data
USER app

EXPOSE 8000

# The website. Compose runs the collector from this same image.
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-", "--no-control-socket", "floodmap.web.app:create_app()"]

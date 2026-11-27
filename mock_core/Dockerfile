FROM python:3.12-slim

RUN useradd --system --no-create-home core
WORKDIR /app
COPY mock_core.py .
USER core

ENV CORE_PORT=8080
EXPOSE 8080

HEALTHCHECK --interval=3s --timeout=3s --start-period=2s --retries=20 \
  CMD python -c "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('CORE_PORT','8080'), timeout=2)"

CMD ["python", "-u", "mock_core.py"]

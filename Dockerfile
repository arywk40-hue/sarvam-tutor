# One container: the built frontend and the API on the same address.
FROM node:22-slim AS site
WORKDIR /site
COPY frontend/package*.json ./
# Sarvam's voice SDK lists two sound packages for desktop programs. A browser needs neither, so nothing is compiled here.
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=site /site/dist /srv/frontend/dist
RUN useradd --create-home tutor
USER tutor
# Set SARVAM_API_KEY as a secret at the host. Notes live in memory, so run exactly one copy with one worker.
ENV MAX_PDF_MB=10 MAX_NOTES_MB=200 REQUESTS_PER_MINUTE=60 REQUESTS_PER_DAY=1500 PORT=8000
EXPOSE 8000
# The host's proxy passes the visitor's address in X-Forwarded-For. A visitor can fake it, so the daily limit is the real cap.
# 60 a minute, because a whole class can share one address on college Wi-Fi.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY apps/api/requirements.txt apps/api/requirements.txt
RUN pip install --no-cache-dir -r apps/api/requirements.txt
# Whitelist only runtime code and public templates; never COPY the workspace.
COPY apps/api/src apps/api/src
COPY apps/api/migrations apps/api/migrations
COPY apps/api/alembic.ini apps/api/alembic.ini
COPY algorithms/src algorithms/src
COPY algorithms/configs algorithms/configs
COPY packages/contracts/api packages/contracts/api
COPY packages/contracts/schemas packages/contracts/schemas
COPY content/prompts content/prompts
COPY deploy/containers/railway_start.py deploy/containers/railway_start.py
CMD ["python", "deploy/containers/railway_start.py"]

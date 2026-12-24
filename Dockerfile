# SAM as a web server, for Azure Container Apps or any other host that runs Docker images.
#   docker build --platform linux/amd64 -t sam-bot .
FROM python:3.12-slim AS packages
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock ./
RUN uv export --locked --no-dev --group server --no-emit-project -o requirements.txt \
    && uv pip install --system --no-cache --compile-bytecode --target /packages -r requirements.txt

FROM python:3.12-slim
WORKDIR /sam
COPY --from=packages /packages /packages
COPY data data
COPY src src
ENV PYTHONPATH=/sam/src:/packages PYTHONUNBUFFERED=1
RUN python -m compileall -q src && useradd --no-create-home sam
USER sam
# Which commit this is, so a release can check that the new version really is the one running.
ARG VERSION=dev
ENV SAM_VERSION=$VERSION
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "--factory", "sam.server:create_app", \
     "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
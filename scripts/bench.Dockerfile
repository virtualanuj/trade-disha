# One app's bundle and a recorded stretch, for the benchmark's server search (spec §13.6):
# built and run by `python -m tradedisha.testsupport.bench docker`, with no credentials in it.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
COPY bundle/ /app/
RUN uv sync --quiet --no-cache
COPY home/ /home/bench/
ENV TRADEDISHA_HOME=/home/bench TRADEDISHA_FRONTEND_DIST=/app/web
CMD ["/app/.venv/bin/tradedisha"]

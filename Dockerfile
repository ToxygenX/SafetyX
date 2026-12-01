FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml setup.py README.md LICENSE ./
COPY safety ./safety

RUN python -m pip install --upgrade pip \
    && python -m pip install .

# SafetyX is a library. Fail the build if it no longer imports or the
# dangerous-token matcher regressed.
RUN python -W error::SyntaxWarning -c "import safety.tools as t; g = t.KEEP_SAFE(); assert g.matches('await get_me()'); assert g.matches('await get_entity(\"me\")'); assert not g.matches('osXsystem(\"x\")'); assert isinstance(g.All, tuple); print('SafetyX import OK')"

CMD ["python", "-c", "import safety.tools; print('SafetyX ready')"]

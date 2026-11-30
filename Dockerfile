# Minimal reproduction image for the nanopublication-claims skill bundle.
# It runs the bundle entrypoint (integrity + 50-check regression suite + package limits).
FROM python:3.11-slim

WORKDIR /bundle
COPY . /bundle

# No third-party dependency is required; pypdf/pymupdf are optional and auto-detected.
ENV PYTHONDONTWRITEBYTECODE=1

CMD ["python", "src/reproduce.py"]

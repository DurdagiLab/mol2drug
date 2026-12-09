# CPU image. Docker Desktop on macOS gives Linux containers NO access to Apple MPS: run natively
# (run_mac.sh) to use the M2 Max GPU. For NVIDIA GPUs use a CUDA base image and the matching torch wheel.
# Not built in the authoring sandbox; pin Python/torch to the versions MolScribe documents.
FROM python:3.10-slim
# Both engines run in this one image: they pin the same timm / albumentations / OpenNMT-py
# versions, so there is nothing to isolate. DECIMER will need an image of its own.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OCSR_DEVICE=cpu HF_HOME=/models \
    OCSR_ENGINES=molscribe,molnextr
WORKDIR /srv
# git: MolNexTR is installed from a pinned commit, having no release on PyPI.
RUN apt-get update && apt-get install -y --no-install-recommends git libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN useradd -m -u 10001 ocsr && mkdir -p /models && chown ocsr /models
USER ocsr
VOLUME /models
EXPOSE 9000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "9000"]

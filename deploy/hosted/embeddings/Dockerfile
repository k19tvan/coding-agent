FROM pytorch/pytorch:2.13.0-cuda13.0-cudnn9-devel
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /opt/embedding
RUN python -m pip install --no-cache-dir --break-system-packages "sentence-transformers==5.7.0" "transformers==5.24.1" "tokenizers==0.23.3"
ENV HOME=/tmp HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
COPY service.py ./
USER 10001:10001
CMD ["python","service.py"]

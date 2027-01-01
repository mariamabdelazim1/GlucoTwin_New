# Render Private Service only. Build from repository root. Noncommercial research.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git libgomp1 && rm -rf /var/lib/apt/lists/*
ENV PIP_NO_CACHE_DIR=1
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0 torchvision==0.26.0
RUN pip install "git+https://github.com/Aquos06/LayaMacro.git@396e1c470bd2d1db44b08da55b70b2ae6193d774" laya==0.4.1 transformers==5.19.0 huggingface-hub==2.2.0 pandas scikit-learn
COPY services/prediction /app/services/prediction
WORKDIR /weights
RUN python /app/services/prediction/download_meal_weights.py /weights
ENV LAYAMACRO_WEIGHTS=/weights/Aquos06/LayaMacro/layamacro-laya.pt HF_HUB_OFFLINE=1 MEAL_PREWARM=1 HOME=/tmp
USER 10001
EXPOSE 8790
CMD ["python","/app/services/prediction/meal_preview.py"]

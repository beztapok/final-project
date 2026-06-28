# Inference service image for aiops-quality-project.
# The build trains the model (so the image is self-contained) and then serves
# the FastAPI app with uvicorn.
FROM python:3.12-slim

WORKDIR /app

# Install dependencies first (better layer caching).
COPY app/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy the training script and the application code.
COPY model/ /app/model/
COPY app/ /app/app/

# Train the model at build time -> /app/model/{model.pkl,reference.json}.
# In CI the retrain job can also produce these and bake a new image.
RUN python /app/model/train.py

ENV MODEL_DIR=/app/model \
    PORT=8000

EXPOSE 8000

WORKDIR /app/app
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

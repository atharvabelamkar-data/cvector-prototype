# Modeling Engine Dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY src ./src

# Run the modeling pipeline
CMD ["python", "-u", "src/runner.py"]

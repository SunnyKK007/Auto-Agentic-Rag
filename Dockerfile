# Use a slim Python 3.11 base image
FROM python:3.11-slim

# Create a non-root user so the server does not run as root
RUN useradd -m -u 1000 user

# Set working directory
WORKDIR /app

# Install system dependencies needed by pdfplumber / pypdf
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Copy and install Python dependencies first (layer caching)
COPY --chown=user:user backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the backend source code
COPY --chown=user:user backend/ .

# Ensure the user has write access to the app directory (for ChromaDB)
RUN chown -R user:user /app

# Switch to the non-root user
USER user

# Most hosts (including Render) pass the port in $PORT; default to 8000
ENV PORT=8000
EXPOSE 8000

# Run the FastAPI server on $PORT
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT}"]

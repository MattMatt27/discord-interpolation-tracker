# Use Python 3.12 slim image
FROM python:3.12-slim

# Set working directory
WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY interpelosi.py .

# Create directories for outputs and data
RUN mkdir -p /app/interpolation_outputs
RUN mkdir -p /app/data

# Volume for persistent data
VOLUME ["/app/interpolation_outputs", "/app/data"]

# Set environment variables
ENV PYTHONUNBUFFERED=1

# Run the bot
CMD ["python", "interpelosi.py"]
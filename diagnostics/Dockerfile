FROM python:3.13-slim
WORKDIR /app
COPY diagnostics/receiver.py diagnostics/
COPY runtime/native/rg353v/diagnostic_schema.py runtime/native/rg353v/
USER 65534:65534
EXPOSE 8080
CMD ["python", "-B", "-m", "diagnostics.receiver", "--bind", "0.0.0.0"]

FROM python:3.12-slim
WORKDIR /app
COPY inc ./inc
COPY examples ./examples
# Core only: demo, benchmark and replay need no third-party packages.
# For live camera on a Pi/Jetson, install requirements-edge.txt on the host
# so camera and GPIO access stay simple.
ENTRYPOINT ["python", "-m", "inc"]
CMD ["--demo"]

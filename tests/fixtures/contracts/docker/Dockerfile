# syntax=docker/dockerfile:1
# The build image.
FROM python:3.12 AS build
COPY . /app
# The listening port.
ENV PORT=8080
# Run the tool.
CMD ["python", "-m", "tool"]

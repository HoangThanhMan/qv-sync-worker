FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore -r requirements.txt

COPY main.py .
COPY src ./src

RUN useradd --no-create-home worker && install -d -o worker output
USER worker

# "main.py" is a default argument, so it works both as the image name and as the command.
ENTRYPOINT ["python"]
CMD ["main.py"]

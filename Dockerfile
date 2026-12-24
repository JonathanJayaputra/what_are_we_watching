# Stage 1: build Tailwind CSS (Node only lives here, not in the app image)
FROM node:22-alpine AS css
WORKDIR /app
COPY tailwind.config.js ./
COPY static/src ./static/src
COPY templates ./templates
COPY rooms ./rooms
RUN npx --yes tailwindcss@3.4.17 -i static/src/input.css -o static/css/app.css --minify

# Stage 2: the Django app
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY . .
COPY --from=css /app/static/css/app.css static/css/app.css
# Hashed, compressed copies for WhiteNoise (used when DEBUG is off). The key is only for this step.
RUN DJANGO_DEBUG=0 DJANGO_SECRET_KEY=collectstatic-only python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application"]

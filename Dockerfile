# Python 3.12 asosidagi yengil Docker obrazi
FROM python:3.12-slim

# Muhit o'zgaruvchilari
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Tizim paketlarini yangilash va kerakli kutubxonalarni o'rnatish
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Ishchi katalog
WORKDIR /app

# Bog'liqliklarni o'rnatish
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# Loyiha kodini nusxalash
COPY . /app/

# Statik fayllar va media kataloglarini yaratish
RUN mkdir -p /app/static /app/media /app/staticfiles

# Portni ochish
EXPOSE 8000

# Standart ishga tushirish buyrug'i
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

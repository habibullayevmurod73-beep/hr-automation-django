# HR Yordamchisi - Kadrlar Bo'limi Avtomatlashtirish Tizimi

O'zbekiston kadrlar hujjatlari standartlariga asoslangan, to'liq o'zbek tilidagi (lotin alifbosi) zamonaviy HR boshqaruv tizimi.

## Texnologiyalar
- **Backend**: Python 3.12, Django 5.1
- **Ma'lumotlar bazasi**: PostgreSQL / SQLite
- **Hujjatlar**: `docxtpl` (.docx shablonlar asosida), `openpyxl` (Excel)
- **Frontend**: Django Templates + Bootstrap 5 + Crispy Forms
- **Arxitektura**: Docker & docker-compose

---

## Ishga tushirish yo'riqnomasi

### 1-usul: START tugmasi orqali (eng oson)
Ish stolingizdagi **`HR Yordamchisi`** yorlig'ini yoki loyiha papkasidagi **`START.bat`** faylini ikki marta bosing. Tizim avtomatik ishga tushadi va brauzerda ochiladi!

### 2-usul: Buyruqlar satrida (Terminal)
```bash
venv\Scripts\activate
python manage.py runserver 127.0.0.1:8000
```
Brauzerda: `http://127.0.0.1:8000/admin/`

---

## Boshlang'ich Foydalanuvchilar (Seed Data)

| Foydalanuvchi nomi | Parol | Roli | Vazifasi |
| :--- | :--- | :--- | :--- |
| `admin` | `admin12345Password!` | `ADMIN` | Barcha huquqlarga ega tizim administratori |
| `hr_manager` | `hr12345Password!` | `HR` | Kadrlar xodimi (xodimlar, buyruqlar, shartnomalar) |
| `director` | `director12345Password!` | `DIRECTOR` | Tashkilot rahbari (ko'rish va tasdiqlash) |

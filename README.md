# mobicom-miniapp-telegram

Mobicom: Telegram mini app (@Mobicomorder_bot), админка и мобильное приложение для клиентов.

| Папка | Что внутри | На сервере |
|---|---|---|
| `backend/` | Django 5.2 + DRF + Unfold: API мини-аппа, мобильный API (`mobile_api/`), админка, заказы, кэшбэк, SmartUp | `/var/www/mobicom` |
| `frontend/` | собранный мини-апп (то, что отдаёт nginx) | `/var/www/mobicom-ui` |
| `mobile_app/` | Flutter-приложение для клиентов (Android + iOS) | — |
| `integrations/` | копия кода SmartUp-коннектора | — |
| `local-dev/` | локальный запуск мини-аппа на ПК | — |
| `deploy/` | выкатка через git, настройка нового сервера | — |

Код взят с боевого сервера (снимок 24.11.2026) плюс изменения: новая админка (светлая тема, дашборд,
списки), мобильный API (кэшбэк, гостевой режим).

## Правила

- **Никаких секретов и данных в git**: `.env`, токены, пароли, выгрузки клиентов (`.xlsx`, `.csv`),
  дампы базы, `media/` — только на сервере. Шаблон переменных: `backend/.env.example`.
- `SECRET_KEY` Django читается из переменной `DJANGO_SECRET_KEY`.
- `main` = то, что работает на сервере. Выкатка — см. [`deploy/README.md`](deploy/README.md).

## Локальный запуск (backend)

```bash
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows
cp .env.example .env    # заполнить DJANGO_SECRET_KEY, DB_*
.venv/Scripts/python manage.py runserver 127.0.0.1:8000
```

Мобильное приложение: [`mobile_app/README.md`](mobile_app/README.md).

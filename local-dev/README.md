# Локальный запуск (Windows)

Добавлено только для локальной разработки, продовый код не менялся:
- `.venv/` — Python-окружение (+ заглушка `fcntl.py` в site-packages, т.к. `fcntl` есть только в Linux)
- `backend/.env` — подключение к локальному PostgreSQL
- `backend/core/settings_local.py` — DEBUG=True, без Telegram-алертов
- `backend/core/settings_test.py` — для тестов, пропускает сид `customers 0011` (нужны продовые данные)
- `backend/logs/`, `backend/media/` — пустые папки
- `local-dev/serve.js` — раздаёт `frontend/`, проксирует API в Django и подменяет захардкоженный `https://mobicomloyalty.uz` на локальный адрес

## Почему без этого ничего не показывается
1. **База пустая.** В экспорте нет БД (`db_backup_...json` = 0 байт). `seed_demo.py` создаёт демо-категории, товары, магазин `DEV1` и остатки.
2. **Нужна Telegram-авторизация.** API пускает только запросы с подписанной `initData`. `serve.js` эмулирует `Telegram.WebApp` и подписывает `initData` фейковым токеном из `backend/.env` для тестового клиента `telegram_id=100000001`.
3. **Фронт принимает только USD.** Локальная база была переведена штатной командой:
   `manage.py activate_usd --rate 12800 --rate-date 2026-11-18 --cashback-mode single_rate --apply`
4. Товар виден, только если у него есть остаток в магазине клиента (`ProductStock`).

## Запуск
```sh
docker start mobicom-pg          # PostgreSQL 16 на 127.0.0.1:55432

cd backend
set DJANGO_SETTINGS_MODULE=core.settings_local      # PowerShell: $env:DJANGO_SETTINGS_MODULE="core.settings_local"
..\.venv\Scripts\python manage.py runserver 127.0.0.1:8000

# во втором терминале, из корня проекта
node local-dev/serve.js           # http://127.0.0.1:5173
```

- Мини-апп: http://127.0.0.1:5173
- Админка: http://127.0.0.1:8000/admin/ (создать пользователя: `manage.py createsuperuser`)

## Тесты
```sh
cd backend
set DJANGO_SETTINGS_MODULE=core.settings_test
..\.venv\Scripts\python manage.py test --noinput
```

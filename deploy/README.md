# Выкатка Mobicom через git

Схема: `git push` в `main` → GitHub Actions проверяет код → по SSH запускает на сервере
`deploy/server/deploy.sh` → сервер обновляется сам.

## Изоляция проектов на сервере

Обновление Mobicom не затрагивает другие проекты (например LENYES), а они не затрагивают Mobicom:

| Что | Mobicom | Другие проекты |
|---|---|---|
| Код | `/var/www/mobicom-src` (git), владелец `mobicom` | свои папки, git их не трогает |
| Python | свой `.venv` в `backend/` | свои venv |
| База | своя база и пользователь PostgreSQL | свои |
| Службы | только `mobicom-*` | `lenyes-*` и т. д. |
| Права выкатки | `mobicom` может перезапускать **только** `mobicom-web`, `mobicom-broadcast-worker`, `mobicom-direct-order-groups`, `mobicom-sales-conversation` (`/etc/sudoers.d/mobicom-deploy`) | — |
| Ключ GitHub | в `authorized_keys` жёстко привязан к `deploy.sh` (forced command): им нельзя ни зайти в shell, ни выполнить что-то другое | — |

Внутри Mobicom тоже раздельно:
- изменился только `frontend/` — обновляются файлы мини-аппа, Django не перезапускается;
- изменился `backend/` — `pip install` (если менялся `requirements.txt`), `migrate`, `collectstatic`,
  перезапуск только Mobicom-служб, проверка `/api/mobile/v1/health/`; если сайт не поднялся — код
  автоматически откатывается на предыдущий коммит (миграции базы не откатываются);
- изменился только `mobile_app/` или документация — на сервере ничего не происходит.

Данные (`.env`, `media/`, `logs/`, `.venv/`) не лежат в git и при выкатке не трогаются.

## Подключение нового сервера (один раз)

1. На сервере под root: `bash bootstrap.sh` (из этой папки) — ставит пакеты, клонирует репозиторий,
   создаёт пользователя `mobicom`, симлинки `/var/www/mobicom` и `/var/www/mobicom-ui`, venv, sudoers.
2. Заполнить `/var/www/mobicom-src/backend/.env` по `backend/.env.example`.
   `DJANGO_SECRET_KEY` — **текущий ключ боевого сервера** (раньше был прописан в `core/settings.py`),
   иначе после переезда разлогинит админов. Ключ передавать только приватно.
3. Восстановить базу и `media/`, поставить systemd-службы и nginx как на старом сервере, выпустить SSL
   (`deploy/migration/`).
4. Сделать ключ для GitHub: `ssh-keygen -t ed25519 -f github-deploy -N ""`.
   Публичную часть добавить на сервер в `/home/mobicom/.ssh/authorized_keys` одной строкой:
   `command="/var/www/mobicom-src/deploy/server/deploy.sh main",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty ssh-ed25519 AAAA... github-deploy`
5. В GitHub → Settings → Secrets and variables → Actions:
   - Secrets: `DEPLOY_HOST` (IP сервера), `DEPLOY_SSH_KEY` (приватная часть ключа),
     `DEPLOY_KNOWN_HOSTS` (вывод `ssh-keyscan <IP>`);
   - Variables: `DEPLOY_ENABLED` = `true`.
6. Проверка: Actions → Deploy Mobicom → Run workflow.

Если репозиторий станет приватным, серверу понадобится deploy key только на чтение
(GitHub → Settings → Deploy keys) для `git fetch`.

## Вручную

```bash
ssh mobicom@<IP>          # с ключом GitHub сразу запустит deploy.sh
sudo -u mobicom /var/www/mobicom-src/deploy/server/deploy.sh main   # с правами администратора
tail -f /var/log/mobicom-deploy/deploy.log
```

## Что пока не в git

Службы из `/opt/mobicom-*` (SmartUp-коннектор, отчёты, история покупок, уведомление кампании)
на старом сервере лежат вместе с данными (импорты, аудиты, логи). Их переносим отдельно при переезде,
а в git добавим только код после очистки от данных.

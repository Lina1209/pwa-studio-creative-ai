# Аудит сохранения проектов и медиатеки — 23 декабря 2026

Проверен основной GitHub branch `main` на commit `ffab19b1bcd6486ca52ad642ffd8563251a13edf`. Это аудит исходного кода и CI; он не заменяет проверку живой базы данных, реального второго устройства или двух пользовательских аккаунтов.

## 1. Проекты Mini Movie Studio

**Уже есть в коде**
- Локальные черновики с ключом, содержащим ID текущего пользователя; гостевые черновики отделены.
- Облачная синхронизация с `public.projects`.
- Инвалидация запросов при смене аккаунта, чтобы ответ предыдущего пользователя не попал в новый аккаунт.
- Слияние локальных и облачных проектов по `updatedAt`, обработка локального списка удалений.
- История версий и восстановление снапшотов; для глубоких снапшотов есть backend contract tests.

**Покрытие тестами в репозитории**
- `backend/tests/test_movie_cloud_account_switch_contract.py`
- `backend/tests/test_movie_history_deep_snapshot.py`

**Остаётся проверить на живой среде**
- Один аккаунт на двух устройствах.
- Два аккаунта и невозможность доступа к чужим проектам.
- Одновременное редактирование одного проекта, устаревшие ответы и конфликт версий.
- Удаление/восстановление на одном устройстве и отражение на другом.
- Поведение при потере сети и повторной синхронизации.

## 2. Медиатека

**Уже есть в коде**
- Frontend: `media-library.js` и `media-library.css`; авторизованный каталог, поиск, фильтры, сортировка, grid/list, приватный предпросмотр, редактирование метаданных, избранное, архив/корзина, загрузка файлов и явное сохранение записей.
- Backend services: `media_service.py`, `media_upload_service.py`, `media_metadata_service.py`, `media_preview_service.py`, `media_download_service.py`, `media_upload_reconciliation.py`.
- Upload API использует idempotency key; предусмотрен ledger операций и recovery pass.
- Внутренние storage paths и signed URLs фильтруются из публичных metadata; preview/download проксируются через backend.
- Ограничение загрузки на клиенте — 50 MiB; backend также имеет отдельную защиту тела multipart-запроса.

**Существующие тесты**
- `backend/tests/test_media_upload_service.py`
- `backend/tests/test_media_upload_reconciliation.py`
- `backend/tests/test_media_metadata_service.py`
- `backend/tests/test_media_preview_service.py`
- `backend/tests/test_media_download_service.py`
- `backend/tests/test_upload_body_limit_integration.py`
- `tests/frontend/media-library-auth.spec.js`
- `tests/frontend/audio-media-project-link.spec.js`

**Остаётся проверить**
- Реальный upload/preview/download через основной Supabase Storage в staging.
- Изоляцию владельцев A/B на всех операциях.
- Android microphone recording → save → reopen.
- Recovery worker: расписание, мониторинг, повторная обработка незавершённых загрузок.
- Применённость migration 0026 в live DB; не считать миграцию применённой только потому, что файл есть в Git.

## 3. Результат CI на текущем main

На commit `ffab19b1bcd6486ca52ad642ffd8563251a13edf` успешно завершились:
- Backend unit tests.
- Проверка Кати.
- CodeQL security analysis.
- GitHub Pages build and deployment.

CI подтверждает прохождение автоматических тестов, но не доказывает реальную загрузку в Supabase, тест двух аккаунтов или визуальную проверку на Android.

## 4. Решение по безопасности

В этом этапе не менялись live Supabase, SQL-схема, Storage buckets, RLS, Render environment variables и секреты. Следующий безопасный шаг — read-only сверка live-схемы основного проекта, затем staging-тесты и только после них возможные точечные изменения.

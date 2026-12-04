# Изолированные PostgreSQL-проверки медиатеки

**Статус:** тестовый контур добавлен в отдельную ветку; фактический запуск CI ещё не подтверждён.  
**Ветка:** `test/media-library-postgres-contract-2026-12-04`.

## Что добавлено

- `supabase/tests/fixtures/media_library_legacy_contract.sql` — синтетическая минимальная схема старой таблицы `media_assets`, таблицы `projects`, тестовые роли и `auth.uid()`.
- `supabase/tests/media_library_postgres_contract.sql` — проверки двух владельцев, RLS, запрета чужих ссылок, запрета ссылок на архивный файл, уникальности link, сохранности asset при unlink и optimistic concurrency для Mini Cinema.
- `.github/workflows/media-library-postgres-contract.yml` — отдельный GitHub Actions workflow с одноразовым PostgreSQL 17 service container, без GitHub secrets и без deploy permissions. Он запускается при изменении тестируемых SQL/fixtures и вручную.

Workflow применяет три proposal SQL-файла к временному PostgreSQL, повторно применяет canonical-assets и links SQL для проверки повторного запуска, затем выполняет contract assertions.

## Дополнительная проверка исходников

При повторном чтении трёх proposal SQL обнаружена ещё одна ошибка: открывающий и закрывающий dollar-quote preflight-блока в canonical-assets migration были записаны как одиночный `# Изолированные PostgreSQL-проверки медиатеки

**Статус:** тестовый контур добавлен в отдельную ветку; фактический запуск CI ещё не подтверждён.  
**Ветка:** `test/media-library-postgres-contract-2026-12-04`.

## Что добавлено

- `supabase/tests/fixtures/media_library_legacy_contract.sql` — синтетическая минимальная схема старой таблицы `media_assets`, таблицы `projects`, тестовые роли и `auth.uid()`.
- `supabase/tests/media_library_postgres_contract.sql` — проверки двух владельцев, RLS, запрета чужих ссылок, запрета ссылок на архивный файл, уникальности link, сохранности asset при unlink и optimistic concurrency для Mini Cinema.
- `.github/workflows/media-library-postgres-contract.yml` — отдельный GitHub Actions workflow с одноразовым PostgreSQL 17 service container, без GitHub secrets и без deploy permissions. Он запускается при изменении тестируемых SQL/fixtures и вручную.

Workflow применяет три proposal SQL-файла к временному PostgreSQL, повторно применяет canonical-assets и links SQL для проверки повторного запуска, затем выполняет contract assertions.

. Исправлено на парный `$ ... $` в тестовой ветке и в исходной SQL-fix ветке. Это статическая правка; реальный запуск PostgreSQL всё ещё ожидает CI.

После добавления push-trigger и последнего исправления я запросила GitHub Actions run/status по commit SHA, но GitHub connector пока не вернул ни одного run/status. Поэтому состояние CI — **не подтверждено**, а не passed.

## Полный локальный Supabase Storage-контур добавлен

В `tests/supabase-media-library/` создан отдельный CLI-проект со своим `config.toml` и синтетической миграцией. Он не использует основную папку `supabase/migrations`, не содержит project ref и не вызывает `supabase link`.

Workflow `.github/workflows/media-library-supabase-storage.yml` запускает временный локальный Supabase stack (Postgres + Auth + Storage + API gateway), применяет три proposal SQL-файла к его локальной БД и повторяет canonical-assets/links миграции для проверки повторного запуска. Затем Node.js сценарий через реальные локальные Auth, PostgREST и Storage HTTP API создаёт двух временных пользователей, загружает private object, проверяет скачивание владельцем и отказ второму пользователю, RLS, signed URL, archive/restore и сохранность объекта. Стек останавливается с удалением временных данных через `stop --no-backup`.

Workflow не использует secrets, project ref, `supabase link`, `db push`, production endpoint или Render.

## Важные границы

1. Fixture синтетический. Он описывает только минимальный контракт, ожидаемый SQL-предложениями, и **не является экспортом рабочей схемы**.
2. Этот этап проверяет PostgreSQL DDL, триггеры, ограничения, RLS-политики и функцию сохранения проекта.
3. Полный локальный Auth/Storage HTTP-сценарий теперь подготовлен отдельным workflow, но пока не имеет подтверждённого CI run. Он проверяет signed download, но ещё не signed upload, browser E2E или MIME sniffing в backend upload route.
4. Он не обращается к production Supabase, Mirror, Render или секретам.
5. PR #133 остаётся Draft; ни одна предложенная миграция не применялась к облачной базе.

## Следующий обязательный этап

1. Получить фактический успешный run обоих workflows и исправить ошибки, если они появятся.
2. Сверить синтетический fixture с read-only schema export реальной legacy-таблицы, не изменяя её.
3. Добавить signed-upload и браузерные E2E тесты для frontend-потока.

До этих проверок нельзя считать медиатеку интеграционно готовой.

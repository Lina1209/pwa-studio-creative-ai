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

## Важные границы

1. Fixture синтетический. Он описывает только минимальный контракт, ожидаемый SQL-предложениями, и **не является экспортом рабочей схемы**.
2. Этот этап проверяет PostgreSQL DDL, триггеры, ограничения, RLS-политики и функцию сохранения проекта.
3. Он **не проверяет** Supabase Auth HTTP API, JWT, Storage API, private buckets, signed upload/download URLs, байты файлов, MIME sniffing или браузерный сценарий.
4. Он не обращается к production Supabase, Mirror, Render или секретам.
5. PR #133 остаётся Draft; ни одна предложенная миграция не применялась к облачной базе.

## Следующий обязательный этап

После первого успешного запуска PostgreSQL-контракта нужно сверить синтетический fixture с read-only schema export реальной legacy-таблицы, не изменяя её. Затем отдельно поднимать полный одноразовый Supabase stack и проверять настоящий Storage API. До этих проверок нельзя считать медиатеку интеграционно готовой.

# PWA Studio — инвентаризация модулей и безопасная дорожная карта

**Дата среза:** 2026-12-04  
**Репозиторий:** `Lina1209/pwa-studio-creative-ai`  
**Базовая ветка этого документа:** `main`  
**Базовый commit:** `4d27f3a50f6724e8b64e5a46be5ae1799d25711d`  
**Назначение:** read-only аудит исходников и план интеграции. Этот документ не является подтверждением production-ready состояния.

## 0. Правила безопасности

- Не изменять `main`, production Render service или production Supabase в рамках инвентаризации.
- Не выполнять production migrations, grants, RLS changes, Storage mutations/deletions или платные provider calls без отдельного плана и явного согласования.
- Не сливать все открытые PR или всю ветку `integration/canonical-studio-assembly` целиком.
- Не удалять старые ветки, файлы, таблицы или пользовательские материалы в ходе интеграции.
- Все переносы делать малыми тематическими PR с тестами, точными SHA и read-back проверкой.
- Секреты не копировать в GitHub, логи, клиентский код или этот документ.

## 1. Метод и границы аудита

Проверены GitHub metadata и содержимое доступных документов репозитория, ветки `main`, тестовой ветки `feature/unified-generation-foundation`, ветки `feature/studio-generators-foundation`, ряда feature/fix/audit/docs веток, а также PR и интеграционная ветка `integration/canonical-studio-assembly`.

Изучены в частности:
- `docs/GENERATOR_AND_MEDIA_LIBRARY_IMPLEMENTATION_AUDIT_2026-11-30.md`
- `docs/GENERATION_RECONCILIATION_PERSISTENCE_CHECKPOINT_2026-12-03.md`
- `docs/IMPLEMENTATION_ROADMAP.md`
- `docs/ARCHITECTURE_SECURITY_AND_PRODUCT_PLAN.md`
- `docs/RELIABILITY_HARDENING_PLAN.md`
- PR #88 и его описание интеграционного checkpoint.

**Ограничение:** это аудит репозитория и имеющихся тестовых доказательств. В этой работе не выполнялись вход в реальные аккаунты, реальные Supabase Storage round-trip, production database introspection, платные запросы к AI-провайдерам, тестирование на мобильных устройствах или полный пользовательский E2E. Поэтому статусы «частично» и «не подтверждено» намеренно консервативны.

### Значение статусов

- **ГОТОВО** — реализация и релевантное доказательство работы подтверждены в проверенном контексте.
- **ЧАСТИЧНО** — код/интерфейс/контракт есть, но полный рабочий цикл не подтверждён.
- **ОТСУТСТВУЕТ** — законченная реализация не обнаружена в проверенных источниках.
- **НЕИСПРАВНО** — известная ошибка или отключённый endpoint препятствует заявленной функции.
- **НЕ ПРОВЕРЕНО** — недостаточно данных для честной оценки.

## 2. Сводная инвентаризация

| Область | Статус | Основание / что требуется |
|---|---|---|
| Основной веб-интерфейс и навигация | ЧАСТИЧНО | Основные страницы существуют; полный визуальный и функциональный smoke-test не выполнялся |
| FastAPI backend и health endpoint | ГОТОВО (health only) | Тестовый API отвечает; это не доказывает готовность всех маршрутов |
| Supabase Auth | ЧАСТИЧНО | Auth используется; полный цикл guest/user/owner и реальная проверка JWT/JWKS требуют staging |
| Профили и роли | ЧАСТИЧНО | Есть profile/admin authorization work; production identity alignment не подтверждён |
| Изоляция данных пользователей | ЧАСТИЧНО | Есть RLS/owner-scoped contracts; нужен реальный двухпользовательский staging test |
| AI Companion / текстовый чат | ЧАСТИЧНО | Есть AI service и история; нужно проверить все provider fallback, авторизацию и сохранение между аккаунтами |
| Кати | ОТЛОЖЕНО | В рамках текущей задачи не развивать и не подключать голос |
| Prompt Studio | ЧАСТИЧНО | Интерфейс и текстовые AI-пути есть; полный E2E и лимиты требуют проверки |
| Mini Cinema — проекты/сцены | ЧАСТИЧНО | Есть сцены, персонажи, handoff и production-card ветки; сборка конечного видео не подтверждена |
| Библиотека персонажей и референсы | ЧАСТИЧНО | Несколько feature веток; нужны проверка совместимости, доступа и ссылок на медиа |
| Генерация изображений | ЧАСТИЧНО | Есть кандидатный provider adapter и generation contracts; нет подтверждённого реального provider + Storage E2E |
| Генерация видео | ЧАСТИЧНО | Есть задачи/сценарии и интеграционные заготовки; полноценный provider polling, persistence и экспорт не подтверждены |
| Генерация музыки | ЧАСТИЧНО | Есть кандидатный provider work; реальные вызовы, хранение и стоимость не подтверждены |
| Звуковые эффекты | НЕ ПРОВЕРЕНО | Отдельный завершённый модуль не подтверждён |
| TTS / озвучивание | НЕИСПРАВНО В ТЕСТОВОМ API | `/api/voice/speech` описан в OpenAPI, но текущий voice capabilities сообщает browser fallback; серверный TTS не подтверждён и ранее аудитом отмечался как не подключённый |
| Запись голоса | ЧАСТИЧНО | Локальный browser capture не равен облачному ingestion/обработке/хранению |
| Realtime voice | ОТЛОЖЕНО | Не входит в текущую работу; тестовый capabilities endpoint сообщает disabled |
| Медиа-API / приватная медиатека | ЧАСТИЧНО | PR #96/#98 описывают owner-scoped list/detail/upload/download и UI; реальный staging round-trip и cross-owner denial остаются gate |
| Хранение и скачивание файлов | ЧАСТИЧНО | Private Storage contract есть; реальные подписи URL, RLS, лимиты, expiry и recovery нужно проверить |
| Аудиомонтаж / сведение | НЕ ПРОВЕРЕНО | Полный рабочий редактор и экспорт не доказаны |
| Видеоредактор / timeline | ЧАСТИЧНО | Интерфейс/сценарии есть; реальный рендер и экспорт не доказаны |
| Сборка фильма / MP4 export | НЕ ПРОВЕРЕНО | Полный путь от сцен до готового MP4 не подтверждён |
| Гостевой режим | ЧАСТИЧНО | Есть guest-chat work; полная guest session, ограничения и миграция в аккаунт не проверены |
| Личный кабинет пользователя | ЧАСТИЧНО | Профиль/история/медиа work есть; end-to-end и account isolation не проверены |
| Кабинет владельца | ЧАСТИЧНО | Admin auth и owner operations work существуют; единая завершённая панель не подтверждена |
| Учёт AI usage | ЧАСТИЧНО | Таблица/телеметрия использовалась; это не полная бухгалтерия и не invoice reconciliation |
| Кредиты / тарифы / кошелёк | ЧАСТИЧНО | Есть pricing, admission, wallet contracts и тесты; production RPC/schema и реальная оплата требуют отдельных gates |
| Бухгалтерия, доходы/расходы, возвраты | НЕ ПРОВЕРЕНО | Полноценный бухгалтерский контур и reconciled payment ledger не подтверждены |
| Таблицы, сводки, отчёты | ЧАСТИЧНО | Есть контрактные/архитектурные разработки; готовые owner dashboards с реальными данными не подтверждены |
| Помощник владельца | ЧАСТИЧНО | Есть Pixel Work/owner-agent архитектура; production RPC/schema/worker/provider и approval flow отсутствуют |
| Уведомления, сообщения, модерация | ЧАСТИЧНО | Есть отдельные сервисы и hardening ветки; полный пользовательский тест не выполнен |
| CI и автоматические тесты | ГОТОВО (часть контрактов) | Есть успешные unit/contract/synthetic PostgreSQL 17 workflows; это не live production proof |
| Полный production E2E | ОТСУТСТВУЕТ | Нет полного подтверждённого сценария от регистрации до оплаченной генерации, сохранения, экспорта и отчёта |

## 3. Карта ключевых веток

Ветки ниже обнаружены в репозитории на дату среза. Их наличие не означает, что их можно безопасно объединять без проверки diff и зависимостей.

### Базовые / интеграционные
- `main` — контрольная опубликованная линия.
- `feature/unified-generation-foundation` — тестовая генерационная основа; head `c3c3a72688c84a6d34df43b60ac57446e3f528eb`.
- `feature/studio-generators-foundation` — кандидатная сборка генераторов; head `bd608e01040af06fc95cdfd6a3fd8c12ef0bc992`.
- `integration/canonical-studio-assembly` — широкая интеграционная площадка; не production и не готовый релиз.
- `integration/creative-core-pg17-contracts`, `integration/ai-admission-contract` — контрактные интеграции/тесты.

### Генерации и жизненный цикл
- `feature/generation-history-ui-2026-11-30`
- `feature/generation-job-history-api-2026-11-30`
- `feature/generation-job-owner-status-api-2026-11-30`
- `feature/generation-media-atomic-repository-2026-11-30`
- `feature/generation-media-cleanup-worker-cycle-2026-11-30`
- `feature/generation-media-cleanup-worker-cycle-v2-2026-11-30`
- `feature/generation-private-ingestion-adapter-2026-11-30`
- `fix/image-quote-and-atomic-limits`
- `feat/atomic-ai-budget-admission-2026-11-29`

### Персонажи, изображения и Mini Cinema
- `feature/character-library-foundation`, `feature/character-library-v1`
- `feature/character-prompt-continuity`
- `feature/character-reference-to-image-video`
- `feature/image-collection-browser`, `feature/image-favorites`
- `feature/image-version-history`, `feature/persistent-image-gallery`
- `feature/private-image-reference-proxy`, `feature/reuse-saved-image-as-reference`
- `feature/mini-cinema-scene-character-links`
- `feature/mini-cinema-scene-generator-handoff`
- `feature/mini-cinema-scene-production-cards`
- `feature/movie-scene-character-casting`

### Медиа, безопасность и данные
- `feature/private-media-read-api-2026-11-30`
- `design/private-media-api-contract-2026-11-30`
- `feat/media-upload-validation-foundation-2026-11-29`
- `feat/media-byte-signature-validation-2026-11-29`
- `feat/storage-quota-ledger-foundation-2026-11-29`
- `feat/lockdown-direct-storage-writes-2026-11-29`
- `audit/supabase-migration-baseline-reconciliation`
- `audit/production-schema-reconciliation-2026-11-30`
- `audit/private-media-deletion-readiness`

### Кабинет владельца и финансы
- `docs/owner-operations-office`
- `audit/finance-integrity-foundation`
- `docs/finance-credit-source-of-truth-2026-11-30`
- `docs/pixel-work-budget-architecture`
- `docs/pixel-work-durable-admission`
- `docs/pixel-work-isolated-test-plan`
- `docs/pixel-work-live-schema-mapping`
- `docs/pixel-work-supabase-reconciliation`

### Кати — только для сохранения, не для текущего этапа
- `feature/kati-guest-chat-foundation`
- `feature/kati-bounded-context-2026-12-01`
- `feature/kati-russian-live-assistant`
- `feature/kati-browser-voice-test`
- `fix/kati-realtime-cancel-state`

## 4. Критические release gates, уже отмеченные в интеграционном checkpoint

PR #88 прямо фиксирует, что интеграционная ветка — draft и не является production release. Среди незакрытых условий:

1. Проверить JWT signing algorithm/JWKS и owner identity на целевой Supabase.
2. Провести реальный изолированный Storage upload/list/download round-trip для двух пользователей и доказать cross-owner denial.
3. Внедрить согласованные shared atomic upload/download quota и rate limiter.
4. Завершить media inspection/moderation и явные правила публикации.
5. Согласовать browser-side direct writes до изменения permission boundary.
6. Спроектировать новый deletion lifecycle/outbox и отдельный worker; старый deletion prototype признан no-go.
7. Согласовать зависимости generation jobs/outbox/media ingestion и Pixel Work.

### Pixel Work / финансово-агентная инфраструктура

Контракты и synthetic PostgreSQL 17 tests прошли, но production-ready нет:
- нужные production schema/RPC не установлены;
- `PIXEL_WORK_ADMISSION_ENABLED` по умолчанию false;
- нет production worker deployment;
- нет реальных provider callbacks;
- нет полного owner approval/overage flow;
- нет staging verification.

Успешные synthetic PostgreSQL tests — это доказательство контрактов в изолированной среде, но не доказательство того, что production Supabase готов к этим RPC.

## 5. Безопасная последовательность работ

### Фаза A — зафиксировать инвентаризацию
1. Сохранить этот документ и SHA базовой ветки.
2. Составить для каждого кандидата branch/PR: source SHA, base SHA, changed paths, migration files, tests, overlap/conflicts.
3. Пометить superseded/duplicate ветки только после подтверждения, что уникальные изменения перенесены.
4. Ничего не удалять и не сливать в main.

**Выход:** проверенная матрица branch → feature → PR → dependency → status.

### Фаза B — Auth, роли, база и приватность
1. Получить read-only снимок реальных applied Supabase migrations.
2. Сопоставить его с migrations в main и каждой кандидатной ветке; найти коллизии нумерации и schema drift.
3. Проверить JWT/JWKS и соответствие owner identity.
4. В изолированном staging создать guest/пользователя A/пользователя B/owner.
5. Проверить RLS на проектах, generation jobs, коллекциях, персонажах, media assets и Storage objects.
6. Проверить приватный bucket: анонимный доступ запрещён, owner доступ разрешён, чужой аккаунт запрещён, signed URL истекает.
7. Не выполнять production migration/grant/policy mutation до успешной сверки и отдельного approval.

**Выход:** матрица прав и доказательства изоляции.

### Фаза C — единый generation lifecycle
1. Выбрать один canonical contract для quote → admission → reservation → task → provider execution → output validation → private ingestion → settlement.
2. Не считать estimate фактическим списанием.
3. Атомарно резервировать бюджет и idempotency key до платного запроса.
4. Обрабатывать concurrency, duplicate submit, retry и account switching.
5. Использовать durable queue/outbox, leases, heartbeat, fencing и bounded retry.
6. Для неизвестного provider outcome удерживать резерв до reconciliation; не запускать повторно вслепую.
7. Проверять actual provider cost и освобождение неиспользованного резерва.
8. Обеспечить orphan recovery между provider success, Storage upload и DB metadata.

**Выход:** один надёжный механизм для всех модальностей.

### Фаза D — реальные provider staging tests по одному
Для каждого провайдера/модальности: реальный вызов в изолированном staging, polling/status, output validation, private Storage write, read/download, database metadata, actual cost, failure recovery. Сначала изображение, затем музыка, TTS, SFX, видео. Голос Кати и Realtime остаются вне текущего scope.

**Выход:** каждый генератор получает READY только после полного round-trip.

### Фаза E — медиа и производство
1. Запись/загрузка аудио с проверкой размера, сигнатуры, MIME, duration и безопасного декодирования.
2. Private media ingestion, list/detail/download и owner-scoped access.
3. Обработка/нарезка/сведение аудио.
4. Сценарий → сцены → ассеты → монтажная шкала → рендер → MP4 export.
5. Проверка resume/retry/cancel и восстановления после перезапуска.
6. Публикация только через отдельные allowlisted serializers и явные права.

**Выход:** полный production workflow от исходных материалов до готового файла.

### Фаза F — кабинеты, кредиты и бухгалтерия
1. Разделить provider-cost ledger, user-credit ledger, платежи/возвраты и storage quota.
2. Сделать единый источник истины для баланса и транзакций.
3. Добавить тарифы, лимиты, hold/reserve, capture/settlement/refund и reconciliation.
4. Кабинет пользователя: проекты, история, материалы, расходы/кредиты, тариф.
5. Гостевой режим: жёсткие квоты и безопасная конвертация в аккаунт.
6. Кабинет владельца: пользователи, модерация, provider costs, доходы/расходы, ошибки, таблицы и ежедневные/недельные/месячные сводки.
7. Финансовый помощник владельца — только read-only аналитика сначала; write actions позже и только с approval.

**Выход:** реальные цифры из ledger и событий, не декоративные метрики.

### Фаза G — финальное E2E
Сценарии:
- guest → создание ограниченного проекта → регистрация → перенос разрешённых материалов;
- user A и user B: изоляция всех проектов/jobs/media;
- изображение → сохранение → повторное открытие → скачивание;
- музыка/TTS/SFX → сохранение → воспроизведение;
- видео → polling → приватный результат → монтаж/экспорт;
- duplicate submit, timeout, provider error, upload error, process restart, cancel;
- расчёт estimate → reservation → actual settlement → owner report;
- owner dashboard и помощник используют одни и те же проверяемые ledger/events.

**Выход:** release checklist, скриншоты/логи без секретов, тестовые отчёты и rollback plan.

## 6. Definition of Done

Модуль не получает статус READY, пока:
- код находится в выбранной интеграционной ветке и review пройден;
- миграции сверены с фактическим schema baseline;
- unit/contract tests проходят;
- реальные staging tests проходят;
- права доступа и cross-account denial доказаны;
- идемпотентность, ошибки, retry и восстановление проверены;
- стоимость подтверждена фактическими provider usage records;
- медиа сохранены в private storage и доступны только владельцу;
- мониторинг и rollback/repair plan готовы.

## 7. Что делать первым после этого документа

**Следующая задача — не генераторы и не UI.** Сначала создать read-only branch/PR matrix для всех кандидатов, затем провести production Supabase migration baseline reconciliation и Auth/Storage staging plan. Это самый безопасный фундамент для интеграции без потери пользовательских данных.

## 8. Запись о выполненных изменениях

- Создана отдельная ветка `audit/studio-inventory-and-safe-roadmap` от `main` на commit `4d27f3a50f6724e8b64e5a46be5ae1799d25711d`.
- Этот документ добавляется только в audit branch.
- `main`, Render services, Supabase schema/data, Storage files и provider secrets не изменялись.
- PR пока не создаётся до завершения следующей read-only матрицы зависимостей и проверки полноты документа.


## 9. Read-only branch comparison — дополнительная проверка

Сравнение выполнено относительно `main` на базовом SHA `4d27f3a50f6724e8b64e5a46be5ae1799d25711d`. GitHub compare показывает `diverged` для всех перечисленных ниже веток: это означает, что ветки имеют собственную историю и отстают от текущей main. Показатель ahead_by — число уникальных коммитов ветки относительно общего предка, а не число безопасных изменений и не рекомендация к merge.

| Ветка | Уникальные коммиты ahead | Отставание behind | Основные затронутые зоны | Решение |
|---|---:|---:|---|---|
| `feature/unified-generation-foundation` | 175 | 6 | app.js, backend main/config, generation service, migrations 0013/0014, Kati | НЕ сливать целиком; выделять generation foundation отдельно от Kati |
| `feature/studio-generators-foundation` | 207 | 7 | image/music/speech/video providers & services, audio-lab, app.js, tests | Главный источник кандидатных адаптеров; нужна сверка API/контрактов и зависимостей |
| `integration/canonical-studio-assembly` | 472 | 4 | backend, UI, media, finance, Pixel Work, множество workflows | Только интеграционный reference; не использовать как прямую замену main |
| `feature/private-media-read-api-2026-11-30` | 145 | 5 | upload/download, deletion lifecycle, storage middleware, tests | Высокий приоритет после Auth/RLS baseline; deletion prototype требует отдельного no-go review |
| `feature/generation-history-ui-2026-11-30` | 57 | 5 | history/status APIs, worker/outbox proposals, UI | Зависит от canonical generation jobs schema и worker protocol |
| `feature/generation-job-history-api-2026-11-30` | 47 | 5 | job history/status services, proposals 0012–0015 | Сильное пересечение с generation-history-ui; не объединять оба PR без diff-level dedup |
| `feature/character-library-foundation` | 1657 | 7 | app.js, character APIs/assets, AI budget and image-related code | Слишком широкая/долго живущая ветка; извлекать только нужные файлы и коммиты после проверки |
| `feature/mini-cinema-scene-generator-handoff` | 269 | 7 | Mini Cinema, character service, all generator services/providers, app.js | Смешивает несколько доменов; разделить на атомарные части |
| `feat/atomic-ai-budget-admission-2026-11-29` | 26 | 7 | ai_budget_service, config/main, migration, unit tests | Кандидат на отдельный review; проверить совместимость с более новым admission contract |
| `docs/owner-operations-office` | 16 | 6 | owner office spec, consolidation matrix, audit execution plan | Использовать как документационную опору; не считать реализованным кабинетом |
| `audit/supabase-migration-baseline-reconciliation` | 54 | 4 | media/auth contracts, tests, backend, migration audit | Приоритет для read-only schema reconciliation; не запускать миграции автоматически |
| `audit/finance-integrity-foundation` | 798 | 168 | широкие изменения app/backend/finance/wallet/authorization | Не merge; слишком большое отставание и широкий diff, требуется разложение по компонентам |

### Важные выводы сравнения

1. Ветки генераторов и Mini Cinema изменяют одни и те же центральные файлы: `app.js`, `backend/app/main.py`, `backend/app/schemas.py`, `backend/app/core/config.py`, `generation_service.py`, `usage_service.py`. Простое слияние создаст высокую вероятность конфликтов и регрессий.
2. Две ветки истории генераций содержат одинаковый набор ключевых файлов и migration proposals `0012–0015`. Нужно установить, являются ли они разными этапами одной реализации или дубликатами.
3. `feature/unified-generation-foundation` включает Kati и migrations, поэтому переносить её целиком в текущий scope нельзя. Генерационный код необходимо отделить от голосовых функций Кати.
4. Финансовая ветка `audit/finance-integrity-foundation` сильно отстаёт от main (168 коммитов) и затрагивает центральные API/схемы. Её нельзя использовать как готовую базу для владельческого кабинета.
5. Сравнение Git refs не показывает runtime compatibility и не заменяет анализ полного diff, тестов и фактической схемы Supabase.

### Приоритет кандидатов для следующего review

- **P0 — Auth/schema baseline:** `audit/supabase-migration-baseline-reconciliation`, затем private-media contracts.
- **P1 — Generation lifecycle:** job history/outbox/leases + atomic admission; выбрать один canonical proposal set.
- **P2 — Provider adapters:** `feature/studio-generators-foundation`, извлекать по одному провайдеру/сервису.
- **P3 — Mini Cinema:** scene handoff и character links после стабилизации генерационных API.
- **P4 — Owner office/finance:** начать с документации и read-only reporting; финансовые записи и wallet не включать до schema reconciliation.
- **Отложено:** Kati voice/realtime и все Kati-specific UI changes.

### Что ещё требуется для полноценной матрицы PR

Git compare branch-level выполнен для перечисленных кандидатов. Перед любым переносом остаётся сделать PR-level review: проверить open/closed/merged, точные head/base SHA, changed files, миграции, workflow results, review comments и superseded status. Не все ветки имеют открытый PR, поэтому branch inventory и PR inventory должны оставаться отдельными списками.

## 10. Изменения после первоначального документа

- Добавлено сравнение 12 ключевых веток с main на точном SHA.
- Добавлены оценки divergence, перекрывающихся файлов и рисков интеграции.
- Уточнены приоритеты: сначала Auth/schema baseline, затем media security и canonical generation lifecycle.
- Изменена только эта audit-ветка; production main, Render и Supabase не менялись.


## 11. PR-level inventory and migration baseline review (2026-12-04)

### 11.1 Pull request state and dependency findings

Read-only review of the repository PR list and selected PR metadata:

| PR | State | Base → head | Scope / finding | Decision |
|---|---|---|---|---|
| #24 | Open, draft | main → `feature/unified-generation-foundation` (base SHA `4d27f3a`; head SHA `c3c3a72`) | 24 files, ~2.6k additions; generation pipeline plus Kati-related changes | Do not merge as-is; split Kati and validate migration/API contracts |
| #26 | Open, draft | `feature/kati-guest-chat-foundation` → `feature/studio-generators-foundation` (base SHA `b77d835`; head SHA `bd608e0`); this PR is stacked on the Kati guest-chat branch, not directly on main | 34 files, ~3.4k additions; shared provider/generator foundation | Review adapter-by-adapter; not a release-ready provider validation |
| #48 | Open, draft | main → `docs/owner-operations-office` (base SHA `4d27f3a`; head SHA `68f08ae`) | 3 files, ~1.1k additions; design/spec material | Documentation/spec only; not a deployed owner console |
| #88 | Open, draft, reported non-mergeable | main → `integration/canonical-studio-assembly` (base SHA `4d27f3a`; head SHA `e1a628a`) | 259 files, ~28.1k additions; very broad integration assembly | Do not merge wholesale; resolve divergence and split into domain slices |
| #57 | Closed, not merged | main → `feature/private-media-read-api-2026-11-30` | 50 files, ~4.9k additions; private media API proposal | Closed without merge; branch remains candidate only, not mainline implementation |
| #58 | Open, draft | main → `proposal/generation-jobs-outbox-postgres17-2026-11-30` (base SHA `4d27f3a`; head SHA `65de932`) | 17 files; owner-scoped jobs and transactional outbox proposal | Foundational dependency for #63/#64; review schema and worker contract before implementation |
| #63 | Open, draft | `proposal/generation-jobs-outbox-postgres17-2026-11-30` → `feature/generation-job-owner-status-api-2026-11-30` | 5 files; owner-scoped generation status | Stacked on #58; do not treat as independently mergeable into main |
| #64 | Open, draft | `feature/generation-job-owner-status-api-2026-11-30` → `feature/generation-job-history-api-2026-11-30` | 5 files; bounded job history | Stacked after #63; merge only as a reviewed sequence |
| #65 | Open, draft | `feature/generation-job-history-api-2026-11-30` → `feature/generation-history-ui-2026-11-30` | 4 files; private generation history UI | Depends on #64 and its API contract |
| #108 | Closed, merged | `audit/supabase-migration-baseline-reconciliation` → `integration/canonical-studio-assembly` (merged commit `a662f5e`; not main) | 3 documentation/audit files; baseline reconciliation and read-only catalog/security review | Merged into integration branch only, not main. Use as evidence, not as production migration approval |

PR status is not equivalent to deployment status. Closed-but-unmerged PRs are not incorporated merely because their branches or commits exist. The selected PR metadata did not prove production runtime behavior.

### 11.2 Canonical migration directory inventory

The `main` branch and `audit/supabase-migration-baseline-reconciliation` branch have identical file names and blob SHAs in `supabase/migrations/` at the time of inspection:

- `0001_initial_schema.sql`
- `0002_storage_and_moderation.sql`
- `0003_ai_usage_metering.sql`
- `0004_assistant_chat_history.sql`
- `0005_cloud_projects_and_storage.sql`
- `0005_moderation_admin.sql`
- `0006_notifications.sql`
- `0007_direct_messages.sql`
- `0008_user_blocks.sql`
- `0009_user_profiles.sql`
- `0010_unique_profile_display_names.sql`
- `0011_allow_direct_message_notifications.sql`

**Important defect in migration packaging:** there are two different files numbered `0005`. This makes a numeric migration ledger ambiguous and can break ordered migration tooling or cause one script to be skipped/treated as a duplicate. Do not rename or replay either file against the live project until the live migration ledger and deployed schema are reconciled.

The main branch also contains `supabase/proposed/20261203_generation_reconciliation.sql`. It is explicitly marked PROPOSED ONLY and refers to `customer_generation_jobs`, `generation_outbox`, and provider-state columns. It is not in the canonical migration directory and must not be applied to production based on its presence in the repository.

### 11.3 Migration safety and dependency conclusions

1. PR #108 is an audit artifact merged into the integration branch; it does not make the integration branch or main production-ready.
2. The reconciliation SQL is a proposal, not an approved migration. Its referenced objects must first be proven to exist in the canonical schema and tested in a disposable PostgreSQL 17 baseline.
3. The duplicate `0005` prefix is a release blocker for automated migration sequencing until resolved with a forward-only, ledger-aware plan.
4. The two migration directories inspected (`main` and the reconciliation branch) match byte-for-byte by Git blob SHA; this is not proof that the live Supabase migration ledger matches either directory.
5. No production SQL, migration ledger, RLS policy, grant, Storage setting, or Supabase data was changed during this review.

### 11.4 Updated dependency order

- **Gate A — Schema truth:** obtain/verify the live Supabase migration ledger and catalog snapshot; compare with all 12 canonical SQL files and the two `0005` scripts. Do not execute migrations.
- **Gate B — Auth and isolation:** review Auth trigger/profile ownership, RLS, grants, Storage bucket/policies, and run two-user isolation tests in a disposable environment.
- **Gate C — Private media:** only then re-open the closed #57 branch and its security follow-ups; verify upload/read/delete lifecycle and worker cleanup independently.
- **Gate D — Generation lifecycle:** review #58 → #63 → #64 → #65 as a dependency chain, deduplicate overlapping history branches, and test outbox lease/fencing/retry semantics.
- **Gate E — Providers:** bring in one adapter at a time from the generators foundation, with provider sandbox tests and usage-cost reconciliation.
- **Gate F — Owner/finance:** keep #48 as design input; do not enable wallet/credit writes until schema, admission, settlement, and audit invariants are proven.
- **Kati voice/realtime remains postponed**, per current scope.



### 11.5 Corrections from the fresh live-catalog evidence

The integration-branch catalog report contains an important correction to an earlier AI-usage schema note:

- The fresh 2026-12-03 live catalog snapshot reports `public.ai_usage.provider` and `public.ai_usage.model` as **NOT NULL**, matching `0003_ai_usage_metering.sql`.
- An earlier PR #106 note that described those fields as nullable is superseded and must not be used as the migration basis.
- The live `ai_usage` table did not contain `cached_input_tokens` in that snapshot. The nullable field remains a proposal only; NULL must retain the meaning “unknown” if later approved.
- The same report records 19 public tables with RLS enabled, 151 public columns, 200 constraints, 48 indexes, 19 policies, 3 table triggers, and 6 routines at the time of its read-only capture.
- Both `studio-media` and `studio-exports` were reported private. User-scoped object policies applied only to `studio-media`; `studio-exports` remained server-only. The old `0002_storage_and_moderation.sql` conflicts with this boundary and is unsafe to replay.
- The catalog/security reports are documentation merged into the integration branch by PR #108. They are not a new live query performed in this audit turn; live facts should be re-captured before any schema change.



## 12. Direct read-only Supabase baseline and security re-check (2026-12-04)

**Target confirmed:** project `kpfhliahuhdwskldilrl`, “Lina1209's Project PWA Studio Cr AI”, region `eu-central-1`, PostgreSQL 17.12, status `ACTIVE_HEALTHY`. The linked project list also exposed a separate “Mirror AI Studio” project; it was not queried for this audit. All following database checks targeted the PWA Studio project only.

### 12.1 Migration ledger — current finding

- Supabase `list_migrations` returned an empty migration list.
- A direct catalog lookup found no `supabase_migrations.schema_migrations` relation.
- The separate `storage.migrations` relation contains 82 rows (latest observed Storage migration timestamp: 2026-11-25). This is the Storage subsystem's internal migration history, **not** the application's Supabase CLI migration ledger.
- Therefore the earlier concern is confirmed: the application repository has no verifiable Supabase migration history in the canonical project. Do not stamp the repository files as applied and do not replay them.

### 12.2 Live public schema snapshot

Read-only catalog query and verbose table inventory returned:

| Check | Result |
|---|---:|
| Public base tables | 19 |
| Public tables with RLS enabled | 19 |
| Public tables without RLS | 0 |
| Public RLS policies | 19 |
| Storage object policies | 4 |
| Total policies across public + storage | 23 |

The 19 public tables are: `admin_audit_log`, `ai_usage`, `assistant_conversations`, `assistant_messages`, `characters`, `conversation_threads`, `direct_messages`, `kati_realtime_voice_usage`, `media_assets`, `profiles`, `projects`, `scenes`, `studio_prompts`, `user_blocks`, `user_notifications`, `user_profiles`, `user_reports`, `user_suspensions`, and `voice_profiles`.

Observed application row counts are small (for example, 7 projects, 16 AI usage rows, 7 assistant conversations, 24 assistant messages). Counts are diagnostic only; no row contents or user identifiers were read.

### 12.3 Grants and access boundaries

- No direct `anon` table grants were returned for `public`.
- `authenticated` has grants on 15 application-facing public tables.
- `service_role` has grants on all 19 public tables.
- `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, and `user_suspensions` remain server-managed: no authenticated grants were observed.
- All 19 public tables have RLS enabled. This is positive baseline evidence, but it does not replace two-user adversarial isolation tests.

### 12.4 Storage snapshot

Both buckets are private:

| Bucket | Public | Limit | MIME allowlist |
|---|---:|---:|---|
| `studio-media` | false | 100 MiB | image, audio and video types |
| `studio-exports` | false | 1 GiB | MP4/QuickTime video, MP3/WAV audio and SRT |

Exactly four authenticated `storage.objects` policies were observed, all restricted to `studio-media` and the first path segment matching the caller's `auth.uid()`: SELECT, INSERT, UPDATE and DELETE. No direct authenticated object policy for `studio-exports` was observed. Preserve the server-only export boundary.

### 12.5 Current advisor findings

The live project issue report returned these warnings/information items:

| Finding | Count | Assessment |
|---|---:|---|
| SECURITY DEFINER callable to anon | 2 functions | `handle_new_user()` and `rls_auto_enable()` have default EXECUTE ACLs; both return trigger/event_trigger and are registered for trigger use. Advisor flags the RPC surface; verify the direct RPC behavior and harden ACLs only after a disposable trigger test. |
| SECURITY DEFINER callable to authenticated | 3 functions | Same two trigger-only functions plus `is_admin()`. The latter is intentionally used by RLS and is restricted to authenticated/service roles; inspect its body and caller identity before any change. |
| Leaked-password protection disabled | 1 Auth setting | Security improvement recommended; dashboard setting change requires owner approval. |
| Auth RLS init-plan | 18 policies | Performance warning: wrap stable auth calls as `(select auth.uid())` where semantically correct; preserve policy predicates and test. |
| Multiple permissive policies | 6 findings | Two on `profiles`, four on `projects`. The two project ALL policies have equivalent owner predicates and are redundant; do not drop until policy/behavior tests confirm equivalence. |

The four RLS-enabled/no-policy tables remain consistent with the service-managed design. Unused-index notices were also returned; do not drop indexes based only on a low-traffic snapshot.

### 12.6 Current security conclusion

**Positive:** RLS is enabled on every public table; no direct anon table grants were observed; sensitive operational tables are not granted to authenticated; both Storage buckets are private; exports have no direct user object policy.

**Needs work:** duplicate permissive policies, 18 auth init-plan warnings, trigger-function EXECUTE ACL review, and disabled leaked-password protection.

**Not yet proven:** actual user-to-user isolation over authenticated API calls, signup trigger behavior under real Auth flows, upload/download/delete round trips with two users, server export authorization, and complete media ownership cleanup. These require controlled test identities and non-production test data.

No DDL, DML, grants, policies, Auth settings, Storage settings, migration history, secrets, or deployments were changed. All SQL issued in this stage was read-only SELECT/catalog inspection.


### 12.7 Supabase development branch availability

The linked project currently lists one Supabase development branch named `main` with a preview project marked `ACTIVE_HEALTHY`, `with_data=false`, and status `FUNCTIONS_DEPLOYED`. This is a possible place to investigate a disposable test workflow, but it is not assumed to be a safe test target until its purpose, billing/branch behavior, and isolation from production are confirmed. No branch was created, reset, rebased, merged, or modified during this audit.


## 13. Auth, registration, profile and role review (2026-12-04)

This section is based on read-only inspection of the live PWA Studio Supabase catalog and the current `main` source. No test users were created and no writes were made.

### 13.1 Registration and session flow

- The browser uses Supabase Auth `signUp()` with email, password and `display_name` user metadata. When Supabase returns no session, the UI explicitly asks the user to check email and confirm the address before signing in.
- Sign-in uses `signInWithPassword()`; password recovery uses `resetPasswordForEmail()`.
- The Auth state listener refreshes the UI and reloads account-scoped features after session changes.
- Live database catalog confirms an `AFTER INSERT` trigger on `auth.users`: `on_auth_user_created` invokes `public.handle_new_user()`.
- The live `handle_new_user()` inserts `NEW.id`, `NEW.email` and the optional `display_name` metadata into `public.profiles`, with `ON CONFLICT (id) DO NOTHING`. The profile ID is therefore tied to the Auth user UUID. This is a positive structural finding; the real email-confirmation/signup transaction still needs a controlled staging test.

### 13.2 Profile ownership and public directory

- `public.profiles.id` is the primary key and a foreign key to `auth.users(id)` with `ON DELETE CASCADE`.
- Live RLS policies on `profiles` permit authenticated users to read their own row (or admins), update their own row, and permit the admin policy through `is_admin()`.
- Important privilege check: authenticated has table-level SELECT only on `profiles`; its column-level UPDATE grants are limited to `avatar_url` and `display_name`. There is no authenticated UPDATE grant on `role`, `id`, `email`, or timestamps. The role column is SELECT-only for authenticated. Together with the row policy, this prevents a normal client from promoting itself through direct table update under the inspected grants.
- The live role constraint allows only `admin` or `creator`.
- `public.user_profiles` is a separate, minimal public-directory profile table. Authenticated users have SELECT only; writes are performed through the backend using the server-only service-role key. Its RLS allows reading public/listed profiles or the caller's own profile.
- The backend profile service derives the profile owner UUID from the verified request identity, validates username/display-name/bio/visibility fields, and returns a restricted public projection for other users. It does not accept an arbitrary owner UUID for self-update.
- Public directory defaults in the current schema are `visibility='public'` and `show_in_directory=true`. This is intentional for a public creator directory but should be clearly disclosed in the UI and verified against product privacy expectations before launch.

### 13.3 Backend JWT and administrator identity

- `get_current_user()` validates bearer JWTs using the Supabase JWKS endpoint, allowed asymmetric algorithms ES256/RS256, audience `authenticated`, issuer `<SUPABASE_URL>/auth/v1`, and required `exp/sub/iss/aud` claims.
- The server derives the user UUID from the verified `sub` claim. Admin authorization is not taken from browser-supplied role metadata.
- Role assignment prefers immutable `OWNER_USER_ID` (verified user UUID). If it is unset, code falls back to matching the verified email claim against `OWNER_EMAIL`. The fallback is explicitly transitional in source comments.
- The source review cannot establish which owner variable is currently configured in Render because environment values were not read. Do not print or share secret values. Confirm only the presence of `OWNER_USER_ID` and whether it matches the intended owner UUID using the Render environment dashboard; do not rely on `OWNER_EMAIL` as the long-term identity anchor.
- `/api/auth/me` and `/api/admin/me` use the same verified dependency; admin routes use `require_admin`.

### 13.4 Profile function and trigger ACL notes

- The live `is_admin()` function is SECURITY DEFINER with a fixed `search_path='public'` and checks `profiles.id=auth.uid()` plus `role='admin'`. It is used by the profile RLS policy; retain its caller-identity semantics when reviewing ACL changes.
- The live `handle_new_user()` is a SECURITY DEFINER trigger function with fixed `search_path='public'`; it inserts the Auth-generated UUID and metadata, not a browser-supplied ID.
- The `user_profiles` display-name uniqueness trigger serializes normalized names with an advisory transaction lock. Its source migration revokes EXECUTE from PUBLIC/anon/authenticated and grants service_role; current live advisor findings about trigger-only function ACLs must still be assessed against exact live ACLs before any hardening change.
- The `rls_auto_enable()` event-trigger function is unrelated to user registration and should be reviewed separately as a database hardening item.

### 13.5 Status and remaining verification

| Check | Status | Evidence / next step |
|---|---|---|
| Browser registration/sign-in/recovery implementation | **PARTIAL — source confirmed** | UI calls Supabase Auth; staging email-confirmation test remains |
| Auth-to-profile trigger | **STRUCTURALLY READY; runtime not tested** | Live trigger and function definition confirmed; run a synthetic signup only in an approved disposable environment |
| Profile UUID ownership | **READY at schema level** | FK and trigger both use Auth UUID |
| Self-promotion through `profiles.role` | **BLOCKED by inspected grants** | Authenticated has no UPDATE grant on role; keep this boundary |
| Public directory profile writes | **SERVER-MANAGED** | Authenticated SELECT only; backend service derives caller UUID |
| Backend JWT validation | **IMPLEMENTED in main source** | JWKS, issuer, audience, expiry and subject checks present; live token tests remain |
| Owner identity configuration | **NOT VERIFIED** | Confirm presence of `OWNER_USER_ID` in Render without exposing values |
| Two-user cross-account isolation | **NOT TESTED** | Requires disposable environment and synthetic accounts |
| Email confirmation / recovery delivery | **NOT TESTED** | Requires controlled mailbox test and Auth configuration review |

**No-go:** do not test role escalation or cross-user writes against production accounts. Do not alter grants, policies, functions, Auth settings or trigger definitions in this phase. The next safe step is to confirm the test project's isolation and owner identity configuration, then request explicit approval before creating synthetic test users or writing test rows.



### 13.6 Policy-by-policy isolation review

A fresh read-only query of all live `public.pg_policies` rows confirms 19 policies. The important boundaries are:

| Data area | Live policy shape | Assessment |
|---|---|---|
| `projects`, `characters`, `scenes`, `media_assets`, `studio_prompts`, `voice_profiles` | Owner-scoped ALL policies: row owner UUID must equal `auth.uid()` in both USING and WITH CHECK | Correct ownership pattern at policy level; still requires two-user negative tests |
| `assistant_conversations` | ALL only where `user_id=auth.uid()` | Correct owner predicate |
| `assistant_messages` | ALL requires own `user_id` and parent conversation owned by caller | Stronger parent-child ownership check |
| `conversation_threads`, `direct_messages` | Authenticated SELECT only; participant membership is checked through the thread | Writes remain server-mediated; test participant and non-participant reads |
| `user_notifications`, `user_blocks` | Authenticated SELECT only for caller-owned rows | Server-mediated writes |
| `user_reports` | Caller can insert only with own `reporter_user_id`; read only own reports | Appropriate client boundary; moderation writes remain server-side |
| `profiles` | Own profile read/update; admin policy via `is_admin()` | Role column cannot be updated by authenticated under observed grants |
| `user_profiles` | Public/listed directory rows or own row; authenticated SELECT only | Backend service-role writes with user UUID derived from verified JWT |

Two live `projects` ALL policies have equivalent owner predicates (`owner_id=auth.uid()` and `auth.uid()=owner_id`). They are redundant but semantically equivalent in the current snapshot. The overlapping `profiles` policies also remain flagged by the advisor; do not remove or rewrite policies until an automated policy-equivalence test is prepared.

The live policy list does not by itself prove that backend service-role requests are scoped correctly: service-role calls bypass RLS. The profile service was inspected and does derive the target self-profile UUID from the verified `StudioUser.user_id`; other service modules still require a complete endpoint-by-endpoint owner-filter review and runtime cross-account tests.

### 13.7 Test-environment gate refresh

A fresh Supabase branch listing still returns one branch, `main`, with a preview project marked `ACTIVE_HEALTHY`, `with_data=false`, and `persistent=false`. This is encouraging for disposable tests, but the branch's intended ownership, lifecycle, and any plan/billing implications have not been confirmed. It has not been modified.

The Render environment values and current production/test health responses were not accessible through the available read-only connections in this pass. Therefore the presence and correctness of `OWNER_USER_ID`, production Auth configuration, and test API Auth readiness remain unverified. Never expose environment values in the audit; verify only variable presence and expected identity through the Render dashboard.



## 14. Controlled two-user isolation test — execution gate (2026-12-04)

The user explicitly approved creating two synthetic test accounts in the existing Supabase preview environment. Before any write, the branch endpoint was revalidated.

- Supabase lists a branch record named `main` with branch ID `eb70903e-0096-4a75-9f15-fa8eab07a410`, `persistent=false`, `with_data=false`, and preview status `ACTIVE_HEALTHY`.
- The branch listing's `project_ref` and `parent_project_ref` both resolve to the production project ref `kpfhliahuhdwskldilrl`; the linked project listing exposes only the production project. The available Supabase connector does not expose a separate preview project ref, branch-specific API URL, or branch-specific Auth admin operation.
- Passing the branch UUID to project-level Supabase tools is rejected because those tools require a 20-character lowercase project ref. The only resolvable project ref is production.
- Consequently, **no synthetic accounts were created and no writes were attempted**. This is a deliberate safety stop: the test target cannot yet be proven separate from production using the available connection.
- Supabase's current branching documentation states preview branches have their own database, API endpoint, Auth settings and storage, and are isolated. However, the actual branch-specific ref/URL must be read from the dashboard before any test operation is performed.

### Required safe continuation

1. In Supabase dashboard, open the PWA Studio project and use the branch selector to switch from Production to the preview branch.
2. While the preview branch is selected, open Settings → API (or API Keys) and copy only the branch Project URL / project ref. Do not share secret or service-role keys.
3. Verify the ref is different from production `kpfhliahuhdwskldilrl`. Confirm the preview is still `ACTIVE_HEALTHY`.
4. Only then create two clearly labelled synthetic users, sign them in against the preview endpoint, and perform cross-account SELECT/UPDATE denial tests on disposable rows. Never create users or test rows in production.
5. Remove the synthetic accounts and disposable rows after recording results, if the branch supports safe cleanup.

Status: **APPROVED BY USER, BLOCKED ON VERIFIED PREVIEW PROJECT REF**. No production or preview data was changed in this step.


## 8. Обязательное сохранение проекта Кати — отдельный параллельный трек

**Уточнение к формулировке раздела 3:** «Кати — только для сохранения» означает, что её нельзя потерять или смешивать без проверки с общей интеграцией генераторов. Это НЕ означает отказ от Кати, заморозку всей работы или разрешение удалить её ветки. По прямому решению владельца проекта Кати остаётся самостоятельным приоритетным продуктовым направлением. Её работу сохранять полностью, интегрировать поэтапно и проверять отдельно.

### Зафиксированные ветки и PR на дату проверки 2026-12-04

- `feature/kati-test-cors` — backend WebRTC/Realtime test slice; PR #113, base `feature/unified-generation-foundation`, head SHA `a151d0f59217e039a3006dc461de7e1c14a71c20`. Сравнение с указанной base: 16 commits ahead, 0 behind. Добавляет CORS для изолированного тестового UI, серверное хранение владельца/состояния Realtime call, authenticated activate/close и sideband lifecycle, focused API tests. Realtime остаётся opt-in и disabled by default.
- `feature/kati-browser-voice-test` — UI WebRTC test slice; PR #112, base `fix/movie-sync-account-guards`, head SHA `0a1cf9bb70b49060e1ee5f1ffcb2054495b953e8`. Сравнение с указанной base: 7 commits ahead, 0 behind. Сохраняет browser SpeechRecognition/speechSynthesis fallback и добавляет отдельный gated WebRTC live conversation control. API key не отправляется в браузер. Browser/microphone E2E ещё не подтверждён.
- `fix/kati-realtime-cancel-state` — PR #111, base `feature/unified-generation-foundation`, head SHA `2746810f8062820288e64eddfbbed28385d8bb59`. Сравнение с base: 4 commits ahead, 0 behind. Исправляет stuck startup lock при отмене, сохраняет защиту от позднего microphone permission и добавляет lifecycle regression contract.
- `feature/kati-russian-live-assistant`, `feature/kati-bounded-context-clean-2026-12-01`, `feature/kati-explicit-memory-stacked-2026-12-01`, `feature/kati-guest-chat-foundation`, `feature/kati-bounded-context-2026-12-01`, `fix/kati-canonical-name`, `fix/kati-guest-chat-rebased`, `docs/kati-voice-and-presence-roadmap`, а также все связанные docs/tests/assets — не считать ненужными только по имени или возрасту. Сначала сравнить их уникальные изменения и lineage.
- PR #94 (`feat: bound Kati context and standardize assistant identity`) подтверждён как MERGED 2026-12-03 в `integration/canonical-studio-assembly` (merge commit `81c715e88467d8f058a8625a727ea8d599647873`), НЕ в `main`. Он закрепил отображаемое имя Кати/Катарина и варианты распознавания, лимит контекста 12 ходов / 16 000 символов, хронологический порядок и focused tests. PR #88 остаётся draft. Эта интеграция не заменяет отдельный голосовой трек.
- PR #88 остаётся draft и не является разрешением сливать всю integration ветку.

### Проверенные сигналы и границы

- GitHub Actions для backend Kati branch на commit `a151d0f`: запуски #1053 и #1054 ранее показаны владельцем как Success. Это подтверждает только соответствующие CI checks, не реальный разговор с микрофоном.
- Изолированные тестовые Render endpoints: backend `https://pwa-studio-kati-test.onrender.com`; UI `https://pwa-studio-pr-6-ui-test.onrender.com`. Не переключать production UI/API на них без отдельной проверки и согласия.
- OpenAI Realtime test project использует backend-only secret `OPENAI_API_KEY`; не читать, не копировать и не выводить ключ. `AI_PROVIDER=deepseek` и `AI_MODEL=deepseek-flash` в основном проекте не менять. Realtime должен оставаться выключенным по умолчанию и включаться только через явный test gate.
- Ранее зафиксированный тестовый backend health/API не доказывает работу browser microphone, permission flow, SDP/WebRTC, sideband close или полноценного диалога. Нужен отдельный ручной E2E на тестовых endpoints, с контролем стоимости и явным действием пользователя.
- Не считать браузерный 10-минутный таймер серверным hard cap. Отдельно проверить provider-call cleanup при ошибке DB insert, malformed/missing Location, серверный watchdog/duration cap, ownership, activate/close races и provider-side close confirmation.
- Продуктовая спецификация Кати остаётся обязательной: единый персонаж/имя/характер, русскоязычное общение, лёгкий мобильный 2D/2.5D аватар, голос только по действию пользователя, изоляция историй, защита секретов/личных данных, лимиты расходов и owner moderation. Нейросетевой TTS, потоковый голос, настоящая phoneme/viseme lip-sync и 3D runtime не объявлять готовыми без фактической проверки.

### Правило дальнейшей работы

1. Сохранить все Kati ветки и PR; ничего не удалять и не закрывать автоматически.
2. Составить отдельную Kati branch/PR матрицу: head/base SHA, unique commits, изменённые файлы, тесты, зависимости, CI и статус ручного E2E.
3. Сначала объединять только узкие проверенные Kati slices на согласованную актуальную integration base, не переносить старые большие ветки целиком.
4. Отдельно провести read-only review backend lifecycle и UI flow, затем isolated test E2E. Никаких production deploy, Supabase migrations, paid Realtime activation или merge в main без отдельного согласия.
5. Сохранять исходные документы, аватар SVG, демо, тесты и все полезные образцы; не удалять материалы Кати при cleanup/branch consolidation.


## 9. Branch comparison findings — read-only pass, 2026-12-04

A REST branch snapshot confirms 121 branches including `main`. This pass compared the following additional groups against `main`; it is not yet a completed per-file review of all 121 branches.

### 9.1 Audit branch family: related checkpoints, not independent full implementations

- `audit/ai-cost-settlement-recovery`, `audit/ai-usage-cache-schema-contract`, and `audit/modality-cost-accounting-contract` share the same 52-commit / 59-file integration base (each 4 commits behind main). Pairwise comparisons show each latter branch differs from `audit/ai-cost-settlement-recovery` by exactly one additional document commit:
  - `docs/AI_USAGE_CACHE_TOKEN_SCHEMA_CONTRACT_2026-12-03.md`
  - `docs/MODALITY_AWARE_AI_COST_ACCOUNTING_CONTRACT_2026-12-03.md`
- `audit/private-media-deletion-readiness` shares the same broad base but has its own deletion-readiness document; it is not a separate independent backend implementation.
- `audit/shared-quota-rate-limit-design` is a later checkpoint (69 ahead / 4 behind main, 65 changed files) adding shared-quota workflow, concurrency fixture and design document. Treat as a candidate checkpoint to inspect, not a merge-ready PR.
- `audit/supabase-migration-baseline-reconciliation` is a 54-ahead / 4-behind checkpoint with provenance, live-catalog and grants/storage audit docs. Its evidence is important; it does not authorize schema changes.
- `audit/mainline-followup-2026-11-29` is a small documentation-only branch (5 ahead / 7 behind main).
- `audit/current-project-review-2026-12-01` is a separate 22-commit documentation review focused on Graphify, token economy, generation recovery and payments.

**Disposition:** retain these as evidence/checkpoints while extracting the unique latest documents into one canonical audit register later. Do not merge sibling audit branches wholesale; that would duplicate large shared ancestry and create avoidable conflicts.

### 9.2 Oversized historical branches: do not use as merge bases

- `audit/finance-integrity-foundation`: 798 ahead / 168 behind main, 283 changed files, including many backend services, tests and migrations through `0103`. This is a large historical line, not a safe patch to merge.
- `audit/full-project-review`: 1,037 ahead / 170 behind main, 162 changed files; overlaps much of the same broad historical implementation. Pairwise comparison against finance branch shows substantial divergence (1,037 vs 800 commits in opposite directions).
- `integration/canonical-studio-assembly`: 472 ahead / 4 behind main at the recorded head, 259 changed files in PR #88; draft and not mergeable at last read. It is an integration checkpoint, not production-ready.
- These ahead/behind counts are Git graph counts, not a measure of unique useful features or code quality.

**Disposition:** keep for forensic reference and selective extraction only. Any migration in these branches requires separate provenance review against the actual applied Supabase migration ledger. Never apply their migrations merely because they are numbered or tests pass.

### 9.3 Design and generator foundation

- `design/atomic-generation-credit-reserve-2026-11-30`: 288 ahead / 7 behind main, 74 changed files, including provider implementations, quote/reservation design, migration drafts and compatibility tests. High-value source material, but broad and migration-sensitive; selective extraction only.
- `docs/generation-jobs-lifecycle-2026-11-29` and `docs/generator-studios-architecture-2026-11-29` are near-identical siblings: 56 vs 55 ahead / 7 behind, with the same security, media validation, quota and moderation foundation. Their difference is one generation-lifecycle document.
- `docs/media-upload-api-contract-2026-11-29` is an earlier 46-ahead / 7-behind checkpoint of the same media/security family.
- `design/private-media-api-contract-2026-11-30` and `docs/canonical-community-data-contract-2026-11-30` are isolated single-document additions.
- `docs/finance-credit-source-of-truth-2026-11-30` is 16 ahead / 6 behind and contains a focused finance/creator permission and unified generator integration audit.
- `docs/ai-content-presenter-studio-2026-12-01` contains a concise product architecture addition for the AI content presenter/social studio direction.
- `diagnostics/storage-auth-audit-2026-11-23` is 95 commits behind main with no unique changed files in the compare result; mark as stale candidate, but preserve until branch/PR references are checked.

**Disposition:** generator and media work should be decomposed into contracts, backend slices, tests and migrations. Do not merge the large design branch or old media branch as a single unit.

### 9.4 Pixel Work lineage

The Pixel Work docs branches form a staged progression rather than unrelated features:
- `docs/pixel-work-budget-architecture`: 7 commits / 7 changed files beyond main.
- `docs/pixel-work-durable-admission`: 8 commits / 8 files, adding durable admission design.
- `docs/pixel-work-live-schema-mapping`: 10 commits / 10 files, mapping production schema.
- `docs/pixel-work-isolated-test-plan`: 11 commits / 11 files, includes isolated test plan and schema reconciliation.
- `docs/pixel-work-live-schema-snapshot` and `docs/pixel-work-migration-baseline-audit`: later 18-commit checkpoints with workflow and live-schema/migration evidence.
- `docs/pixel-work-agent-spec` is a small 2-commit documentation checkpoint.
- `docs/owner-operations-office` has owner-office spec and consolidation plan (16 ahead / 6 behind).

This confirms useful staged work, but PR #88 records Pixel Work as synthetic PostgreSQL 17 tested only; production schema/RPC and worker rollout remain disabled/not deployed. Keep planning, policy and isolated test artifacts. Do not enable production admission or deploy a worker based on CI alone.

### 9.5 Kati: preservation and dependency map refinement

All Kati branches remain protected from cleanup. Pairwise comparisons show that their differences are real and should not be flattened into one arbitrary branch:

- `feature/kati-bounded-context-2026-12-01` vs `feature/kati-bounded-context-clean-2026-12-01`: the clean branch contains 7 commits not in the earlier branch, while the earlier branch has 27 commits not in clean. The clean branch is a targeted context-service/UI update; preserve both until unique changes are reviewed.
- `integration/kati-context-and-identity` is a later shared integration checkpoint but contains broader auth/schema/test material too; do not copy it wholesale into the isolated voice branch.
- `feature/kati-explicit-memory-stacked-2026-12-01`, `feature/kati-user-controlled-memory-2026-12-01`, and `proposal/kati-explicit-memory-2026-12-01` are distinct memory-design/implementation artifacts. The user-controlled-memory branch adds UI/schema/test and a migration draft; proposal branch adds a standalone architecture document. Preserve and review privacy, consent, deletion and data-boundary semantics before any migration.
- `feature/kati-guest-chat-foundation` and `fix/kati-guest-chat-rebased` are separate historical lines with substantial divergence; preserve both and compare their actual feature intent before consolidation.
- `feature/kati-russian-live-assistant` is an older broader Kati implementation line; the later isolated test CORS/Realtime branch is based on `feature/unified-generation-foundation`, not a direct continuation of that old branch.
- `docs/kati-voice-and-presence-roadmap` is a single-document roadmap; it should be retained as product context, not merged as a code feature.
- PR #111 is based on `feature/unified-generation-foundation`, while PR #112 is based on `fix/movie-sync-account-guards`. Their current PR bases differ; do not retarget or merge them without checking the dependency graph and testing on a common isolated base.

**Kati safety rule:** preserve every avatar asset, demo, spec, voice-provider contract, lifecycle test, memory design, branch and PR. Only consolidate after an explicit file-level diff and tests. Realtime remains opt-in/disabled by default; no paid voice E2E or production changes are implied by this inventory.

## 10. Inventory status and next pass

- Branch count verified: 121.
- Branches compared against `main` in this pass: audit family, design/media/generation docs, owner-office and Pixel Work stages, and the Kati branch family described above, plus selected generator/media/security branches from the prior pass.
- Not yet fully compared: remaining feature, fix, feat, integration, proposal, security and test branches. The 121-branch inventory is therefore still in progress.
- No branch was deleted, renamed, force-updated, merged or closed. No PR base was changed. No Supabase, Render, production secret or provider setting was modified.
- Next pass: compare remaining branches in small batches; inspect PR ownership and changed-file overlap; identify unique migration files and duplicate migration numbers; build the final branch → PR → feature → dependencies → test evidence → disposition matrix.


## 11. Additional feature/fix/integration/test branch findings — 2026-12-04

### 11.1 Character Library and Katty/Kati visual assets — preserve as high-value source

`feature/character-library-foundation` is a very large historical branch (1,657 commits ahead / 7 behind main, 253 changed files). It must not be merged wholesale. However, a read-only inspection confirmed that it contains valuable character assets and detailed engineering contracts, including:
- `assets/avatars/2d/katty-assistant.svg` and multiple other profile avatars;
- `assets/characters/katty/identity.v1.json`, `2d-layers.v1.json`, `expressions.v1.json`;
- eight static expression SVG portraits;
- `docs/TECH_LIBRARY/KATTY_VISUAL_IDENTITY_PASSPORT.md`;
- `docs/TECH_LIBRARY/KATTY_2D_LAYER_AND_MOTION_CONTRACT.md`;
- `docs/TECH_LIBRARY/KATTY_EXPRESSION_SYSTEM_CONTRACT.md`;
- character backup/restore, owner-lock, media lifecycle, cross-worker cleanup and many browser/contract tests.

The inspected visual passport records the recognizable design: long voluminous curly fire-red hair with copper/gold highlights, large green eyes, warm fair skin and freckles, friendly smile, purple hoodie, black PWA Studio shirt, headphones and star accents. The expression system has eight named states (neutral-warm, joy, delight, curious, focused, surprised, empathetic, thinking).

**Important implementation boundary:** these files describe the 2D identity and future animation architecture. The inspected contracts explicitly state that the current base SVG is static; there is no layered runtime, rig, viseme lip-sync, or created 3D model in that branch. The expression portraits are static assets, not proof of live animation. Keep the assets and specs; do not describe unimplemented animation as finished.

**Naming reconciliation:** this historical asset family uses the spelling “Катти” and identity key `katty-katarina`, while the owner's product decision is “Кати (Катарина)”. Preserve the existing asset IDs/identity key for traceability, but use the owner's canonical display name “Кати” in product copy and reconcile machine-readable naming in a controlled versioned change later. Do not discard or regenerate the approved visual artwork just to correct the spelling.

Other related branches `feature/character-library-v1`, `feature/character-prompt-continuity`, `feature/character-reference-to-image-video`, `feature/image-collection-browser`, `feature/image-favorites`, `feature/image-version-history`, `feature/image-generation-history-link`, `feature/personal-image-collections`, `feature/mini-cinema-scene-character-links`, `feature/mini-cinema-scene-generator-handoff`, `feature/mini-cinema-scene-production-cards`, `feature/movie-scene-character-casting`, `feature/private-image-reference-proxy`, and `feature/reuse-saved-image-as-reference` share a common large generator/character lineage (roughly 215–277 commits ahead / 7 behind main, with 43–49 changed files in the latest family snapshots). Their ahead counts are cumulative Git ancestry, not unique commits per feature. Extract individual feature deltas instead of merging any whole branch.

### 11.2 Generator and image-gallery family

- `feature/studio-generators-foundation`: 207 ahead / 7 behind main, 42 changed files. It contains image, music, speech and video provider/service adapters and tests, plus the creative generation contract and Kati character/guest-chat specs.
- `feature/unified-generation-foundation`: 175 ahead / 6 behind main, 24 changed files. It is a narrower foundation with Kati avatar/docs and generation service.
- The character/image branches build on this family cumulatively: image collections, favorites, version history, saved-image reuse, character continuity, character-to-image/video reference and Mini Cinema casting/scene links. Their diffs against main repeatedly show the same shared provider/service/migration baseline; do not interpret repeated files as independent implementations.
- `fix/gemini-tts-interactions-api`, `fix/generator-media-legacy-compat-2026-11-30`, and `fix/image-quote-and-atomic-limits` are historical fixes layered on the same generator family. The legacy compatibility fix includes a migration draft; it needs review against actual current schema before use.

**Disposition:** retain feature intent and tests; build a current-main based extraction plan with one chosen provider/service contract, then port image history/collections/favorites/character casting as separate verticals.

### 11.3 Generation jobs, private media and deletion lifecycle

- `feature/generation-history-ui-2026-11-30`: 57 ahead / 5 behind main, 27 changed files; includes owner-scoped history/status API, UI, lifecycle/recovery contracts and proposed outbox/worker/provider-attempt migrations.
- `feature/generation-job-history-api-2026-11-30`: 47 ahead / 5 behind; backend API and proposals, narrower than the history UI branch.
- `feature/generation-job-owner-status-api-2026-11-30`: 41 ahead / 5 behind; focused owner-status API.
- `proposal/generation-jobs-outbox-postgres17-2026-11-30`: 30 ahead / 5 behind, 17 files; isolates proposed job/outbox/lease/provider-journal SQL and tests.
- `proposal/generation-media-asset-commit-2026-11-30`: 66 ahead / 5 behind, 24 files; extends proposals with generation media asset commit and cleanup leases.
- `feature/generation-media-atomic-repository-2026-11-30`: 176 ahead / 5 behind, 61 files; contains private ingestion, atomic repository, deletion lifecycle and worker implementation/tests.
- `feature/generation-media-cleanup-worker-cycle-2026-11-30` and `...-v2`: 139 and 150 ahead / 5 behind respectively; related worker/deletion checkpoints, not independent full products.
- `feature/private-media-read-api-2026-11-30`: 145 ahead / 5 behind, 50 files; private media read/upload/download and deletion lifecycle slices.
- `fix/media-download-byte-cap-2026-12-01` and `fix/media-upload-ambiguous-failure-cleanup-2026-12-01`: 144/143 ahead / 5 behind, 50 changed files each; both share the private-media implementation baseline and add focused hardening.
- `feature/generation-private-ingestion-adapter` returned 404 on compare despite appearing in the branch listing snapshot; verify its current ref before classifying it. Do not assume deleted or empty.

PR #88's release gates remain controlling: real isolated Storage two-user proof, owner-scoped Auth/JWKS, shared atomic quota/rate limits, moderation/inspection, browser write boundary, and safe deletion outbox/worker. Existing synthetic tests do not authorize applying proposal SQL or deploying workers.

### 11.4 Security, abuse controls and upload hardening

The `feat/*`, `fix/*`, and `docs/*` security branches form a progressive stack:
- atomic AI budget admission;
- atomic direct-message and community action rate limits;
- duplicate report cooldown;
- upload MIME/signature/size validation;
- storage quota ledger;
- backend-only Storage writes;
- atomic moderation audit;
- message self-delete authorization.

The later checkpoints `feat/lockdown-direct-storage-writes`, `feat/storage-quota-ledger-foundation`, `fix/atomic-moderation-audit`, and `fix/atomic-message-self-delete-authorization` share most earlier code and differ by staged additions. They include migration files with overlapping numeric prefixes (e.g. 0008/0009/0010 and timestamped migrations). **Never combine by copying migration directories blindly.** Reconcile each migration's content, identity, applied status and dependency order against the canonical live project first.

### 11.5 Integration and test branches

The `integration/*` and `test/*` family provides staged CI evidence:
- creative-core PostgreSQL 17 fixture/contract and admin route authorization;
- Supabase access baseline and trigger contract;
- DeepSeek cache/usage normalization and AI pricing;
- private media backend/frontend slices;
- shared quota and Pixel Work isolated PG17 fixtures.

The compare results show several are nested cumulative checkpoints, not standalone patches. For example, `test/ai-admission-pg17-reservation-lifecycle` is 73 ahead / 4 behind with 85 files; `test/supabase-trigger-contract-pg17` is 82 ahead / 4 behind with 89 files. They include the shared integration base plus their focused fixtures. Preserve test workflows and fixtures, but select the narrowest validated slice for any port.

`security/auth-hardening-review-2026-11-30` is a small 6-ahead / 5-behind backend auth/test slice. `security/shared-abuse-controls-design-2026-11-30` is a two-document design checkpoint.

### 11.6 Branches that appear stale or need ref verification

- `diagnostics/storage-auth-audit-2026-11-23`: compare reports behind main with no changed files; stale candidate, not auto-delete.
- `fix/movie-sync-account-guards`: only one changed file and 2 ahead / 16 behind main; preserve the focused guard fix until its consumers and PR references are checked.
- `feature/generation-private-ingestion-adapter`: compare endpoint returned 404; re-fetch branch ref and PR linkage before any classification.
- Old broad generator/character branches may include approved Kati artwork and valuable test evidence; “old” or “far ahead” is not a deletion criterion.

### 11.7 Updated safety and extraction order

1. Protect Kati's visual identity, static expression art, avatar SVG, product specification, voice contracts, demos, tests and memory designs as explicit no-loss assets.
2. Use `integration/canonical-studio-assembly` as an evidence checkpoint only, not a release branch. Do not merge PR #88 wholesale.
3. Build the current-main implementation from narrow slices: Auth/owner boundary → upload validation/private media → shared quota → generation admission/ledger → durable jobs/outbox → private ingestion/deletion → generators → gallery/character/Mini Cinema.
4. Reconcile every proposed migration against the canonical Supabase migration ledger and actual catalog before any write.
5. Keep Kati voice/Reatime tests isolated from generic generator rollout; finish backend lifecycle review and UI syntax/E2E checks independently.
6. No branch cleanup, PR closure, migration, production deploy, paid provider activation or secret change is authorized by this inventory.


### 11.8 Текущее состояние PR Кати — повторная проверка 2026-12-04

- PR #94 — **merged** в `integration/canonical-studio-assembly`, merge commit `81c715e88467d8f058a8625a727ea8d599647873`; это не merge в `main`.
- PR #111 — открыт, draft; head `2746810f8062820288e64eddfbbed28385d8bb59`, base `feature/unified-generation-foundation`.
- PR #112 — открыт, draft; head `0a1cf9bb70b49060e1ee5f1ffcb2054495b953e8`, base `fix/movie-sync-account-guards`.
- PR #113 — открыт, draft; head `a151d0f59217e039a3006dc461de7e1c14a71c20`, base `feature/unified-generation-foundation`.
- PR #88 — открыт, draft, не mergeable на момент чтения; target `main`, head `e1a628a70a20b689810b09d41a6db5152b54d1ae`.

Следовательно, уже объединённую работу Кати (#94) нужно считать сохранённой внутри integration checkpoint, а голосовые PR #111–#113 — активными незавершёнными кандидатами. Не закрывать и не менять их base автоматически.


## 12. План консолидации веток без потери истории — 2026-12-04

### Принцип
Консолидация означает один актуальный implementation path на каждую функцию, а не физическое стирание старых веток/коммитов. Исторические ветки остаются read-only архивом до подтверждения переноса каждого уникального файла, теста и решения. Удаление веток, закрытие PR и переписывание Git history в этой фазе не выполняются.

### Группы, которые следует свести к одному каноническому пути

| Семейство | Каноническое направление | Что объединять | Что не переносить повторно |
|---|---|---|---|
| Генераторы | `feature/studio-generators-foundation` как широкий источник; `feature/unified-generation-foundation` как более узкий кандидатный контракт | Выбрать один provider-neutral API/adapter contract; затем отдельно image, speech/TTS, music, video adapters и их тесты | Повторяющиеся базовые services, config, pricing и Kati docs из обоих деревьев |
| Персонажи и галерея | Узкий текущий extraction branch от проверенной integration/current base | Character passport + reference validation → collections/favorites/version history → saved-image reuse → Mini Cinema casting/handoff | Повторные копии базовых character/media моделей и provider adapters из cumulative feature branches |
| Generation history/jobs | Один lifecycle contract + один API/UI вертикальный PR | owner-status API, history UI, idempotency, lifecycle/recovery tests, затем outbox/worker только после schema review | Параллельные owner-status/history endpoints и повторные копии migration drafts |
| Private media | Один backend media contract, затем отдельные read/upload/download/ingestion/deletion slices | signature/size validation, private read API, bounded upload, asset commit, cleanup lifecycle; тесты сохранять | Повторные storage helpers, quota code и migration prefixes, скопированные из cumulative branches |
| Security/abuse | Один последовательный security stack с отдельными проверяемыми PR | atomic DM/community limits, duplicate-report cooldown, upload validation, storage quota, moderation audit, self-delete guard | Старые версии одного и того же RPC/client helper и дублирующиеся migrations |
| Pixel Work | Один docs/contract package; implementation отдельно и выключена | budget architecture → durable admission → schema mapping → isolated PG17 tests → API adapter | Дублирующиеся snapshots/перепечатки архитектуры; не объединять синтетические fixtures с production schema как будто она уже установлена |
| Finance | Один read-only finance source-of-truth audit; implementation отдельно | audit snapshots, payment/refund evidence, owner operations docs | Повторяющиеся финансовые модели/миграции из крупных historical branches без applied-ledger reconciliation |
| Kati | Отдельный защищённый Kati track | PR #94 уже сохранён в integration; PR #111–#113 остаются отдельной голосовой цепочкой до совместного base и E2E | Не смешивать Realtime с общими генераторами; не удалять artwork, identity JSON, expression SVG, voice specs, memory docs и tests |

### Рекомендуемая очередность реальной сборки
1. **Зафиксировать источники:** записать точные head SHA и PR для каждого выбранного кандидата; проверить, что ветка существует и не изменилась после сравнения.
2. **Свести дубли документации:** один индекс/основной документ на каждую тему, а прежние документы оставить как исторические источники с указанием canonical successor.
3. **Свести security stack:** сначала общие backend helpers и тесты; миграции — отдельным review пакетом после проверки конфликтов ID, SQL тела, зависимостей и live applied ledger.
4. **Свести private media + jobs:** сначала контракты и owner-scoped API; затем lifecycle/outbox; worker и deletion — отдельные вертикали с crash/retry/ownership tests.
5. **Свести generator foundation:** один provider registry/config/cost contract, затем модальности по одной; не копировать одинаковые адаптеры повторно.
6. **Свести character/gallery/Mini Cinema:** отдельные UI/API slices поверх выбранных media/generation contracts.
7. **Финансы и Pixel Work:** держать отдельно от пользовательских creative credits; production admission остаётся disabled до отдельной staging проверки.
8. **Kati:** сохранить PR #94 и визуальную библиотеку; отдельно довести голосовую цепочку после проверки cleanup, server-side duration, ownership, UI syntax и browser/mic E2E.

### Кандидаты на архивирование как superseded — пока НЕ удалять
- Соседние checkpoints одного документационного семейства: `docs/generation-jobs-lifecycle-2026-11-29`, `docs/generator-studios-architecture-2026-11-29`, `docs/media-upload-api-contract-2026-11-29`.
- Старые checkpoints Pixel Work, если их уникальные сведения перенесены в один итоговый register.
- Старые generation-history API checkpoints после сравнения с выбранным owner-status/history implementation.
- Старые cleanup-worker checkpoints после проверки, что v2 действительно содержит все исправления v1.
- Stale diagnostics branch только после подтверждения отсутствия незакрытого PR, ссылки из workflow и уникального файла.
- Старые широкие generator/character branches не архивировать как «лишние», пока не выделены и не сохранены их уникальные assets, tests и vertical features.

### Блокирующие условия перед любым кодовым merge
- Проверить точные source/base SHA и получить полный changed-file list; сравнить содержимое одинаковых путей, а не только ahead/behind.
- Для миграций построить таблицу: filename, content hash, create/alter targets, dependencies, duplicate numeric/timestamp IDs, applied status. Никаких автоматических переименований/копирований SQL.
- Проверить тесты на общем изолированном base; зелёный CI одного sibling branch не переносится автоматически на другой.
- Для private media — owner A/B isolation, signature/size checks, ambiguous upload compensation, download cap, deletion lifecycle.
- Для generation jobs — idempotency, provider_unknown hold, lease fencing, duplicate submit, settlement and recovery.
- Для Kati — сохранить все утверждённые assets и не считать browser fallback или synthetic tests доказательством реального voice E2E.
- Любой merge выполняется сначала в отдельную интеграционную/preview ветку; `main`, production Render и canonical Supabase остаются вне этой операции.

### Что уже сделано в этой фазе
- Сформирована карта семейств и повторяющихся cumulative baselines на основе ранее полученных branch compares.
- Выделены основные дублирующиеся слои: генераторная основа, media/storage helpers, generation history endpoints, документационные checkpoints и migration drafts.
- Сохранены отдельные исключения: Kati assets/voice track, Pixel Work synthetic evidence, finance audit evidence и узкие security fixes.
- Этот раздел — план консолидации и безопасная матрица решений, а не заявление, что кодовые ветки уже слиты. Для фактического слияния нужен file-level review и проверка тестов на выбранном общем base.


## 13. Первый фактический перенос в чистую интеграционную ветку — 2026-12-04

Создана ветка `integration/consolidated-auth-hardening-2026-12-04` строго от зафиксированного main SHA `4d27f3a50f6724e8b64e5a46be5ae1799d25711d`.

Из security/auth-hardening family перенесён только узкий трёхфайловый слой:
- `backend/app/services/auth.py` — ограничение bearer token 8 KiB до JWKS lookup, bounded JWKS timeout/cache lifespan, обязательный JWT role=authenticated, канонический UUID subject;
- `backend/tests/test_auth.py` — regression tests на normal user/owner, service_role rejection, invalid/noncanonical UUID, signature/JWKS failure, oversized token и transitional email fallback;
- `.github/workflows/kati-checks.yml` — запуск backend auth regression suite в CI.

Намеренно не переносились остальные коммиты и файлы исходной security ветки. Runtime dependencies в `backend/requirements.txt` уже содержат `PyJWT[crypto]>=2.10,<3.0`, поэтому дополнительное изменение requirements не потребовалось.

Проверка после записи:
- compare main → consolidation branch: **3 commits ahead, 0 behind**;
- changed files ровно 3, без миграций и без изменения конфигурации окружения;
- все три файла прочитаны обратно из новой ветки;
- создан draft PR **#114** в `main`: https://github.com/Lina1209/pwa-studio-creative-ai/pull/114;
- CI runs/status на момент этой записи ещё не появились; тесты на новой ветке поэтому пока не считаются прошедшими.

Исходная security ветка и PR #56 сохранены без изменений как provenance. Не закрывать PR #56 и не удалять исходную ветку до того, как PR #114 получит зелёный CI и будут выполнены live compatibility gates.

**Критические gates остаются:** подтвердить, что целевой Supabase использует поддерживаемый asymmetric ES256/RS256 signing key в JWKS; приватно сверить OWNER_USER_ID с правильным Auth user; затем выполнить безопасный staging auth test. Эта интеграция не меняет production, Render, Supabase, secrets или main.


### 13.1 Результат CI и устранение дублирующего PR

- GitHub Actions run #1055 (47222852285) завершился SUCCESS на PR #114.
- Успешно завершились все шаги: установка тестовых зависимостей, auth regression suite, JS syntax, Python compile и Kati UI identity checks.
- Это CI proof для изолированного PR, не live Supabase/JWKS compatibility proof.
- Старый дублирующий PR #56 закрыт как superseded после переноса того же трёхфайлового среза в #114. В #56 оставлен комментарий со ссылкой на замену.
- Исходная ветка security/auth-hardening-review-2026-11-30 и её commit history не удалялись и не переписывались. Содержимое сохранено, активный review path один — PR #114.
- PR #114 остаётся draft, не merged; production rollout запрещён до закрытия live compatibility gates.


## 14. Private media family review — 2026-12-04

### Branch comparison evidence

Compared the following private-media and generated-media branches against current `main` and against their nearest sibling checkpoints:

- `feature/private-media-read-api-2026-11-30`: 145 ahead / 5 behind; 50 changed paths.
- `fix/media-download-byte-cap-2026-12-01`: 144 ahead / 5 behind; 50 changed paths.
- `fix/media-upload-ambiguous-failure-cleanup-2026-12-01`: 143 ahead / 5 behind; 50 changed paths.
- `feature/generation-media-atomic-repository-2026-11-30`: 176 ahead / 5 behind; 61 changed paths.
- `feature/generation-media-cleanup-worker-cycle-2026-11-30`: 139 ahead / 5 behind; 59 changed paths.
- `feature/generation-media-cleanup-worker-cycle-v2-2026-11-30`: 150 ahead / 5 behind; 57 changed paths.
- `proposal/generation-media-asset-commit-2026-11-30`: 66 ahead / 5 behind; 24 changed paths.
- `design/private-media-api-contract-2026-11-30`: 1 ahead / 5 behind; one isolated API contract document.
- `docs/media-upload-api-contract-2026-11-29`: 46 ahead / 7 behind; 31 changed paths, including earlier abuse-control services and migrations.

Ahead/behind values are Git ancestry counts, not counts of unique feature changes.

### Confirmed narrow deltas

The byte-cap fix is a small delta over the private-media read branch: two files only (`media_download_service.py` and its tests), adding 20 and 60 lines respectively. It rejects oversized declared Content-Length before streaming and also enforces the 50 MB ceiling while streaming unknown-length responses. Tests cover both cases.

The ambiguous-upload cleanup fix is likewise a two-file delta over the same private-media foundation: upload service and tests. It attempts exact-object compensation after ambiguous Storage upload errors and after metadata insert failures, with regression coverage.

These are useful fixes, but neither is a standalone patch on current `main`: their required private-media service modules/routes and surrounding contracts are not present on main. Copying only the two-file deltas would create disconnected code/tests. Copying the whole 143–145-commit family would be an unsafe broad transplant.

### Material risks and decisions

1. The private-media read audit says list/detail/download paths use owner-scoped metadata lookups and a deletion-visibility predicate; the frontend Media Library remains a placeholder and is not connected.
2. The same audit explicitly says deletion requests are not enabled; the pending marker must be set atomically with a durable outbox event before deletion can be exposed.
3. The generation-media repository is explicitly not wired to FastAPI, a worker, or production. It depends on proposed SQL RPCs, including proposals 0016–0017. It must remain isolated until SQL, grants, lease semantics, and PostgreSQL 17 disposable tests are reconciled.
4. The cleanup-worker v2 is not a simple additive successor to the original worker branch: sibling compare shows it removes the earlier generation-jobs PostgreSQL workflow and proposal 0012 while adding revised cleanup repository/worker code and tests. Preserve both histories; do not merge the two branches wholesale.
5. The generation-media asset-commit proposal includes proposed migrations 0012–0017 and their tests. These identifiers and dependencies require reconciliation against the current canonical migration ledger before any migration is considered. No migration is authorized by this review.
6. The earlier media-upload contract branch also contains migration IDs 0008–0010, which collide with current main's existing migration meanings. Do not copy or renumber those migrations without a complete baseline/dependency review.

### Consolidation outcome for this pass

No private-media or generation-media code was transplanted into a new branch in this pass. This is an intentional safety decision: the narrow fixes depend on a missing private-media foundation, while the foundation depends on schema/lifecycle contracts that are not installed or proven against the canonical live project.

Keep all source branches and their unique tests/docs intact. Treat `fix/media-download-byte-cap-2026-12-01` and `fix/media-upload-ambiguous-failure-cleanup-2026-12-01` as valuable deltas to preserve for a later private-media integration branch, not as duplicate branches to delete. Keep the original and v2 cleanup-worker branches as separate historical checkpoints until their protocol and test differences are fully reconciled.

### Next safe sequence

1. Build a clean private-media backend integration branch from current main, first reconciling only the minimum read/upload contract and required dependencies.
2. Port the byte-cap and ambiguous-upload cleanup deltas with their tests after the foundation is in place.
3. Keep deletion lifecycle/outbox and generation-media commit/worker SQL out of that first tranche.
4. Add an explicit frontend integration plan; do not claim the Media Library is complete until list/upload/download are wired and tested.
5. Use a disposable Supabase-compatible environment for schema, RLS, private bucket, upload/read/delete and cleanup recovery tests. Production Supabase, Render, secrets and `main` remain untouched.


## 15. Creator profiles, Character Library, 3D and video generation audit — 2026-12-04

### Creator / author accounts

Current `main` contains the foundation for community profiles: username, display name, bio, public/private visibility, directory visibility, public profile lookup, and profile update routes. This is a useful starting point, but it is not yet a complete creator/author product.

The larger `feature/character-library-foundation` branch adds profile discovery/search and a richer profile/avatar catalogue, but it is a large divergent branch (1,657 ahead / 7 behind main; 253 changed paths) and must not be merged wholesale.

Not verified as a complete author platform on main:
- creator-specific role/permissions and onboarding distinct from ordinary community profiles;
- creator portfolio/showcase with published works and per-asset rights;
- public creator media pages with safe preview derivatives and owner-controlled visibility;
- follow/subscription relationships and creator notifications;
- creator commissions, tips, boosts, earnings and payout/accounting;
- public author search/ranking/moderation workflow tied to published works.

Decision: retain community profiles as the account identity layer; implement creator capabilities as an explicit, permissioned layer on top. Do not duplicate profile identities or make every registered user a public author by default.

### Character Library

The character family contains substantial work in `feature/character-library-foundation` and related branches:
- authenticated owner-scoped character CRUD API and repository;
- private reference-image upload/attachment and verification workflow;
- nine 2D profile avatar SVGs and the shared catalogue;
- Katty's canonical identity passport and eight static expression illustrations;
- local Mini Movie Studio picker and immutable project passport snapshots.

However, the branch's own contracts mark some integrations as local-only or proposal-only: cloud project-character join, cross-device character reuse, automatic reference-image delivery to generation providers, and end-to-end scene generation continuity are not all complete. Profile avatars, reusable Character Library records, and film-cast snapshots are separate entities by design and must remain separate while linked through explicit references.

### Real 3D characters and 3D avatar runtime

No real 3D model generation or runtime was found in the inspected source:
- no GLB/GLTF model assets;
- no declared Three.js/Babylon.js/model-viewer runtime in the audited branch contract;
- no enabled 3D picker;
- profile API explicitly rejects `avatar_representation != "2d"`;
- Katty's 3D representation is marked `not_created`.

The 3D architecture is a design contract only. It specifies a future safe GLB/glTF catalogue, renderer proof-of-concept, Android performance, accessibility, reduced-motion behavior, and 2D fallback. Do not describe 2D SVGs, perspective effects, or static portraits as 3D models.

### Video generation and 3D video

The current `main` route/service tree does not contain the verified end-to-end video generation provider pipeline. The generator branch family contains a candidate asynchronous Gemini video adapter/service with text-to-video and reference-image-to-video paths, quote checks and job/status handling. This is candidate branch code, not proof that a live provider is configured, that real videos have been generated, or that the generated results are linked to the canonical private media library.

No 3D video generation pipeline was found. In particular, there is no verified pipeline that:
1. creates or imports a real rigged 3D character;
2. applies motion/animation or mocap;
3. renders a 3D scene with camera, lighting and environment;
4. composites dialogue, voice, music and effects;
5. exports the result and records it as an owned media asset.

The video provider candidate's image-reference input is not equivalent to 3D scene generation or character animation. The creative generation contract also says talking-avatar video needs separate speech, image/character and video capabilities; do not simulate lip-sync or 3D animation when the provider has not returned it.

### Media architecture decision: one canonical media system, not one giant feature branch

All modalities should converge on one canonical asset and ownership model:
- one owner/project/character relationship contract;
- one private media asset registry and access policy;
- one upload, validation, preview, download, deletion and retention lifecycle;
- one quota/usage/cost accounting boundary;
- one moderation, consent, licensing and provenance record;
- modality-specific metadata and processing adapters for image, video, audio, 3D models, thumbnails, subtitles and exports.

But image, video, audio, 3D, Character Library, creator publishing and editor work should not be forced into one enormous Git branch or one monolithic service. Develop them as small vertical feature branches against a shared, versioned media contract, then integrate in a controlled assembly branch. Keep provider adapters and 3D renderer optional and independently testable.

Recommended logical domains:
1. **Media Core** — asset IDs, owner/project links, private storage, validation, lifecycle, access and cleanup.
2. **Generation Jobs** — provider-neutral job state, idempotency, leases, retries, cancellation and usage settlement.
3. **Modality adapters** — image, video, audio/TTS/music and future 3D generation/rendering.
4. **Character & Creator** — profile identity, creator permissions, character passports, reference assets, publication rights and public derivatives.
5. **Studio experiences** — Mini Movie Studio, social/ad presenter studio, editor, audio studio and 3D preview.

### Recommended implementation order

1. Reconcile and implement the private Media Core against current main; preserve the 50 MB download cap and ambiguous-upload cleanup fixes as dependent deltas.
2. Bring in the owner-scoped Character Library and explicit project-character snapshot/link contract; reconcile table naming/schema before any migration.
3. Complete creator profile/author capabilities on top of existing community profiles, with separate publishing permissions and privacy-safe public media projections.
4. Integrate image/video/audio generation jobs one modality at a time, with real staging provider and Storage tests.
5. Add 3D character assets and a mobile-safe viewer only after at least one approved/licensed real GLB model exists.
6. Add 3D animation/video as a distinct pipeline after rigged models, animation/motion, renderer, export and media lifecycle are validated.

No source code was transplanted in this review. No branches were deleted, no PRs merged, and no production Supabase, Storage, Render, secrets or deployments were changed.

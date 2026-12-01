# PWA Studio — текущий аудит и план работ
Дата: 2026-12-01
Базовая ветка: main
Проверенный HEAD main на момент аудита: 32a74906dcf02e7ee58c132481148c416cc8018c

## Статус документа
Это контрольная точка первого углублённого прохода по актуальной main, существующим аудитам и открытым PR. Проверены метаданные репозитория, README, backend entrypoint, зависимости, Dockerfile, Render Blueprint, implementation roadmap, security audit, private-media audit, статусы ключевых PR и описанные CI-результаты.
Это НЕ заявление о завершённом полном построчном аудите каждого файла, браузерном E2E, penetration test или проверке production. Следующий этап — пройти исходники и зависимые PR по отдельным подсистемам, затем выполнить безопасные тесты в staging.

## Краткий вывод
PWA Studio уже имеет работающую основу: PWA/frontend, FastAPI backend, Supabase Auth/Postgres, текстовый AI Companion на DeepSeek, Prompt Studio, планирование мини-фильмов и часть community/admin API.
Но main всё ещё существенно отстаёт от накопленных feature/security веток. Большая часть генераторов, защищённой медиатеки, долговременной очереди генерации, кредитно-финансовой системы и части hardening находится в открытых draft PR, а не в production.
Главный риск текущего этапа — не отсутствие новых идей, а большой разрыв между main, несколькими параллельными стеками PR и фактической схемой production Supabase.

## Что подтверждено в main
- Frontend: Vanilla JS/HTML/CSS, публикация через GitHub Pages.
- Backend: FastAPI/Python 3.12 в Docker, Render.
- Auth: Supabase Auth; браузер использует публичный publishable key, секреты должны оставаться на сервере.
- AI: DeepSeek через LiteLLM; чат Кати и генерация промптов доступны через backend.
- Mini Movie Studio: локальные черновики, этапы планирования, история версий и облачная синхронизация с public.projects (миграция 0005 ранее применялась и проверялась; необходимы актуальные повторные тесты смены аккаунта, конфликтов, удаления и второго устройства).
- История AI Companion подключена к Supabase; однако ранее в ручном тесте два аккаунта отображали одинаковые диалоги. Это серьёзный сигнал для обязательного повторного двухаккаунтного теста; нельзя считать изоляцию подтверждённой только по наличию owner-фильтров в коде.
- В backend присутствуют профили, сообщения, уведомления, блокировки, жалобы и admin-маршруты; наличие маршрута само по себе не доказывает корректность прав и production-политик.
- Audio Studio в main — в основном интерфейс локального микрофона/предпросмотра, не полноценная облачная генерация.
- Mini Cinema и видеоредактор пока не дают законченный end-to-end рендер фильма/MP4.

## Подтверждённые разрывы и ошибки документации/конфигурации

### P0 — Сначала согласовать ветки и production-источник истины
- PR #1 «Audit and harden PWA Studio foundation» остаётся открытым draft; его исправления не входят в main.
- PR #2 «Clean integration: PWA Studio security, reliability and finance foundation» остаётся открытым draft и имеет состояние mergeability = dirty по последнему описанию. В PR указаны успешные тестовые workflow, но merge-конфликты требуют отдельного разрешения и повторного CI на окончательном head.
- PR #56–#67 и множество более ранних PR — отдельные изменения/стэки. Нельзя сливать их все подряд: есть зависимости, несовпадающие базы, повторяющиеся SQL-номера/контракты и риск потерять более новые исправления.
- Ни один draft PR не считается production-активным до merge, CI на финальном head, проверки миграций в disposable/staging и отдельного решения о rollout.

### P0 — Двухаккаунтная приватность
- Ранее наблюдался возможный перенос/повторное отображение истории AI Companion между двумя аккаунтами.
- Ветка аудита содержит исправления привязки запросов и очистки UI при смене аккаунта; однако они не считаются live-исправлением, пока не подтверждены на актуальном main и в двух реальных тестовых сессиях.
- Требуется тестировать проекты, диалоги, медиа, уведомления, сообщения и admin-панель при A→logout→B, включая задержанные сетевые ответы.

### P1 — Render Blueprint mismatch
- В main render.yaml задаёт service name pwa-studio-creative-ai-api.
- Известный production Render Web Service называется pwa-studio-creative-ai.
- Ранее аудитная ветка уже приводила имя к существующему сервису, но это исправление не находится в текущем main.
- Не применять Blueprint и не переименовывать/создавать сервис автоматически. Сначала сверить Render service ID, Blueprint ownership, env vars, auto-deploy и health-check; затем отдельным PR согласовать корректное имя.

### P1 — Документация состояния устарела
- docs/IMPLEMENTATION_ROADMAP.md и docs/ARCHITECTURE_SECURITY_AND_PRODUCT_PLAN.md имеют дату последнего обзора 2026-11-21 и содержат статусы, которые нужно обновить по фактическому main и текущим PR.
- Корневой README правильно предупреждает, что генерация и медиа пока не полностью подключены, но отдельные формулировки и roadmap необходимо согласовать с состоянием на 2026-12-01.
- README локальный запуск допускает Python 3.11+, Docker использует Python 3.12; это совместимо по заявленным зависимостям, но матрицу поддерживаемых версий следует закрепить в CI.

### P1 — Media Library
- В main UI/backend нет завершённого защищённого upload/list/download/delete end-to-end.
- PR #57 добавляет owner-scoped API чтения, проверенный upload и proxy download; PR остаётся draft. На его актуальном head 2026-12-01 обнаружены успешные workflow для private media API, media deletion PostgreSQL tests и теста Кати.
- Даже после интеграции нужны disposable Supabase Storage round-trip, двухаккаунтная проверка, shared upload/download limits, квоты байтов, предел скачивания/параллельных потоков, карантин и модерация до публикации. MIME/signature checks не равны полной проверке файла.

### P1 — Генерация и worker pipeline
- PR #58–#66 формируют durable generation jobs/outbox, owner-scoped status/history, cleanup, ingestion и Media Library UI.
- Эти PR остаются draft/стэками; SQL — предложения, не применённые production-миграции.
- PR #66: latest workflow на commit 0f45121248f3ef019cf67733e4e2ffabbe9f9494 завершился SUCCESS; тесты мокируют внешние HTTP/PostgREST границы и не доказывают live Supabase round-trip.
- UI PR #65 имеет синтаксические/API проверки по описанию PR, но не browser E2E.
- Перед rollout требуется единый согласованный стек, чистая интеграционная ветка, финальный CI, disposable PostgreSQL 17 и отдельная disposable Supabase с private bucket.

### P1 — Auth, abuse protection и moderation
- PR #56 содержит auth hardening, но остаётся draft; последний известный CI в прошлой проверке был SUCCESS на head 68e983ab2502d6c94feb2f7117b392b3a5626d10, повторить после интеграции.
- PR #67 — только дизайн shared rate limiting/anti-bot. Он не включает активный distributed limiter, CAPTCHA или MFA.
- Supabase Auth audit от 2026-11-30: leaked-password protection отмечен Security Advisor как WARN/disabled; доступность зависит от плана. Текущие Auth rate limits/CAPTCHA/MFA не были доступны для подтверждения через подключённый read-only API.
- Четыре RLS-enabled таблицы без policies могут быть намеренно service-role-only; нельзя добавлять широкие policies ради исчезновения предупреждения.
- Нужны интеграционные тесты server-side admin authorization, rate limits, reports, suspensions, appeals, moderation audit и защита владельца студии от community-targeting.

### P2 — Финансы, кредиты и платежи
- PR #2 и связанные документы/ветки содержат развитую основу wallet/ledger/holds/quotes/provider-cost budgets/payment orders/fulfillment.
- Это не означает, что тарифы, списания, платежи или подписки включены в production.
- До публичной оплаты необходимы сверка production schema, идемпотентность, двойные записи/повторы, возвраты, сверка фактической себестоимости и отдельные тесты с sandbox платёжного провайдера.
- Не включать глобальные лимиты расходов и платежи без подтверждённых фактических цен и отдельного разрешения владельца.

## Приоритетный план текущих работ

### Этап 1 — Зафиксировать единую базу и не допустить потери работы
1. Составить реестр всех открытых PR: база/head SHA, зависимости, файлы, CI, миграции, пересечения.
2. Выделить PR #2 как интеграционную основу для review, но сначала разобрать dirty conflicts и доказать, что исходное дерево не потеряло более поздние исправления.
3. Сравнить PR #1, PR #2 и актуальный main; выбрать единственный канонический стек. Не делать массовый merge.
4. Сверить main render.yaml с действующим Render service ID/configuration; исправлять только отдельным согласованным PR.

### Этап 2 — Приватность и доступы (самый высокий продуктовый приоритет)
1. Повторить двухаккаунтные тесты AI Companion, проектов, профилей, сообщений, уведомлений и медиатеки.
2. Проверить JWT issuer/audience/role/subject, server-side admin, owner scoping, IDOR, stale async responses и logout cleanup.
3. Сверить live Supabase RLS, grants, Storage policies, buckets и реально применённые migration versions.
4. Подготовить disposable staging и негативные тесты доступа к чужим данным.

### Этап 3 — Media Library foundation
1. Интегрировать только согласованный private-media API стек после review.
2. Провести реальный upload/list/download/delete round-trip на disposable Supabase.
3. Добавить quota/rate/concurrency/byte ceilings и безопасный lifecycle удаления.
4. Оставить все новые файлы private/pending moderation; не включать публичную галерею до сканирования и moderation promotion.

### Этап 4 — Надёжная генерация
1. Свести SQL generation jobs/outbox/credit holds/provider journal в одну последовательность миграций без дублирования номеров и контрактов.
2. Проверить idempotency, leases/fencing, retries, worker restart, ambiguous provider outcomes и orphan cleanup.
3. Протестировать на disposable PostgreSQL 17 и disposable Supabase.
4. Только затем подключать одну недорогую image generation вертикаль; DeepSeek остаётся текстовым помощником, пока отдельно не принято другое решение.

### Этап 5 — Креативные направления
1. Mini Cinema: связать сцены, character library, reference images и генераторы; затем timeline/render/export.
2. Audio/Voice: upload и job framework, TTS/music adapters, consent для voice cloning, цены до запуска.
3. AI Content & Presenter Studio: короткая реклама, UGC, ведущие, уроки/объяснения, аналитические ролики и social formats — отдельный модуль, общий media/job pipeline.
4. Продолжать сохранять идеи сторонних проектов в TECH_LIBRARY, не подключая их автоматически.

### Этап 6 — Community, analytics и launch readiness
1. Завершить server-side moderation, reports, temporary/permanent suspensions, appeals и immutable audit trail.
2. Добавить shared rate limiting/anti-bot только после выбора доступного shared store и тестов.
3. Visitor analytics/Live World — только агрегированные privacy-preserving данные.
4. До public launch: доступность, Android/mobile browser E2E, offline/cache, backup/restore, load tests, cost caps, incident response и privacy/rights review.

## Правила исправления
- Исправлять сначала в отдельной ветке и малым diff.
- Не трогать production main, Render, Supabase, секреты, пользователей, файлы и оплачиваемых провайдеров в рамках статического аудита.
- Не запускать старые/новые миграции в production без live schema reconciliation и отдельного подтверждения.
- Не называть feature «готовой» на основании UI, unit tests или открытого PR.
- Каждый фикс должен иметь regression test, финальный CI SUCCESS и read-back diff.
- Любой PR со стэковыми зависимостями интегрировать в правильном порядке; не сливать dirty PR.


## Audit progress update — 2026-12-01

Focused code review has now covered the private media API candidate (#57), auth hardening (#56), generation SQL proposals 0012–0017, and dependent owner-status/history API candidates (#63–#64). Two private-media follow-up drafts were opened: #68 (50 MiB bounded download stream) and #69 (best-effort compensation after ambiguous Storage upload failure). Neither has a CI run under the current stacked-PR workflow filters; neither is merged.

A release-blocking generation safety gap was found: provider attempt journal state is not consulted before an expired worker lease or retryable failure schedules another paid attempt, and the provider idempotency key is caller-supplied rather than enforced stable. A worker crash after provider submission can therefore cause a second paid generation on retry. Do not activate provider execution until reconciliation-required handling and stable provider idempotency are implemented and PostgreSQL 17 recovery tests pass.

Credits/billing are not implemented by proposals 0012–0017. Their SQL creates jobs, outbox, leases, attempt journal, media binding and cleanup only; it does not reserve/debit/refund credits or settle provider costs. A separate atomic ledger is a prerequisite to paid generation.

Current safe status: documentation branch only; main, production Render, live Supabase schema/data, secrets, deployments and paid provider settings remain untouched. CI has not been run by this audit on PR #68/#69, and no local test pass is claimed.

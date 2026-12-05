# PWA Studio — единый реестр готовности по 10 блокам

Дата обновления: 2026-12-05  
Базовая ветка реестра: `feature/studio-generators-foundation`  
Статус документа: рабочий реестр; не является подтверждением production-развёртывания.

## Правила учёта

- **Подтверждено кодом** — реализация найдена в конкретном исходнике.
- **Тест PASS** — указан конкретный CI run/commit.
- **Частично** — есть реализация, но не закрыт полный пользовательский сценарий.
- **Не проверено** — нет достаточного воспроизводимого доказательства.
- **Не реализовано** — проверенный код/документация прямо указывают на отсутствие.
- PR, migration или UI сами по себе не означают, что функция работает в production.
- Production Supabase, Render и отдельный Mirror не изменять без отдельного согласия.

## Сводная карта

| № | Блок | Текущее состояние по имеющимся доказательствам | Следующий приоритет |
|---|---|---|---|
| 1 | Кати — чат, контекст, память, голос, безопасность | Чат и история частично реализованы; mic → слышит → отвечает голосом не подтверждено E2E | Проверить передачу истории модели, account switch, Android mic/TTS |
| 2 | Персонажи — паспорт, референсы, голос, постоянство | Есть кандидатные CRUD/reference workflows; каноническая схема и межмодульное постоянство не подтверждены | Сверить schema, ownership, consent и asset references |
| 3 | Миникиностудия — сценарий, сцены, съёмочные листы | Текстовый staged workflow подтверждён; реальный рендер/экспорт не подтверждён | Сверить версии/restore и handoff scene → generator |
| 4 | Генераторы — image/video/music/speech | Сильная кандидатная реализация; реальный provider + storage E2E не подтверждён | Устранить разрыв между новой atomic quota reservation и старыми маршрутами |
| 5 | Голос и музыка — TTS, музыка, голоса, стоимость | Кандидатные Gemini TTS и Lyria адаптеры; реальные аудио-провайдерные round-trip не подтверждены | Проверить формат/байты/длительность, usage и реальные цены |
| 6 | Видеоредактор — timeline, монтаж, экспорт | Полный timeline renderer и MP4 export не подтверждены | Отдельная спецификация и технический spike |
| 7 | Медиатека — upload, приватность, версии, связи | Кандидатный PR #133 с изолированными тестами; production schema/grants не готовы | Сверить PR #118/#122/#133, затем isolated Supabase staging |
| 8 | Финансы и квоты — reservations, settlement, refunds | PR #126: три CI workflow PASS на SHA `4ebff2729162c72e56185113fca40a443d718d4d`; миграция не применялась | Подключить reservations ко всем modality routes; добавить actual provider reconciliation |
| 9 | Backend и безопасность — auth, RLS, storage, rate limits | Базовая архитектура есть; полная двухпользовательская проверка и production grant audit не закрыты | Проверять owner isolation, grants, rate limits и failure paths |
| 10 | Сообщество и продукты — публикация, модерация, права | Публичная community/moderation operations не подтверждены как завершённые | Сначала permission evaluator, reports, moderation audit и appeals |

## Блок 4/5/8 — первичный аудит генераторов

Исходники кандидатной ветки `feature/studio-generators-foundation`:
- `backend/app/services/image_service.py`
- `backend/app/services/video_service.py`
- `backend/app/services/music_service.py`
- `backend/app/services/speech_service.py`

### Что подтверждено кодом

1. Image и video принимают reference image как base64, проверяют MIME allowlist и лимит 5 MiB, декодируют реальные байты и передают их provider adapter. Это не просто передача имени файла.
2. Image/video/music/speech сохраняют бинарный результат в private Storage bucket `studio-media`, создают `media_assets` и связывают запись с `generation_job_id`.
3. Для выдачи результата создаётся signed URL со сроком 3600 секунд.
4. Provider work для image/music/speech выполняется внутри HTTP request path; это не durable worker execution.
5. Video использует асинхронную provider operation/status модель, но полное восстановление после перезапуска процесса не доказано.
6. Image/music/speech проверяют повторное использование quote через предварительный GET к `generation_jobs`, затем создают job. Сам по себе такой GET не является атомарным: конкурентные запросы могут пройти проверку одновременно.
7. В image/video/music коде estimated quote cost записывается как `actual_cost_usd`; это не доказательство сверки с реальным provider invoice/usage. Speech записывает верхнюю оценку как estimated cost, а реальный usage ledger не подтверждён.
8. При ошибке сервисы пытаются удалить media metadata и Storage object, затем помечают job failed. Это компенсирующая очистка, а не надёжная распределённая транзакция; сбой очистки может оставить orphaned object/row.
9. Prompt/transcript/lyrics записываются в `media_assets.metadata`. Это допустимо только в приватной owner истории; публичные serializers не должны отдавать эти поля.
10. Reference image integrity сейчас подтверждается base64 decode/MIME/size/hash, но по просмотренным фрагментам не подтверждена проверка реальной сигнатуры/безопасного декодирования изображения.

### Критический интеграционный разрыв

PR #126 добавляет атомарные quota reservations, но просмотренные image/music/speech сервисы всё ещё используют старую последовательность: GET used quote → GET recent jobs → create job. До подтверждения интеграции с reservation API нельзя считать новую атомарную защиту включённой в эти генераторы.

### Приоритетные задачи

- [ ] Проверить, использует ли каждый route общий atomic reservation API из PR #126; если нет — подключить в отдельной ветке и покрыть concurrency tests.
- [ ] Разделить estimated cost, provider-reported usage/cost и customer credit settlement.
- [ ] Ввести idempotency key на пользовательский submit и provider submission; безопасно обрабатывать timeout/uncertain outcomes.
- [ ] Перенести долгие image/music/speech операции в durable job/worker lifecycle с lease, heartbeat и reconciliation.
- [ ] Не объявлять job failed/refundable, если provider мог успешно выполнить генерацию, но ответ потерялся.
- [ ] Проверить WAV/MP3/MP4/image file signatures, декодирование, duration/dimension limits и malformed files.
- [ ] Проверить orphan recovery для случаев provider success → Storage fail, Storage success → metadata fail, metadata success → final job patch fail.
- [ ] Убедиться, что signed URLs, prompts, transcripts, lyrics и object paths не попадают в public serializers, logs или analytics.
- [ ] Выполнить isolated staging round-trip на каждом modality с реальным provider и отдельной disposable storage/DB.
- [ ] Сверить реальный provider usage/invoice с оценкой и записанным фактом.

## Блок 7 — медиатека

PR #133: `https://github.com/Lina1209/pwa-studio-creative-ai/pull/133`, head SHA `f144e8b1650e11eceeea147e36cb11c733ebcf13`. По предыдущему CI evidence прошли изолированные FastAPI/Supabase API round-trip, Kati check и Playwright browser UI. Это не production verification. Перед rollout требуется сопоставить конкурирующие PR #118/#122/#133, live schema/grants и двухпользовательский isolated Supabase test.

## Блок 8 — квоты

PR #126: `https://github.com/Lina1209/pwa-studio-creative-ai/pull/126`, head SHA `4ebff2729162c72e56185113fca40a443d718d4d`. Три основных CI workflow завершились success: atomic quota checks, backend unit tests, PostgreSQL atomic quota integration. Migration не применялась к Supabase. Не считать квоты включёнными в production или интегрированными во все modality routes.

## Известные связанные PR

- #126 — atomic generation quota reservations (CI PASS; draft/unmerged).
- #127/#128 — uncertain video submission preservation and UI status recovery; не полный automatic reconciliation worker.
- #133 — candidate media library (isolated tests passed; no production rollout).
- #135 — Dependabot/Ruff configuration (CI status не подтверждён).
- #136 — AGENTS.md/CodeRabbit guidance (CI status не подтверждён; CodeRabbit app authorization не завершена).

## Следующий порядок работ

1. Закончить трассировку provider adapters и route wiring по четырём modality.
2. Проверить реальное подключение PR #126 reservations в image/video/music/speech.
3. Проследить полный lifecycle: quote → reserve → job → provider submit → provider usage → Storage → media asset → settlement/refund.
4. Зафиксировать каждый finding с файлом/функцией, severity, reproduction/test evidence и owning PR.
5. Затем перейти к персонажам и Mini Cinema handoff, сохраняя ту же схему учёта по десяти блокам.

## Журнал изменений

- 2026-12-05: создана первая сводная карта 10 блоков и первичный source audit генераторов на кандидатной ветке. Production/Mirror не затрагивались.

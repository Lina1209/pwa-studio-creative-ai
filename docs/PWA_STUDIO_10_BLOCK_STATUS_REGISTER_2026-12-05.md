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
| 1 | Кати — чат, контекст, память, голос, безопасность | Текстовый чат и локальный TTS частично реализованы; PR #188 добавляет owner-only платную Gemini-озвучку ответа (CI/browser/provider не подтверждены); PR #191 добавляет browser speech input (CI и Android не подтверждены). Полный голосовой диалог E2E отсутствует | Проверить PR #191 на синтаксис/состояния и Android Chrome; затем связать mic → reviewed text → chat → spoken reply без auto-send |
| 2 | Персонажи — паспорт, референсы, голос, постоянство | Есть кандидатные CRUD/reference workflows; каноническая схема и межмодульное постоянство не подтверждены | Сверить schema, ownership, consent и asset references |
| 3 | Миникиностудия — сценарий, сцены, съёмочные листы | Текстовый staged workflow подтверждён; реальный рендер/экспорт не подтверждён | Сверить версии/restore и handoff scene → generator |
| 4 | Генераторы — image/video/music/speech | Сильная кандидатная реализация; реальный provider + storage E2E не подтверждён | Устранить разрыв между новой atomic quota reservation и старыми маршрутами |
| 5 | Голос и музыка — TTS, музыка, голоса, стоимость | Кандидатные Gemini TTS и Lyria адаптеры; реальные аудио-провайдерные round-trip не подтверждены | Проверить формат/байты/длительность, usage и реальные цены |
| 6 | Видеоредактор — timeline, монтаж, экспорт | Полный timeline renderer и MP4 export не подтверждены | Отдельная спецификация и технический spike |
| 7 | Медиатека — upload, приватность, версии, связи | Кандидатный PR #133 с изолированными тестами; production schema/grants не готовы | Сверить PR #118/#122/#133, затем isolated Supabase staging |
| 8 | Финансы и квоты — reservations, settlement, refunds | PR #126 atomic quota code и PR #162 cost persistence; PR #167 добавляет owner-only read queue для unknown submit/unknown actual cost (backend unit CI PASS); production settlement не подтверждён | Добавить provider evidence matching, explicit operator resolution и actual invoice reconciliation |
| 9 | Backend и безопасность — auth, RLS, storage, rate limits | PR #167 добавляет owner-only API под `require_admin`, safe-field allow-list и conservative categories; CI PASS; production endpoint не развёрнут | Добавить owner UI через PR #168, затем auth/endpoint integration checks без production до отдельного разрешения |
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


## Блок 1 — микрофон и распознавание речи Кати (2026-12-05)

- PR #190 — аудит и безопасный дизайн: `https://github.com/Lina1209/pwa-studio-creative-ai/pull/190`, docs-only, draft/unmerged. Подтверждено, что исходный `POST /api/chat` принимает текст, а кнопки записи в «Голос и музыка» были placeholder: реального `MediaRecorder`, `getUserMedia`, `SpeechRecognition` или transcription endpoint в проверенном коде не было.
- PR #191 — кандидатная реализация browser Web Speech API: `https://github.com/Lina1209/pwa-studio-creative-ai/pull/191`, draft/unmerged, head `adecfac6d5adee1ab35c49ff44440ced6d84c905`.
- Подтверждено в коде PR #191: явное нажатие «Говорить»; предупреждение, что browser speech service может обрабатывать аудио вне PWA Studio; одноразовый режим `continuous=false`; видимый статус и interim transcript; Stop/Cancel; только final text вставляется в существующее поле чата; отправка остаётся ручной через существующую кнопку.
- Добавлено завершение/отмена распознавания при скрытии вкладки, уходе со страницы, навигации из раздела Кати и смене аккаунта через событие auth context. Ошибки распознавания сбрасывают частичный transcript.
- Нет raw audio upload/storage, backend transcription, платных provider calls, wake word, фонового микрофона или автоматической отправки.
- Workflow синтаксиса расширен на `kati-speech-input.js`, но GitHub connector на момент проверки не показал workflow run или commit status. **CI PASS не заявляется.**
- После review исправлена гонка жизненного цикла SpeechRecognition: каждый callback привязан к конкретной сессии; после `onerror` кнопка нового запуска остаётся заблокированной до `onend`; ошибка `stop()` переводит сессию в отмену. Коммит `d880c14`.
- Следующий review выявил ещё одну гонку: отменённая сессия не должна разрешать новый запуск до своего `onend`. Исправлено: кнопка остаётся заблокированной, пока ссылка на прежнюю сессию не очищена; добавлена защита после синхронной ошибки `start()`. Коммиты `e7c166e`, `5863418`.
- Связаны микрофон и воспроизведение: запуск микрофона отменяет текущую локальную TTS-озвучку; запуск озвучки или отправка сообщения посылает событие остановки/отмены активного распознавания. Это предотвращает одновременное прослушивание и проговаривание Кати. Коммиты `e7c166e`, `f4fae16`.
- Добавлены mock-тесты на остановку TTS при включении микрофона, блокировку повторного запуска после отмены до `onend` и остановку микрофона перед озвучкой/отправкой. Файл `tests/kati-speech-input.test.js`; workflow включает `node --test`. CI run `47554554108` сначала выявил неполный mock DOM; исправлен `appendChild` в FakeElement (`ea62b8c`). Run `47554646140` затем выявил настоящую гонку: после Cancel кнопка визуально блокировалась, но обработчик старта всё ещё разрешал новую сессию, потому что проверял только `active`, а не ссылку на незавершённую `recognition`. Исправлено условием `!Recognition || active || recognition` в коммите `6d133b6`. Workflow path filter включает `tests/kati-speech-input.test.js` для pull_request и push (`4552628`). CI run `47554681398` на head `6d133b68c26d52d675a9c06589bf435083ec769f` завершился **success**: syntax check и все 7 Node tests прошли.
- Добавлен автономный Node.js тестовый набор `tests/kati-speech-input.test.js` с mock SpeechRecognition: проверяются отказ от согласия, ручная отправка после вставки финального текста, отмена/отбрасывание позднего результата, ошибка сети и запрет повторного запуска до `onend`. Workflow теперь запускает `node --test`; для коммита `adecfac6` GitHub Actions run пока не обнаружен, поэтому тесты в CI ещё не подтверждены.
- Не проверено: реальная работа браузерного распознавания, permission UX и распознавание русского на Android Chrome; поведение зависит от браузера/устройства. Нужен ручной тест на телефоне.
- В рамках проверки полного пути найдено устаревшее сообщение интерфейса «Голос скоро / микрофон пока не подключён», хотя ввод уже подключён. Исправлено в `index.html`: статус теперь сообщает о доступном ручном голосовом вводе и необходимости проверить текст перед отправкой; обновлена версия cache-busting для `kati-speech-input.js`. Коммит `cae7b6e`.
- PR #191 не объединён и не развёрнут. Production Render/Supabase и Mirror не менялись.

## Журнал изменений

- 2026-12-05: создана первая сводная карта 10 блоков и первичный source audit генераторов на кандидатной ветке. Production/Mirror не затрагивались.


## Дополнение аудита provider adapters и job lifecycle — 2026-12-05

Проверены также исходники:
- `backend/app/services/image_provider.py`
- `backend/app/services/video_provider.py`
- `backend/app/services/music_provider.py`
- `backend/app/services/speech_provider.py`
- `backend/app/services/generation_service.py`

### Подтверждённые технические детали

- Image adapter реально отправляет reference bytes в Gemini как inline image data; video adapter отправляет image block с base64 data. Передача только имени файла не используется.
- Image adapter декодирует provider base64 и проверяет MIME allowlist/размер; video adapter извлекает inline MP4 и проверяет размер до 60 MiB; music adapter извлекает audio payload и ограничивает размер до 40 MiB.
- Speech adapter принимает любой MIME, начинающийся с `audio/`, однако service layer принимает только точное `audio/wav`. Это несогласованный контракт: легитимный PCM MIME от провайдера может быть отклонён. Нужен контрактный тест на фактический MIME и формат данных.
- Music adapter возвращает `audio/mpeg` как MIME на уровне service, независимо от MIME/provider metadata. Нужно подтвердить, что provider действительно гарантирует MP3; иначе возможна неверная маркировка бинарного файла.
- Provider adapters не сохраняют фактический usage/cost response в отдельный usage ledger; просмотренные сервисы используют quote estimate как фактическую стоимость либо сохраняют только диапазон оценки.
- В `generation_service.py` общий job confirmation переводит job в `queued` и прямо возвращает `execution: not_configured`; комментарий указывает, что provider worker должен быть развёрнут отдельно. Значит, generic jobs API сам по себе не запускает генерацию.
- Это создаёт два разных lifecycle: generic quote/confirm/queued workflow и отдельные modality services, которые создают job и непосредственно вызывают provider. Их согласованность не доказана.

### Дополнительные findings

| ID | Severity | Finding | Затронутые блоки | Следующее действие |
|---|---|---|---|---|
| GEN-01 | High | Atomic reservation PR #126 пока не доказанно подключён к старым modality service flows; GET-then-create остаётся race-prone | 4, 8, 9 | Route-to-reservation wiring audit + concurrency test на каждом типе |
| GEN-02 | High | Quote estimate используется как `actual_cost_usd` в нескольких сервисах без provider usage reconciliation | 4, 5, 8 | Разделить estimate/provider usage/customer settlement |
| GEN-03 | High | Generic confirm workflow ставит `queued`, но возвращает `execution: not_configured`; worker execution отсутствует в этом сервисе | 4, 8 | Единый job orchestrator либо явно развести API-контракты |
| GEN-04 | Medium | Speech adapter MIME contract шире service-layer allowlist (`audio/*` против exact `audio/wav`) | 5 | Проверить фактический Gemini response MIME и тестировать PCM/WAV conversion |
| GEN-05 | Medium | Music service фиксирует `audio/mpeg`; provider response MIME не используется/не подтверждён | 5, 7 | Проверить реальный payload signature и MIME |
| GEN-06 | Medium | Проверка image reference основывается на заявленном MIME/base64/size, но не на magic bytes и безопасном image decode | 4, 7, 9 | Decode/re-encode с ограничениями пикселей и проверкой сигнатуры |
| GEN-07 | Medium | Cleanup при ошибках — best effort; отдельного orphan sweeper/reconciliation в просмотренных сервисах нет | 4, 7, 8 | Durable cleanup queue и периодическая сверка объектов/metadata |
| GEN-08 | Medium | Provider request timeout может оставить неизвестный исход у image/music/speech; безопасный retry/idempotency не подтверждены | 4, 5, 8 | Не повторять платный submit вслепую; сохранять submission state/idempotency |

### Корректировка готовности

- Блок 4: adapters и service-layer flows найдены в кандидатной ветке; интеграция с atomic reservations, единый orchestrator и реальный end-to-end execution остаются не подтверждены.
- Блок 5: TTS/Music adapters существуют; MIME/format contracts и provider-reported usage требуют проверки.
- Блок 8: атомарный механизм имеет зелёные изолированные CI проверки в PR #126, но интеграция с четырьмя генераторами и реальный финансовый settlement не подтверждены.
- Блок 9: дополнительная проверка входных файлов нужна на уровне actual decoding/signature, не только заявленного MIME.

### Порядок следующих проверок

1. Найти все FastAPI route definitions и доказать, какие сервисы реально вызываются из API.
2. Сопоставить каждый route с PR #126 reservation functions и проверить отсутствие bypass.
3. Проследить persisted video interaction ID и recovery after process restart.
4. Добавить контрактные tests на MIME/signature и provider usage parsing.
5. Проверить idempotency и orphan cleanup в isolated tests.


## Корректировка route-to-quota audit — 2026-12-05 (проверка ветки PR #126)

Проверены фактические FastAPI routes в `backend/app/main.py` (blob `424551ff867a1e47fb11577892a04b66f8a56bef`) и modality services в ветке `fix/atomic-generation-quota-reservations-2026-12-04`. Эта проверка уточняет и **заменяет устаревшее утверждение** выше о том, что image/music/speech не подключены к atomic reservation.
### Подтверждено: PR #126 reservation wiring уже подключён
Все четыре modality service вызывают `create_job_with_quota` перед созданием generation job:

- Image: `image_service.py`, лимит 5 за 24 часа.
- Video: `video_service.py`, лимит 2 за 24 часа.
- Music: `music_service.py`, лимит 3 за 24 часа.
- Speech: `speech_service.py`, лимит 3 за 1 час.

Общий helper `generation_quota.py` вызывает RPC `reserve_generation_quota`, создаёт job, пытается прикрепить reservation к job и затем освобождает временный hold в `finally`. SQL-функция считает уже созданные jobs плюс активные незакреплённые reservations. Следовательно, reservation wiring в этих четырёх прямых modality flows **подтверждено исходным кодом PR #126**, хотя миграция всё ещё не применена к Supabase, а runtime execution не проверен.

### Найденные route/lifecycle разрывы

1. `POST /generation/{speech|music|image|video}` вызывает соответствующий modality service; это прямые provider execution routes. Для этих четырёх routes wiring с atomic reservation подтверждено.
2. `POST /generation/jobs` отдельно вызывает `create_generation_job` напрямую, без `create_job_with_quota`. Generic job API разрешает kinds image/video/speech/music. `POST /generation/jobs/{job_id}/confirm` лишь меняет статус на `queued` и возвращает `execution: not_configured`; provider не вызывается. Это отдельный неисполняемый workflow, но он создаёт строки в `generation_jobs`, которые учитываются SQL quota count. Риск: generic pending/queued jobs могут расходовать пользовательскую квоту и загрязнять лимиты, хотя генерацию не запускают. Нужны отдельные kind/status rules или единая orchestrator boundary.
3. Во всех modality services остаётся предварительный GET по `settings->>quote_id` перед atomic reservation. Atomic quota не делает проверку уникальности quote атомарной: два параллельных запроса с одним quote_id могут оба пройти GET, затем каждый создать job, если quota позволяет. Нужна DB unique/idempotency constraint или atomic consume-quote RPC.
4. Video interaction ID сохраняется после ответа provider в двух местах: `generation_jobs.provider_job_id` и `settings.interaction_id`. Status route `GET /generation/video/{job_id}` читает эти поля и опрашивает provider. Это даёт восстановление polling после перезапуска процесса **если provider submission ID успел сохраниться**. Полная durable recovery при падении между успешным provider submit и PATCH записи interaction ID не доказана; такой uncertain-submit window остаётся.
5. В generic job endpoints `GET /generation/jobs`, `GET /generation/jobs/{job_id}`, confirm и cancel работают через generation_service. Generic confirm не исполняет provider, поэтому не должен трактоваться как завершённая генерация.
6. Orphan cleanup остаётся best-effort: в просмотренных modality services нет подтверждённого durable sweeper/periodic reconciliation. Нужен отдельный recovery job для Storage objects, media_assets и generation_jobs.

### Новые/уточнённые findings

| ID | Severity | Finding | Blocks | Статус |
|---|---|---|---|---|
| GEN-01 | Resolved in PR #126 code; rollout pending | Четыре direct modality service подключены к `create_job_with_quota`; migration не применена, runtime не проверен | 4, 8, 9 | Код подтверждён; не production |
| GEN-09 | Medium | Generic `/generation/jobs` create route обходит reservation helper; confirm только ставит queued/not_configured, но созданные строки учитываются в quota count | 4, 8 | Подтверждено кодом |
| GEN-10 | Medium | Повторное использование quote проверяется GET-ом до reservation; один quote может быть принят конкурентными запросами | 4, 8 | Подтверждено кодом |
| GEN-11 | High | Video provider interaction ID сохраняется только после provider submit; падение/ошибка PATCH в этом окне может оставить неизвестный исход и job без recovery ID | 4, 8 | Риск подтверждён порядком операций; failure-injection test нужен |
| GEN-07 | Medium | Durable orphan sweeper/reconciliation не найден в проверенных services | 4, 7, 8 | Остаётся открытым |
| GEN-08 | Medium | Idempotency/retry safety для платных provider submissions не подтверждена | 4, 5, 8 | Остаётся открытым |

### Обновлённый следующий план

- [ ] Не переписывать quota wiring в четырёх modality services: оно уже присутствует в PR #126.
- [ ] Проверить и изолировать generic jobs API: запретить direct creation для billable modality kinds либо включить единый reservation lifecycle; определить отдельные лимиты для non-billable draft jobs.
- [ ] Добавить atomic quote consumption/idempotency key, чтобы один quote нельзя было использовать конкурентно.
- [ ] Добавить failure-injection test на video submit success → persistence failure; сохранять uncertain state и reconciliation marker, не помечать job обычным failed.
- [ ] Проверить SQL migration и helper на disposable PostgreSQL/Supabase только; production и Mirror не трогать.
- [ ] Добавить durable orphan sweeper и проверку provider usage/actual cost.
- [ ] Contract tests на WAV/MP3/MP4/image signatures и provider MIME/usage parsing.

### Evidence / границы

- Ветка проверяемого кода: `fix/atomic-generation-quota-reservations-2026-12-04`.
- PR #126 head SHA по последней известной проверке: `4ebff2729162c72e56185113fca40a443d718d4d`; blob SHA отдельных файлов зафиксированы в audit notes, но CI не запускался повторно в рамках этого route audit.
- Route source: `backend/app/main.py`, blob `424551ff867a1e47fb11577892a04b66f8a56bef`.
- Helper source: `backend/app/services/generation_quota.py`, blob `fa30e60e6c3c44682862c25389cbee8bc08005df`.
- SQL migration: `supabase/migrations/0018_atomic_generation_quota_reservations.sql`, blob `e261cc9afb18896f41f3adbecca1eb6d098038cd`.
- Ни одна миграция не применялась; production Render, production Supabase и Mirror не изменялись.


## Исправительная работа 2026-12-05 — PR #137 (draft)

Ветка: `fix/generation-route-idempotency-video-recovery-2026-12-05`  
PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/137  
Base: `fix/atomic-generation-quota-reservations-2026-12-04`  
Последний подтверждённый head SHA на момент обновления реестра: `3a43631105a9216e211519eaf7a12cd626344d6d`.

### Исправления в коде (draft, CI выполняется)
- GEN-09: generic `POST /generation/jobs` теперь отвечает 409 для billable kinds image/video/speech/music; эти типы должны проходить специализированный quote/confirm/quota/provider flow.
- GEN-10: добавлена миграция `0019_atomic_generation_quote_claims.sql` с owner+kind+quote unique claim, advisory lock, коротким TTL для незакреплённого claim и постоянным закреплением за созданным job. Все четыре modality services передают quote_id в общий helper; GET-then-create race удалён.
- Добавлены unit tests для успешного claim, replay denial и освобождения pending claim при отказе quota.
- PostgreSQL integration test расширен проверкой конкурентного claim (20 запросов, ожидается ровно один успех) и запретом replay после attach к job.
- Workflow `generation-quota-postgres.yml` применяет migrations 0018 и 0019 только к disposable PostgreSQL fixture.
- GEN-11: video flow после получения provider interaction ID больше не помечает job обычным failed при ошибке первого PATCH; повторяет сохранение ID и при успехе оставляет job processing/recovery_pending. Если обе попытки persistence падают, состояние может остаться неопределённым — durable recovery worker ещё не реализован.
- Добавлен failure-injection unit test на provider accepted → первый persistence PATCH failure → повторное сохранение ID.

### Текущий CI
Для head SHA `3a43631105a9216e211519eaf7a12cd626344d6d` GitHub Actions запустил:
- PostgreSQL atomic quota integration, run `47488843297` — IN PROGRESS при последней проверке.
- Backend unit tests, run `47488843290` — IN PROGRESS при последней проверке.

CI пока не PASS; дальнейшие исправления зависят от результатов этих run. Проверки на production не выполнялись.

### Оставшиеся ограничения
- Migration 0019 не применялась ни к одному Supabase.
- Quote claim привязан к созданному job, но не решает случай, когда сам provider timeout произошёл после фактического принятия запроса и до возврата interaction ID.
- Повторная запись provider ID выполняется только синхронно в request path; durable reconciliation worker/orphan sweeper отсутствует.
- Provider actual cost reconciliation остаётся открытым; estimated cost не считать подтверждённым фактическим счётом.
- GEN-04/05/06/07/08 и часть GEN-11 остаются открытыми.

### Межблочное влияние
- Блок 4 (генераторы): generic route isolation, quote claim, video accepted-submit recovery.
- Блок 8 (финансы/квоты): конкурентная защита quote и quota reservation.
- Блок 9 (backend/security): service-role-only RPC, RLS для claim table, миграция без production применения.
- Блок 7 (медиатека): indirect — video job lifecycle; orphan cleanup всё ещё нужен.

**Безопасность:** PR #137 остаётся draft/open; не merge, не deploy. Production Render, production Supabase и Mirror не изменялись.


## CI follow-up PR #137 — исправление тестовых сценариев квот — 2026-12-05

Проверены фактические логи run `47488843290` на merge SHA `ca775ce0c24516d5739fb6dace784365cda18aab`:
- 48/52 backend unit tests прошли; четыре старых теста лимитов генерации завершились ошибкой.
- Причина установлена по логам и исходникам: тесты использовали старую mock-последовательность GET `used_quote` → GET recent jobs. После перехода на атомарный RPC `claim_generation_quote` mock возвращал список вместо ожидаемого объекта claim, поэтому helper корректно отвечал 409 ещё до проверки quota.
- Это ошибка тестовых заглушек/сценариев, а не доказательство того, что реальный quota limit отвечает 409 вместо 429.

В PR #137 обновлены четыре теста:
- `backend/tests/test_image_service.py`
- `backend/tests/test_music_service.py`
- `backend/tests/test_speech_service.py`
- `backend/tests/test_video_service.py`

Теперь каждый тест явно моделирует успешный атомарный quote claim, отказ quota reservation и освобождение pending claim; ожидаемый ответ лимита — 429, job не создаётся. Изменения отправлены отдельными commits в ту же draft ветку; последний из этих commits: `00edfdfd6861f63d2cc3e407f62d79906b42a5e7`.

PostgreSQL integration workflow для предыдущего head `3a43631105a9216e211519eaf7a12cd626344d6d` — PASS (run `47488843297`). Backend unit workflow на том же старом head — FAIL (run `47488843290`, четыре устаревших mocks). Для новых commits новый CI run пока не найден, поэтому исправление тестов ещё не считается подтверждённым PASS.

Следующий шаг: добиться/получить новый backend CI run для актуального PR head, проверить полный результат и затем повторить PostgreSQL integration workflow на том же актуальном head. PR остаётся draft/open/unmerged; migrations 0018/0019 не применялись; production Render/Supabase и Mirror не менялись.


## Повторный CI PR #137 — актуальный head PASS — 2026-12-05
Актуальный head PR #137: `00edfdfd6861f63d2cc3e407f62d79906b42a5e7`.
После исправления четырёх устаревших quota mocks оба workflow повторно завершились успешно:
- Backend unit tests — **PASS**, run `47489262586`; job `backend-tests`, все шаги завершены success.
- PostgreSQL atomic quota integration — **PASS**, run `47489262549`; job `postgres-integration`, disposable Supabase-like fixture создан, migrations 0018 и 0019 применены только к disposable PostgreSQL, concurrency/quota lifecycle tests завершились success.
- Старый backend run `47488843290` был FAIL из-за четырёх старых mock-сценариев; новый head исправил их, новый unit run PASS.

Это подтверждает unit и isolated PostgreSQL integration на указанном head. Не подтверждает live Supabase runtime, production deployment, реальную тарификацию provider или полный durable recovery worker.

PR #137 остаётся draft/open/unmerged. Миграции 0018/0019 не применялись ни к production, ни к Mirror, ни к пользовательскому Supabase. Production Render и Supabase не менялись.

Следующий безопасный этап: провести отдельный code review миграции 0019 и claim lifecycle (TTL, owner/kind scope, attach/release failure, deletion semantics), затем продолжить открытые GEN-02/04/05/06/07/08 и durable video reconciliation. Не объединять PR без отдельного согласия пользователя.


## Code review миграции 0019 — stale pending claim token — 2026-12-05

Проверены фактические SQL и helper в PR #137. Найден edge case высокой важности для idempotency:

- Pending claim живёт 900 секунд. Ранее после истечения TTL повторный claim обновлял ту же строку, сохраняя прежний UUID id.
- Если первый HTTP request задержался дольше TTL, второй request мог reclaim-нуть ту же строку. Первый request всё ещё имел прежний claim UUID и мог attach-нуть claim уже после reclaim, тем самым присвоив его чужому job и сорвав attach второго request.
- Исправление: при reclaim генерируется новый UUID (id = gen_random_uuid()), старый token становится недействительным; attach разрешён только пока claim не истёк (expires_at > clock_timestamp()).
- Добавлен disposable PostgreSQL integration scenario: expired claim reclaim-ится, новый ID отличается, старый token не может attach-нуть job.

Изменённые файлы: supabase/migrations/0019_atomic_generation_quote_claims.sql; backend/tests/test_generation_quota_postgres.py.
Commits: SQL fix c3b708b5d250121f27fbbc691a68b4328a09d959; integration test 26e34f62a1ba5b0397385951c2b60e8e0f775b15.

На head 26e34f62a1ba5b0397385951c2b60e8e0f775b15 запущены PostgreSQL integration run 47489650519 и Backend unit run 47489650534; оба были IN PROGRESS при последней проверке. До завершения CI fix внесён, но не подтверждён. PR остаётся draft/open/unmerged; production Render, production Supabase и Mirror не изменялись.


## Quote-claim CI и дополнительная проверка владельца — 2026-12-05

На head `26e34f62a1ba5b0397385951c2b60e8e0f775b15` оба workflow завершились PASS:
- PostgreSQL atomic quota integration: run `47489650519` — PASS; disposable fixture, migrations 0018/0019 и concurrency/lifecycle tests успешно.
- Backend unit tests: run `47489650534` — PASS.

Затем code review выявил ещё один invariant: RPC attach ранее проверял claim ID и TTL, но не сверял owner_id и kind у generation job. Добавлено условие EXISTS: claim разрешено прикреплять только к job того же владельца и той же modality. Добавлен PostgreSQL integration test, который пытается прикрепить claim владельца A к job владельца B и ожидает отказ.
Последние commits PR #137:
- `357940a99ed7f19f2cd3ada30b4015bf20738cbc` — owner/kind match guard в migration 0019.- `88328df53fe1b73ccd4eaf4558b8f73db38fae69` — cross-owner attach integration test.

Текущий PR head: `88328df53fe1b73ccd4eaf4558b8f73db38fae69`. На момент обновления реестра workflow runs для этого head ещё не появились; PASS на предыдущем head не распространяется автоматически на новый commit. Четыре quote generators формируют quote_id как SHA-256 hex digest от canonical JSON (64 символа), что соответствует SQL length check; payload basis различается по modality и включает значимые параметры/модель.

PR #137 остаётся draft/open/unmerged. Никаких production migrations/deploys не выполнялось; production Render, production Supabase и Mirror не изменялись.


## Аудио storage round-trip tests — PR #140 — 2026-12-05

PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/140  
Branch: `test/audio-storage-service-roundtrip-2026-12-05`  
Head SHA: `15b4d53483fbd129aebdb355f0db02820ff95e3a`  
Статус PR: open, draft, unmerged; base — PR #138 branch.

### Что добавлено
- `backend/tests/test_music_storage_roundtrip.py`: mocked service-level тесты MP3 upload, приватного object path, Content-Type, media_assets metadata, signed URL, job succeeded; cleanup при отказе регистрации media asset; отказ malformed MP3 до upload.
- `backend/tests/test_speech_storage_roundtrip.py`: аналогичные WAV сценарии.
- Все provider, Supabase REST и Storage взаимодействия изолированно mocked. Это не live Supabase/Storage verification.

### CI evidence
- Backend unit tests run `47492673927`, run #1002 — **PASS**.
- Проверенный head SHA совпадает с PR head: `15b4d53483fbd129aebdb355f0db02820ff95e3a`.
- Job `backend-tests`: completed/success; setup, checkout, Python setup, dependency install и unit tests — success.

### Границы и остаток
- Проверены upload → media_assets → signed URL → job state, а также cleanup attempt при media registration failure.
- Не проверены реальные Supabase Storage permissions, signed URL access в живом проекте, реальные provider requests или production runtime.
- WAV test fixture подтверждает только RIFF/WAVE signature/header shape, а не полноценное декодирование/валидность всех RIFF chunks.
- Cleanup test подтверждает попытку DELETE и failed job state, но не гарантирует удаление при реальном сетевом сбое.
- PR остаётся draft/open/unmerged. Никаких deploy, migrations или обращений к production Supabase/Mirror не выполнялось.

### Влияние на реестр
- Блоки 4 и 5: mocked service-level audio storage lifecycle теперь покрыт CI.
- Блок 7: media asset registration и signed URL flow проверены на уровне mocked service integration, но не заменяют отдельную media-library/staging проверку.
- Блок 9: cleanup path покрыт mock-тестом; реальные storage policies/grants остаются непроверенными.


## Аудио cleanup recovery — PR #141/#142 — 2026-12-05

### PR #141 — initial processing failure recovery
- PR #141: https://github.com/Lina1209/pwa-studio-creative-ai/pull/141
- Head SHA: `fbb9608fdecb440f36ccaad1800667ed5b7b5b0e`.
- Backend unit tests run `474930...` / run #1003 — PASS по проверенному CI evidence.
- Перевод job в `processing` перенесён внутрь общего try/except; при ошибке PATCH генерация не продолжается, сервис пытается пометить job failed.
- PR открыт, draft, unmerged; production не менялся.

### PR #142 — durable cleanup markers
- PR #142: https://github.com/Lina1209/pwa-studio-creative-ai/pull/142
- Актуальный head SHA: `58505dc54539ddbf818fcf78b83876c6fc63c97b`.
- Backend unit tests run `47506661344` / run #1008 — **PASS**; job `backend-tests`, все шаги completed/success.
- Введён helper `backend/app/services/audio_cleanup.py`; music/speech services используют его в error path.
- При неудаче Storage DELETE или metadata DELETE в `generation_jobs.settings.storage_cleanup` сохраняется маркер с bucket/object path/media asset ID и флагами ожидающей очистки.
- Storage DELETE проверяет HTTP status; 404 трактуется как объект уже отсутствует.
- Добавлены mocked failure-injection тесты для Storage HTTP 500 и ошибки удаления metadata в обоих audio flows.
- Test-only commit исправил ожидания object path и UUID media asset ID; финальный CI на новом SHA прошёл.
- PR остаётся draft/open/unmerged. Это unit tests с mock внешних сервисов, не live Supabase/Storage и не production verification.

### Открытые ограничения / follow-up
- Автоматический sweeper/reconciler, который периодически читает cleanup markers и повторяет удаление, **ещё не реализован**.
- Если PATCH самой generation_jobs записи не проходит, marker может не сохраниться; требуется stale-job discovery/reconciliation.
- Нужны тесты отказа финального job PATCH, повторной обработки marker, безопасной идемпотентности и фильтрации по owner/bucket/path.
- Перед worker implementation проверить schema и индексы `generation_jobs.settings`, `media_assets.generation_job_id`, ownership constraints; любые SQL изменения — только disposable PostgreSQL fixture.
- Следующий этап: отдельный draft PR для bounded, idempotent cleanup reconciler (lease/lock, retry/backoff, max attempts, audit counters), без production deployment.

### Межблочное влияние
- Блоки 4/5: failure cleanup аудиогенерации и storage lifecycle.
- Блок 7: orphan metadata/storage objects.
- Блоки 8/9: job state integrity, ownership, безопасная повторная обработка.
- Никаких merge/deploy/migrations в production Supabase, Render или Mirror не выполнялось.


## Audio cleanup reconciler — PR #143 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/143
- Branch: `feat/audio-cleanup-reconciler-2026-12-05`
- Head SHA: `6c282806170fc7cb2d62291baec19153a7b5bcee`
- Статус: open, draft, unmerged.
- Backend unit CI run `47506815393` — **IN PROGRESS** при обновлении реестра; PASS пока не подтверждён.
- Добавлен `backend/app/services/audio_cleanup_reconciler.py`: ограниченный batch (1–100), выборка job с cleanup marker, удаление media metadata по asset ID + owner, удаление объекта только из фиксированного bucket `studio-media`, проверка owner/modality prefix и защита от path traversal, 404 считается уже выполненной очисткой.
- Сохраняются attempt_count, last_attempt_at, sanitized last_error; при завершении marker остаётся как audit record с `required=false` и completed_at.
- Добавлены mocked unit tests: успешная очистка обоих артефактов, частичная ошибка Storage с сохранением pending marker, небезопасный object path, ограничение batch size.
- Важно: это callable core, не расписание и не включённый worker. Не добавлен публичный API route; запускать можно только из одного планировщика/экземпляра, так как distributed lease пока отсутствует. Повторные DELETE идемпотентны, но параллельный запуск нескольких worker instances пока не разрешён.
- До включения cron/worker нужны подтверждённый CI, тест на отказ PATCH самого job marker, operational alerting и решение о single-instance scheduling/lease.
- Production Render, production Supabase и Mirror не затрагивались; миграций нет.


## Audio cleanup reconciler — CI follow-up и PATCH failure test — 2026-12-05

Это дополнение **заменяет прежний статус IN PROGRESS** в записи PR #143 выше.

- Новый head после добавления regression test: `506a34d771ae0e7733de09a2a5116889f3072b2b`.
- Backend unit CI run `47507107199`, run #1010 — **PASS**.
- Job `backend-tests` (ID `145633803735`) завершён `completed/success`; setup, checkout, Python setup, dependency install и backend unit tests — success.
- Добавлен тест `test_final_marker_patch_failure_propagates_for_idempotent_retry`: если Storage DELETE уже прошёл, но PATCH cleanup marker в `generation_jobs` падает, reconciler не сообщает completion и пробрасывает ошибку. Следующий запуск повторяет DELETE; Storage 404 считается уже очищенным, затем можно сохранить completion marker.
- Проверенный тестовый сценарий использует mocks. Он подтверждает поведение кода при ошибке PATCH, но не проверяет реальную сеть/Supabase и не обеспечивает distributed locking.
- Код review подтвердил, что service-generated paths имеют ожидаемую форму `<owner_id>/<kind>/<uuid>.<ext>` для music и speech; текущая проверка ровно трёх сегментов соответствует этим двум путям.
- Reconciler остаётся callable-функцией без cron/scheduler integration и без lease/lock. До добавления расписания требуется single-instance guarantee либо distributed lease, плюс operational monitoring/retry policy.
- PR #143 остаётся open/draft/unmerged. Production Render, production Supabase и Mirror не затрагивались; migrations не выполнялись.

### Следующий безопасный этап
1. Проверить реальную схему `generation_jobs`/JSON settings и контракт PostgREST filter/order на disposable PostgreSQL/Supabase-like fixture.
2. Добавить тесты повторного запуска после уже удалённых metadata/object и отсутствующего asset ID.
3. Спроектировать lease/locking и bounded retry/backoff до подключения расписания.
4. Только после этих проверок рассматривать isolated staging round-trip; production не трогать.

## Idempotent audio cleanup retry tests — PR #144 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/144
- Branch: `test/audio-cleanup-idempotent-retries-2026-12-05`
- Latest head SHA: `7e94c5e44fcb436bf10d8535a7914890dabda1a3` (initial CI-tested commit `9b19180cef3b2443092fa59fd721fd66620249ea`).
- Backend unit CI run `47508845008`, run #1011 — **PASS**; job `backend-tests` completed/success, including dependency installation and backend unit tests.
- Added `test_already_absent_metadata_and_storage_object_are_idempotent_success`: owner-scoped metadata DELETE with an empty response and Storage HTTP 404 both count as already-clean; marker becomes complete with both pending flags false.
- Added `test_missing_asset_id_stays_pending_without_unscoped_metadata_delete`: missing asset ID remains pending and no metadata DELETE is issued.
- Strengthened the successful metadata DELETE assertion to verify both asset ID and owner ID filters.
- Latest follow-up commit `7e94c5e44fcb436bf10d8535a7914890dabda1a3` adds assertions for the exact PostgREST JSON-path filter, batch limit/order, owner-scoped PATCH filters, and preservation of unrelated `settings` keys. CI for this latest commit has not yet been observed; the PASS below applies to the initial commit only.
- Tests use mocked PostgREST/Storage clients. This is not a real PostgREST contract test, disposable database integration, or live Supabase verification.
- PR #144 remains open/draft/unmerged and is stacked on PR #143. No migrations, deployment, production Supabase, Render, or Mirror changes.

### Next safe stage after PR #144
1. Add a disposable PostgreSQL/PostgREST-compatible contract test for JSON-path selection `settings->storage_cleanup->>required=eq.true`, stable ordering/limit, owner-scoped DELETE/PATCH filters, and JSON settings replacement semantics.
2. Design a lease with atomic acquisition/expiry and owner-safe release before any scheduler integration; do not rely on a single-instance assumption as a long-term concurrency control.
3. Add bounded retry/backoff and observability (attempt ceiling, oldest pending age, failures) without exposing object paths or credentials in logs.
4. Keep the reconciler callable-only until those tests and operational safeguards pass.

## Audio cleanup idempotency — latest CI confirmation for PR #144 — 2026-12-05

Это дополнение **заменяет прежнюю пометку о неподтверждённом CI** в разделе PR #144 выше.

- Проверенный head SHA: `7e94c5e44fcb436bf10d8535a7914890dabda1a3`.
- Backend unit CI run `47509165888`, run #1012 — **PASS**.
- Job `backend-tests` завершён `completed/success`; setup, checkout, Python setup, dependency installation и backend unit tests — все шаги success.
- Следовательно, последний commit PR #144 с проверками точного PostgREST JSON-path filter, batch limit/order, owner-scoped PATCH filters и сохранения unrelated settings имеет зелёный backend unit CI.
- Граница доказательства: все PostgREST/Storage вызовы остаются mocked. Это не реальный PostgREST, не disposable PostgreSQL contract test и не live Supabase verification.
- PR #144 по-прежнему open/draft/unmerged; PR #143 также open/draft/unmerged. Production Render, production Supabase и Mirror не менялись; миграции не запускались.

### Следующий этап — disposable contract/integration test

1. Проверить workflow и тестовую инфраструктуру репозитория для disposable PostgreSQL; отдельно определить, достаточно ли PostgreSQL JSONB test для проверки семантики или нужен настоящий PostgREST container для проверки HTTP query contract.
2. Добавить изолированный тест выборки `settings->storage_cleanup->>required=eq.true`, сортировки/лимита, owner-scoped metadata DELETE и job PATCH с сохранением unrelated JSON settings.
3. Не называть PostgreSQL-only тест PostgREST integration: HTTP filter parsing требует настоящего PostgREST либо отдельного совместимого сервиса.
4. После contract test спроектировать атомарный per-job lease (job_id + owner_id + token + expiry), включая expiry/reclaim, stale-token rejection и конкурентное получение.
5. До lease, retry/backoff и monitoring не подключать cron/scheduler и не запускать несколько reconciler workers параллельно.


## Disposable PostgreSQL lease + cleanup contract — PR #145 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/145
- Branch: `test/audio-cleanup-postgres-lease-contract-2026-12-05`
- Current head SHA: `d0ff3502335d97b058b17b71e46c795390b81836`.
- Stacked on PR #144; open/draft/unmerged.
- Added migration candidate `supabase/migrations/0020_generation_worker_leases.sql`: atomic per-job lease acquisition, owner check, expiry reclaim with a new random fencing token, and release requiring job ID + owner ID + current token.
- Added disposable PostgreSQL 17 contract test for 24-way concurrent acquisition (exactly one winner), owner isolation, expiry/reclaim, stale-token release rejection, safe current-token release and reacquisition.
- Extended the same test for PostgreSQL JSONB marker selection, stable ordering/limit, owner-scoped metadata deletion, and preservation of unrelated job settings.
- Added `.github/workflows/audio-cleanup-lease-pg17.yml`; it provisions a disposable PostgreSQL 17 service and applies migration 0020 only to that CI database.
- GitHub Actions run lookup for the current head returned no runs at the time of this update. CI is therefore **NOT CONFIRMED**; do not report these tests as passed until a run is observed.
- Scope boundary: PostgreSQL JSONB semantics are tested, not PostgREST HTTP query parsing. The lease schema is not yet wired into `reconcile_audio_cleanup_markers`; no scheduler/cron is added.
- Migration is a candidate only. It has not been applied to production Supabase, Render, or Mirror. No merge/deploy.

### Remaining work before calling generator/audio recovery closed

1. Confirm PR #145 PostgreSQL 17 CI and fix any SQL/test failures.
2. Wire lease acquire/release around each cleanup job in reconciler; release only after durable marker PATCH, and ensure exceptions cannot release a replacement token.
3. Add integration tests for lease-held jobs being skipped, partial cleanup retry, marker PATCH failure, expired-lease takeover and two concurrent reconciler processes.
4. Add bounded retry/backoff and operational counters/alerts (pending count, oldest pending age, attempt ceiling); keep logs free of object paths and credentials.
5. Verify all four generator routes (image/video/music/speech) use the atomic quota and quote-claim APIs on one coherent candidate branch; confirm latest CI for stacked PR #137 and route-level integration.
6. Run isolated provider/storage round-trips and reconcile provider-reported usage separately from estimates before any production rollout.



## PostgreSQL 17 lease contract — PR #146 — CI verified — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/146
- Branch: `test/audio-cleanup-lease-contract-main-2026-12-05`
- Latest head SHA: `de7ba7b925d149c704bf467bf0d9f9dbd81e6b8e`.
- Open, draft, unmerged; targets `main`.
- PostgreSQL 17 workflow run `47510327574`, run #181 — **PASS**. Job `audio-cleanup-lease-contract` passed fixture creation, migration application, and test execution.
- Contract verifies 24 concurrent workers contend for one job and exactly one gets a lease; foreign owner cannot acquire; expired lease can be reclaimed with a new token; stale token and wrong owner cannot release; current token can release; released job can be reacquired.
- Also verifies PostgreSQL JSONB cleanup marker selection, ordering/limit, owner-scoped metadata delete, and preservation of unrelated settings.
- Kati/backend unit workflow run `47510327564`, run #1456 — **PASS**. Initial run failed because generic unittest discovery imported the PostgreSQL-only script without psycopg; import is now optional for generic discovery, while the dedicated PG17 job installs psycopg.
- The existing `wallet-contract` job in run #181 skipped its own proposed integration steps because its separate proposed SQL/test files are absent on this branch; this is not counted as wallet integration PASS.
- PR #145 was closed as a duplicate stacked draft, superseded by clean PR #146 targeting main.
- Boundary: this is PostgreSQL/JSONB contract coverage, not PostgREST HTTP parsing. Lease is not wired into audio reconciler. No scheduler, production migration, merge, or deployment.
- Production Render, production Supabase, and Mirror untouched.

### Next work to finish recovery path

1. Wire per-job lease acquire/release into `reconcile_audio_cleanup_markers`, ensuring the lease is held before any cleanup and released only after durable marker PATCH (or safely released on failure with matching token).
2. Add tests for lease contention/skip in reconciler, expiry takeover, PATCH failure, and two parallel reconciler invocations.
3. Add bounded retry/backoff and monitoring for pending count, oldest pending age, attempts, and failures; never log object paths or credentials.
4. Confirm the latest CI on PR #143/#144 and then continue the unified generator/quota review; no production rollout until all stacked candidates are reviewed together.


## Atomic generation quota hardening — PR #147 — CI verified — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/147
- Branch: `fix/owner-safe-quota-attachment-2026-12-05`
- Head SHA: `4475ff02895cdfc3173f18ea681e8017456dc1e1`.
- Open, draft, unmerged; stacked on PR #137.
- Review found that `attach_generation_quota_reservation(p_reservation_id, p_job_id)` in migration 0018 updated by reservation ID only. Although RPC execution is service-role-only, it did not itself enforce that the job owner and modality match the reservation.
- Migration 0021 replaces this function with owner + kind match, pending-only, unexpired-only attachment; prevents reservation rebinding.
- Added disposable PostgreSQL tests for cross-owner attachment rejection, wrong-modality rejection, and preventing a second job from reusing an already attached reservation.
- PostgreSQL atomic quota integration run `47510481020`, run #17 — **PASS**; migration chain 0018/0019/0021 and integration tests passed on disposable PostgreSQL 16.
- Backend unit tests run `47510481048`, run #1017 — **PASS**.
- No production migration, merge, or deployment.

## Latest quota/video recovery CI confirmation for PR #137

- PR #137 head `88328df53fe1b73ccd4eaf4558b8f73db38fae69` now has confirmed CI:
  - Backend unit run `47489926192`, run #995 — **PASS**.
  - PostgreSQL atomic quota integration run `47489926202`, run #16 — **PASS**.
- This confirms the latest PR #137 head after owner/kind quote-claim guard and cross-owner attach integration test. Provider-accepted/video-interaction persistence crash window remains an operational recovery gap; no durable background provider reconciliation worker is yet enabled.



## Real PostgREST cleanup contract — PR #148 — CI verified — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/148
- Branch: `test/audio-cleanup-postgrest-contract-2026-12-05`
- Latest head SHA: `f619d702f11f6283ea067987e3122bd26cf86eae`.
- Open, draft, unmerged; stacked on PR #146.
- Workflow run `47510774312`, run #184 — **PASS**. Job `audio-cleanup-lease-contract` passed:
  - Per-job lease concurrency/fencing test.
  - Real PostgREST HTTP test against disposable PostgreSQL 17 + PostgREST v12.2.3.- HTTP contract confirms the exact JSON-path filter `settings->storage_cleanup->>required=eq.true`, ordering and limit, owner-scoped metadata DELETE, owner-scoped job PATCH, and JSON settings preservation.
- Initial test run found fixture cross-talk because the lease test had already seeded older pending rows. Test data was isolated under a unique owner and rerun passed.- Wallet-contract job in this workflow completed successfully but its unrelated proposed integration steps were skipped because their files are not part of this PR; not counted as a wallet PASS.
- No live Supabase, Render, or Mirror access; no merge/deployment.

### Operational note
A draft test file was briefly created on `main` by a file-write call that did not apply its branch argument; it was immediately deleted in commit `e3ad209932f5e91c51c64409529d13d3b67f413c`. No application code, runtime configuration, database, or deployment was changed by that temporary file.



## Quote replay fallback hardening — PR #149 — CI verified — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/149
- Branch: `fix/quote-replay-job-fallback-2026-12-05`
- Head SHA: `f5b6cb1975c2b4668d31bbe12f4b87ba0e603231`.
- Open, draft, unmerged; stacked on PR #147.
- Code review found a partial-failure gap: if a generation job was created but quote-claim attachment failed, the pending claim could expire; the old claim function did not inspect the persisted job's `settings.quote_id` before allowing a reclaim.
- Migration 0022 adds an owner + modality + quote ID check against `generation_jobs` after the advisory lock and before a new/reclaimed quote claim is granted.
- PostgreSQL integration run `47510885571`, run #18 — **PASS** on disposable PostgreSQL 16; migrations 0018/0019/0021/0022 and concurrency/lifecycle tests completed.
- Backend unit tests run `47510885607`, run #1018 — **PASS**.
- All four generation service adapters (image/video/music/speech) were checked: each stores `quote_id` in job settings and passes it into shared quota/claim admission, so the fallback guard applies consistently.
- No production migration, merge, or deployment.

## Current focused PR/CI snapshot for this workstream

- PR #142 durable audio cleanup markers: backend unit CI #1008 PASS at SHA `58505dc54539ddbf818fcf78b83876c6fc63c97b`.
- PR #143 bounded audio cleanup reconciler: backend unit CI #1010 PASS at SHA `506a34d771ae0e7733de09a2a5116889f3072b2b`.
- PR #144 idempotent cleanup retries: backend unit CI #1012 PASS at SHA `7e94c5e44fcb436bf10d8535a7914890dabda1a3`.
- PR #146 PostgreSQL lease contract: PostgreSQL 17 run #181 PASS and Kati/backend run #1456 PASS at SHA `de7ba7b925d149c704bf467bf0d9f9dbd81e6b8e`.
- PR #148 real PostgREST contract: PostgreSQL 17 + PostgREST run #184 PASS at SHA `f619d702f11f6283ea067987e3122bd26cf86eae`.
- PR #137 quote-claim/video recovery: backend unit run #995 PASS and PostgreSQL atomic quota run #16 PASS at SHA `88328df53fe1b73ccd4eaf4558b8f73db38fae69`.
- PR #147 owner-safe quota attachment: PostgreSQL atomic quota run #17 PASS and backend unit run #1017 PASS at SHA `4475ff02895cdfc3173f18ea681e8017456dc1e1`.
- PR #149 quote replay fallback: PostgreSQL atomic quota run #18 PASS and backend unit run #1018 PASS at SHA `f5b6cb1975c2b4668d31bbe12f4b87ba0e603231`.
- All listed PRs remain draft/open/unmerged except PR #145, which was closed as a duplicate superseded by PR #146.
- None of these CI passes prove live provider behavior, production Supabase compatibility, or a production deployment.

### Remaining work in this workstream

1. Wire the tested lease into the actual audio cleanup reconciler and add two-worker tests against PostgREST + PostgreSQL.
2. Add bounded retry/backoff, attempt ceiling, oldest-pending-age metrics and sanitized alerts.
3. Run real provider sandbox round-trips for Gemini image/video/music/speech, validate actual returned formats and usage reporting, and compare actual cost ledger with estimates.
4. Reconcile stacked PRs and schema migration order in a single reviewed release plan; only then consider staging. Production and Mirror remain untouched.


## Lease wired into the actual audio cleanup reconciler — PR #150 — CI verified — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/150
- Branch: `feat/audio-cleanup-lease-wiring-2026-12-05`
- Latest head SHA: `4ecdf6b57566803aa96d617caf59de0b265568e1`.
- Open, draft, unmerged; stacked on PR #143.
- Reconciler now calls `rpc/acquire_generation_worker_lease` before metadata or Storage mutation. A missing token is treated as a live lease conflict and causes a side-effect-free skip.
- After durable owner-scoped job marker PATCH, it releases only using the same `job_id + owner_id + lease_token`. Release failure is counted; lease expiry remains the crash recovery path.
- Added unit tests for lease contention, zero side effects on conflict, acquire/PATCH/release order, and release on final PATCH failure.
- Added a real two-worker HTTP integration: PostgreSQL 17 + PostgREST v12.2.3, with two concurrent invocations reading the same pending job. Exactly one acquires the lease and performs cleanup; the other skips. Final marker is complete and metadata row is absent.
- Dedicated workflow run `47511240187`, run #3 — **PASS**.
- Backend unit run `47511240174`, run #1021 — **PASS**.
- Two initial test harness defects (optional psycopg import and Python package import path) were corrected; latest complete rerun is green.
- No scheduler/public route added. No live Supabase, Render, or Mirror access; no merge or deployment.

## Bounded retry/backoff and cleanup observability — PR #151 — CI verified — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/151
- Branch: `feat/audio-cleanup-backoff-observability-2026-12-05`
- Latest head SHA: `0219c34bbbb626ce7f3bb5b72d4fcfe691619db9`.
- Open, draft, unmerged; stacked on PR #150.
- Retry delay starts at 30 seconds, doubles per attempt, and caps at 1 hour.
- Maximum retry attempts: 8. After the ceiling, the marker remains unresolved (`required=true`) but is marked `exhausted=true` and excluded from automatic retries; this is a dead-letter state requiring operator review, not silent success.
- Legacy markers without retry metadata remain eligible. Due, legacy, exhausted-false, and exhausted-null selections use separate PostgREST text filters; actual PostgREST contract was verified.
- Adds sampled pending/exhausted counts, metadata/object failure counters, oldest pending age, and sanitized alert codes (`AUDIO_CLEANUP_RETRIES_EXHAUSTED`, `AUDIO_CLEANUP_PENDING_OVER_1H`). No paths, URLs, response bodies, secrets, or user content enter telemetry.
- Unit tests run `47513165737`, run #1029 — **PASS**.
- PostgreSQL 17 + PostgREST v12.2.3 integration run `47513165653`, run #11 — **PASS**. Existing two-worker lease contract still confirms exactly one worker performs cleanup.
- The initial integration attempts caught and fixed: Python indentation, a compound JSON-path OR filter, and a text-vs-boolean JSON extraction filter. Final actual PostgREST contract is green.
- No scheduler/public route added; no production Supabase, Render, or Mirror access; no merge/deployment.

### Remaining operational work

1. Add a scheduler/worker entry point only after release-stack review, with bounded batch scheduling and operator controls.
2. Consider lease renewal only if real provider/storage operations can exceed the current 120-second lease; current cleanup requests use 15-second timeouts, but full worst-case timing still needs review.
3. Add a dedicated operator workflow for inspecting/retrying exhausted cleanup jobs safely.
4. Run sandbox provider contract checks for Gemini image/video/music/speech, validate actual provider payloads/MIME, and reconcile actual usage/cost.
5. Reconcile stacked PRs and migration order in one reviewed release plan. Production and Mirror remain untouched.

## Google Android agentic development reference — reviewed and saved to Library — 2026-12-05

- Saved as `/PWA Studio — полезности/Google Android — агентная разработка и PWA Studio — 2026-12-05.md`.
- Conclusion: useful methodology and future native Android roadmap reference, not a reason to add Android SDK/Compose/AppFunctions to the current web PWA.
- Selectively applicable now: independent change review, visual verification on target screen sizes, reusable narrowly-scoped project skills.
- Defer Android CLI, AppFunctions/Android MCP, and Compose A2UI until a separate native Android client is approved; AppFunctions is experimental and requires Android 16+ / Connected Apps early access.


## Atomic lease-token fencing for cleanup marker finalization — PR #152 — CI verified — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/152
- Branch: `fix/audio-cleanup-finalize-fencing-2026-12-05`
- Latest head SHA: `40280394d412bc1f52e168e8ba76f26c387aff85`.
- Open, draft, unmerged; stacked on PR #151 (which itself is stacked on PR #150).
- Replaced the reconciler's direct `generation_jobs` PATCH with `rpc/finalize_generation_worker_cleanup`.
- Migration 0023 creates a SECURITY DEFINER finalizer restricted to service_role. It validates job_id + owner_id + live lease_token, locks the lease row `FOR UPDATE`, then atomically merges only the `storage_cleanup` marker and updates `updated_at`.
- Locking the lease row prevents another worker from reclaiming it while finalization is in flight. An expired/reclaimed token cannot finalize or overwrite the newer worker's marker.
- Added real HTTP/PostgREST integration coverage: expire the first lease, acquire a replacement token, prove the stale token returns false and leaves the job unchanged, then prove the live token finalizes successfully.
- Backend unit run `47513426494`, run #1030 — **PASS**.
- PostgreSQL 17 + PostgREST v12.2.3 run `47513426497`, run #12 — **PASS**.
- Integration log explicitly confirms stale-token rejection after lease reclamation.
- No scheduler/public route, production Supabase, Render, or Mirror access; no merge/deployment.

### Current cleanup workstream status

- PR #150 wires lease acquire/release into the reconciler.
- PR #151 adds exponential backoff, an 8-attempt ceiling, exhausted/dead-letter markers, backlog age metrics and sanitized alert codes.
- PR #152 completes the lease fencing guarantee for the durable marker write itself.
- All three remain draft/open/unmerged and must be reviewed/reconciled as one dependent stack before any staging or production rollout.
- Remaining: scheduler/worker entry point, operator handling for exhausted jobs, sandbox provider E2E and actual usage/cost reconciliation.


## Одноразовая точка запуска audio cleanup worker — PR #153 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/153
- Branch: `feat/audio-cleanup-worker-entrypoint-2026-12-05`.
- Head SHA: `a2636b432a7091b2014ba85517dc636931e10a92`.
- Open, draft, unmerged; stacked on PR #152 branch `fix/audio-cleanup-finalize-fencing-2026-12-05`.
- Добавлен `python -m app.workers.audio_cleanup`: один ограниченный batch, без бесконечного scheduler loop и без публичного HTTP route.
- Безопасный режим по умолчанию: пока `AUDIO_CLEANUP_WORKER_ENABLED=true` явно не выставлен, процесс ничего не запускает и не загружает settings.
- Batch size валидируется в диапазоне 1–100 (по умолчанию 25); при отсутствии Supabase URL/service-role конфигурации worker завершает работу с ошибкой, не выполняя reconciler.
- Используются существующий reconciler, backend REST helper и HTTP client с заданными timeout. Логи не выводят текст исключений, URL, response body или credentials.
- Добавлены unit tests для default-off, ровно одного запуска, отсутствующей конфигурации, неверного batch size и ошибки reconciler.
- На момент обновления реестра CI run для SHA `a2636b432a7091b2014ba85517dc636931e10a92` ещё не найден; тесты НЕ отмечены как PASS.
- Не добавлены Render Cron Job, отдельный Render worker service, расписание, миграция или production env vars. Это только безопасная точка запуска; включение/расписание остаются отдельным решением.
- Production Supabase, Render, Mirror и production data не затрагивались.

### Следующий безопасный порядок

1. Получить и проверить CI PR #153; при необходимости исправить тесты/entrypoint.
2. Провести отдельную ревизию операторского доступа к exhausted jobs: пока не добавлять публичную ручку; определить owner/admin-only механизм, аудит и защиту от повторного списания/удаления.
3. После подтверждения максимального времени операций проверить, достаточно ли lease TTL 120 секунд; не добавлять heartbeat без доказанной необходимости.
4. Отдельно оценить стоимость и риск Render Cron Job (включая тариф/частоту/таймауты); не создавать и не включать его без явного согласия.
5. Затем — provider sandbox contract tests и сверка реального usage/cost по image/video/music/speech.



## CI confirmation for one-shot worker entrypoint — PR #153 — 2026-12-05

- PR #153 head SHA `a2636b432a7091b2014ba85517dc636931e10a92`.
- Backend unit workflow run `47513992161`, run #1031 — **PASS**.
- Job `backend-tests`: setup, checkout, Python setup, dependency install and backend unit test step all completed successfully.
- This confirms unit CI for the opt-in worker entrypoint; it does not prove a scheduled worker deployment or live Supabase Storage operation.
- PR remains open/draft/unmerged. No Render Cron Job, production setting, migration, or live data change.

## Owner-admin exhausted audio cleanup controls — PR #154 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/154
- Branch: `feat/audio-cleanup-operator-controls-2026-12-05`.
- Head SHA: `ce86384be4fb966ba0eac589c3271c1bea4cff5d`.
- Open, draft, unmerged; stacked on PR #153.
- Adds GET `/admin/audio-cleanup/exhausted` using existing `require_admin`; response is deliberately sanitized and excludes prompts, object paths, provider payloads and credentials.
- Adds POST `/admin/audio-cleanup/{job_id}/retry`; only the configured studio owner can reach it.
- Migration 0024 adds a service_role-only SECURITY DEFINER RPC. It requeues only still-required, exhausted music/speech cleanup jobs; resets retry count and makes next retry due; refuses if a live worker lease exists.
- The database requeue and append-only admin audit record are in the same transaction. If audit insertion fails, the state change rolls back.
- Added unit tests plus a real PostgREST contract test intended for disposable PostgreSQL 17. It checks requeue state, audit record, and refusal while a live lease exists.
- At time of this register update, CI for PR #154 has not yet appeared; no PASS is claimed.
- Migration 0024 has not been applied to any live database. No production Supabase, Render, Mirror, or production data changes.


## CI разбор PR #154 и исправления тестового изолятора — 2026-12-05

- Первоначальный backend unit run `47514286480` / run #1032 — **FAIL**, причина установлена по job log: `test_audio_cleanup_admin_postgrest.py` импортировал `psycopg` при discovery, хотя эта библиотека устанавливается только в отдельном PostgreSQL integration workflow. При этом сами пять unit-тестов operator service прошли.
- Исправление commit `f964db49aa87565dc43f8f96a6b2fb699712c943`: отложен импорт `psycopg` до запуска интеграционного сценария.
- Дополнительная проверка выявила второй риск test discovery: интеграционный модуль читал `POSTGREST_URL` и `DATABASE_URL` на уровне импорта, хотя в backend unit job эти переменные не заданы. Исправление commit `2a1a29a17139d3d52c17fabe3abceee415dd39ff`: чтение env перенесено внутрь `main()`, URL передаётся явно.
- PR #154 latest HEAD на момент записи: `2a1a29a17139d3d52c17fabe3abceee415dd39ff`.
- Отдельный PostgreSQL 17 + PostgREST integration run `47514286345` / run #13 — **PASS** на disposable CI DB: применены migrations 0020, 0023 и 0024; прошли lease integration (два конкурирующих worker), operator requeue, atomic audit insert и отказ при активном lease.
- Важно: PASS относится к integration workflow, выполненному до последних двух test-discovery-only правок; backend unit workflow для latest HEAD после исправлений ещё не подтвердил PASS. Не считать PR #154 полностью зелёным до повторного unit CI.
- Live Supabase / Render / Mirror не затронуты; миграция 0024 остаётся только в PR.


## Финальная проверка PR #154 после test-isolation fixes — 2026-12-05

- Latest PR #154 head SHA: `6d230fa5d40fe9eb499b5f37afe0e1c44cd15e6e`.
- Backend unit run `47514520200` / run #1035 — **PASS**.
- PostgreSQL 17 + PostgREST integration run `47514520199` / run #16 — **PASS**.
- В integration job прошли миграции 0020/0023/0024, два-worker lease contention, token-fenced finalization, audited manual retry и отказ при активной lease.
- Исправлен второй тестовый дефект: все чтения `DATABASE_URL` перенесены в `main()` и используют локальную переменную. Это устраняет NameError при интеграционном запуске.
- PR #154 остаётся draft/open/unmerged; миграция 0024 не применялась к live Supabase. CI подтверждает только disposable PostgreSQL/PostgREST и unit tests.

## Аудит Gemini TTS contract — выявлено несовпадение — PR #155 — 2026-12-05

- Официальная актуальная документация Gemini 3.8 TTS описывает REST через `POST /v1beta/interactions`, `input[].content[].annotations[{type: speech_metadata}]`, `response_format: {type: audio}`, `generation_config.speech_config: [{voice}]`; raw REST audio находится в `steps[].content[]` как блок `type=audio`.
- Старый PWA Studio adapter использовал `models/{model}:generateContent`, `speechMetadata` в text part и парсил `candidates[].content[].parts[].inlineData`. Моки старого формата скрывали несовместимость с актуальным TTS REST контрактом.
- Подготовлен PR #155: https://github.com/Lina1209/pwa-studio-creative-ai/pull/155
- Branch: `fix/gemini-tts-interactions-contract-2026-12-05`.
- Head SHA: `7ecd494ef6b92ef5422c036a91256c143eb61159`.
- Изменён speech provider на Interactions API; добавлено извлечение WAV из raw REST `steps` и защитный fallback `output_audio`; transcript остаётся verbatim, style отправляется как annotation; модель автоматически определяет язык по документации.
- Тесты полностью mock-based: никакие реальные Gemini запросы и расходы не выполнялись.
- PR #155 открыт, draft, unmerged; backend unit run #1036 запущен, результат ожидается.
- Официальная документация также подтверждает русский среди поддерживаемых языков Gemini 3.8 TTS и автоматическое определение языка.
- Реальный provider sandbox smoke test пока не запускался: он может создать платные запросы. Для следующего этапа сначала закрыть mocked contract CI и подготовить отдельный ограниченный opt-in сценарий с явным бюджетным лимитом/подтверждением.

### Обновлённые зависимости по генераторам

- Image: Gemini 3.1 Flash Image через GenerateContent; текущая цена-котировка в коде $0.067 (1K) / $0.101 (2K) совпадает с текущей официальной таблицей Standard paid tier.
- Music: Lyria 3.5 через Interactions; $0.08/full song и Lyria 3 Clip Preview $0.04/30s совпадают с официальной таблицей.
- Video: модель `gemini-omni-1.1-flash` с 3 декабря 2026 автоматически маршрутизируется Google на Omni 1.2 Flash. Текущая оценка ~$0.10136/сек основана на $17.50/1M video tokens × 5,792 tokens/sec, что даёт около $0.10/сек. Нужна отдельная проверка delivery URI/inline: официальная документация рекомендует URI для файлов >4 MB.
- Speech: Gemini 3.8 Flash TTS $0.50 input text + $9 audio per 1M tokens до 31.12.2026; с 01.01.2027 тариф меняется на $1/$18. Текущий estimator имеет дату окончания 31.12.2026, поэтому тариф должен быть обновлён до запуска 2027 года.
- Actual provider cost остаётся отдельным незакрытым блоком: не записывать estimate как actual; требуется надёжное извлечение фактических usage/billing данных там, где API их отдаёт, и reconciliation с Google billing для per-request тарифицируемых Lyria операций.



## Gemini TTS contract PR #155 — CI result

- PR #155 head SHA `7ecd494ef6b92ef5422c036a91256c143eb61159`.
- Backend unit run `47514635420` / run #1036 — **PASS**.
- This validates mocked Interactions API request/response handling only. No live Gemini call or charge.
- PR #155 remains draft/open/unmerged.

## Gemini Omni 1.2 pricing correction — PR #156 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/156
- Branch: `fix/gemini-omni-1-2-pricing-2026-12-05`.
- Head SHA: `8e0e46c6091221cfa680d1e045ab2e156b7a42c0`.
- Open, draft, unmerged; stacked on PR #155.
- Official Google pricing documentation confirms that since 03.12.2026, requests to `gemini-omni-1.1-flash` route automatically to Omni 1.2 and use 1.2 billing. Omni 1.2 Standard output is $12/1M video tokens; at 5,792 tokens/sec this is $0.069504/sec for 720p.
- Previous implementation still used $17.50/1M (~$0.10136/sec) from Omni 1.1, overstating estimated and computed actual provider cost by roughly 46%.
- Updated default model to `gemini-omni-1.2-flash`, estimator and usage-derived actual-cost calculation to $12/1M, review date to 03.12.2026, and notice text.
- Actual cost remains null when provider token usage is absent/invalid; estimator is never copied into actual.
- Tests updated: 5 sec quote $0.34752, 10 sec quote $0.69504; one second usage (5,792 tokens) computes $0.069504; missing/invalid usage leaves actual cost unset.
- No live provider calls or charges. No Render, production Supabase, Mirror or production data changes.
- CI for latest PR #156 head is pending/not yet confirmed at register time.



### PR #156 CI diagnosis and fix

- First backend unit run `47514746436` / run #1037 — **FAIL** due a test-file syntax error: three assertions were written with literal escaped newline characters on one line. The other 83 discovered tests passed before the loader reported the malformed module.
- Corrected `backend/tests/test_video_service.py` in commit `5c20606da9f3c9417b1036b7330dccd830b7445a`; verified the affected source lines are now separate Python statements.
- PR #156 latest HEAD: `5c20606da9f3c9417b1036b7330dccd830b7445a`.
- CI for this corrected HEAD is pending/not yet confirmed. Do not mark PR #156 green until the rerun completes.


## Обновление CI PR #156 и #157 — 2026-12-05

### PR #156 — Omni 1.2 pricing

- Исправлены оба дефекта literal newline, выявленные последовательными unit CI.
- Latest head: `6b5b542f280f12780cd0460ddcebd3ef5e346276`.
- Backend unit run `47515537558` / check `145660131793` — **PASS**.
- Проверены 83 unit tests на предыдущем неудачном run; на corrected HEAD весь backend unit suite завершился успешно.
- PR #156 draft/open/unmerged; изменения остаются в отдельной ветке.

### PR #157 — TTS тарифная сетка с 01.01.2027

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/157
- Branch: `fix/gemini-tts-2027-pricing-schedule-2026-12-05`.
- Head SHA: `42c0ecff14a095cbadf1635decc3c6c1b56e214a`.
- В официальном тарифе Google Standard paid tier с 01.01.2027:
  - Gemini 3.8 Flash TTS: input $1 / audio $18 за 1M tokens (до 31.12.2026 — $0.50 / $9).
  - Gemini 3.8 Flash-Lite TTS: input $1 / audio $12 за 1M tokens (до 31.12.2026 — $0.50 / $6).
- Вместо жёсткого отключения котировок после 31.12.2026 добавлена effective-date schedule; тариф переключается автоматически по UTC-дате.
- Quote hash теперь включает действующие ставки и срок, чтобы старую котировку нельзя было переиспользовать после смены цены.
- В ответе quote отражаются effective date, expiry и реально применённые ставки; если тариф на дату неизвестен — fail closed.
- Добавлены deterministic tests для 31.12.2026 / 01.01.2027 и Flash-Lite.
- CI check `145660463053` был queued на момент записи; итог пока не подтверждён.
- Нет реальных Gemini вызовов, списаний, миграций, production/Supabase/Render/Mirror действий.

### PR #157 — CI result

- PR #157 head SHA `42c0ecff14a095cbadf1635decc3c6c1b56e214a`.
- Backend unit run `47515643109` / check `145660463053` — **PASS**.
- This validates deterministic pricing schedule tests only; no paid provider calls.
- PR #157 remains draft/open/unmerged and stacked on PR #156.

## Omni 1.2 full provider-cost accounting — PR #158 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/158
- Branch: `fix/gemini-omni-full-usage-cost-2026-12-05`.
- Head SHA: `5026dd810eb22053f0b43f614576535941a1d8e3`.
- Audit finding: PR #156 corrected the video output rate, but the actual-cost helper still counted only video output tokens. Published Omni 1.2 Standard rates also charge input/tool-use tokens at $1.50/1M and text/reasoning output at $9/1M; video output is $12/1M.
- New helper calculates:
  - input + tool-use tokens × $1.50/1M;
  - video output tokens × $12/1M;
  - text output + thought tokens × $9/1M.
- It requires a complete non-negative Interactions usage record and explicit video modality; otherwise `actual_cost_usd` stays unset.
- Quote now includes estimated prompt input tokens and reference-image input tokens; notice says reasoning tokens and final invoice can alter the amount.
- Tests cover all billing components and fail-closed behavior for missing/invalid usage.
- PR #158 draft/open/unmerged; CI pending at register time.
- No live Gemini calls, billing, production database, Render, Supabase or Mirror changes.

### Provider cost audit — image, music and speech

- Image: Standard Gemini 3.1 Flash Image 1K/2K prices in code ($0.067/$0.101) match Google pricing. GenerateContent's current Gemini API usage metadata may not expose the same billing usage fields as Vertex; do not populate `actual_cost_usd` from estimates or from unverified fields. Current adapter does not preserve provider usage.
- Music: Lyria 3.5 ($0.08/full song) and Lyria 3 Clip Preview ($0.04/30s) match Google's per-request Standard paid-tier pricing. Adapter currently extracts audio/lyrics but does not persist a provider billing receipt; keep actual cost unset until a reliable provider usage/billing record exists.
- Speech: Interactions adapter currently returns audio/model only and discards usage. Next audit should preserve `usage.total_input_tokens`, `total_output_tokens`, `total_thought_tokens`, and modality data when present, then compute only with a verified rate schedule; no estimate-to-actual copying.
- Video: PR #158 corrects the known omission of Omni 1.2 input/tool and text/thought components. Actual remains unset when usage is incomplete.



### PR #158 — Omni 1.2 full-cost accounting CI result

- PR #158 head SHA `5026dd810eb22053f0b43f614576535941a1d8e3`.
- Backend unit run `47515814024` / check `145660988883` — **PASS**.
- The complete usage calculation and fail-closed incomplete-usage tests passed.
- PR #158 remains draft/open/unmerged.

## Gemini TTS actual usage accounting — PR #159 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/159
- Branch: `feat/gemini-tts-usage-cost-accounting-2026-12-05`.
- Head SHA: `3338594d38eb078d95b75a4a7c21c4a17c65cd12`.
- Speech provider now retains Interactions usage internally alongside generated WAV bytes.
- Actual cost is calculated only if usage includes non-negative `total_input_tokens`, `total_tool_use_tokens`, `total_output_tokens`, `total_thought_tokens` and explicit audio output modality.
- It requires `total_output_tokens == audio_tokens` and zero thought tokens; unusual/incomplete usage leaves `actual_cost_usd` unset.
- The exact quote-time rate is used (so the 2027 rate transition cannot change the rate after the quote was accepted).
- Actual cost is persisted immediately after provider response, before upload, so later Storage failures do not lose billable usage evidence.
- Tests cover usage preservation, exact rate calculation and fail-closed cases.
- CI check `145661360717` was queued at register time; result pending.
- No live provider calls, charges, production DB, Render, Supabase, Mirror or user data changes.



### PR #159 — TTS usage accounting CI result

- PR #159 head SHA `3338594d38eb078d95b75a4a7c21c4a17c65cd12`.
- Backend unit run `47515933936` / check `145661360717` — **PASS**.
- This validates mocked usage extraction, TTS rate calculation and fail-closed cases; no live TTS request was made.
- PR #159 remains draft/open/unmerged.

## Gemini image actual usage accounting — PR #160 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/160
- Branch: `feat/gemini-image-usage-cost-accounting-2026-12-05`.
- Head SHA: `4bd607ed127fe64db23f165fe40bf07f698c932d`.
- Provider now retains optional `usageMetadata`; service calculates actual cost only when complete token data and exact expected single-image output tokens are present.
- Rates used: input $0.50/1M, text/reasoning output $3/1M, image output $60/1M.
- 1K/2K output image tokens must be exactly 1120/1680; unexpected, incomplete or malformed usage leaves actual cost unset.
- Actual cost is saved before Storage upload, so failed Storage does not erase provider billing evidence.
- CI check `145661692994` was queued at register time; result pending.
- No live Gemini calls, charges, production DB, Render, Supabase, Mirror or user data changes.



### PR #160 CI diagnosis and correction

- Initial backend unit run `47516038505` / check `145661692994` — **FAIL** in `test_uses_supported_generate_content_endpoint`: the new test asserted preserved usage metadata, but that mock response fixture did not include `usageMetadata`. The implementation returned `usage=None` as designed.
- Corrected the endpoint mock to include a representative Google `usageMetadata` payload in commit `f836ea7a4f68c21c838c72ceaa2d5ba6b57d749a`.
- PR #160 latest head is now `f836ea7a4f68c21c838c72ceaa2d5ba6b57d749a`; rerun CI pending.
- This is a test-fixture correction, not a provider implementation failure.

## Lyria fixed per-success cost — PR #161 — 2026-12-05

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/161
- Branch: `feat/lyria-success-cost-accounting-2026-12-05`.
- Head SHA: `b798a85177bc79e45ba3f7c44af91c56526e2855`.
- After a valid MP3 is returned, the published fixed per-success Lyria price ($0.08 full song / $0.04 30-second clip) is recorded as `actual_cost_usd` before Storage upload.
- The same value is written to the job, media metadata and response; media metadata records the cost basis as the published successful-request rate.
- This is the provider list-price amount for a successful generation, not a claim that the downstream invoice/credits/tax ledger has been reconciled.
- Added roundtrip assertions that the fixed cost is persisted and survives media-registration failure.
- CI check `145661906647` was queued at register time; result pending.
- No real Lyria calls or charges; no production DB, Render, Supabase, Mirror or user data changes.



### PR #161 stacked CI correction

- First PR #161 backend unit run `47516111311` / check `145661906647` — **FAIL** because PR #161 inherited the earlier PR #160 test fixture without `usageMetadata`; the test asserted metadata on a mock that did not provide it.
- Applied the same fixture correction directly to PR #161 branch in commit `a077af338159341463ee7c4bc9929d540677cbec`.
- Latest PR #161 head now `a077af338159341463ee7c4bc9929d540677cbec`; backend unit run `47516187991` / run #1046 is in progress.
- PR #160 corrected-head unit run `47516146068` is also in progress.



### PR #160 — corrected image actual-cost tests passed

- Latest head SHA: `f836ea7a4f68c21c838c72ceaa2d5ba6b57d749a`.
- Backend unit run `47516146068` / check `145662013335` — **PASS**.
- The image usage metadata preservation and actual-cost tests now pass on the corrected fixture.
- PR #160 remains draft/open/unmerged.



### PR #161 — Lyria fixed per-success cost CI result

- Latest head SHA: `a077af338159341463ee7c4bc9929d540677cbec`.
- Backend unit run `47516187991` / check `145662145313` — **PASS**.
- Includes the inherited image usage fixture correction and Lyria storage roundtrip assertions.
- PR #161 remains draft/open/unmerged; no provider calls or charges were made.



## Расширение фактического учёта расходов генераторов — PR #158–161 — 2026-12-05

### PR #158 — полный расчёт Omni 1.2
- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/158
- Latest head: `93c82ac7de76d18b72a73400a3ccc7fe7587d133`.
- Backend unit run `47516505191` — **PASS**.
- Actual cost учитывает input + tool-use input по $1.50/M, text + thought output по $9/M и video output по $12/M.
- Неполный или противоречивый usage оставляет actual cost null; estimate не копируется в actual.
- Quote дополнен оценкой prompt input и reference image input. Это оценка, окончательная сумма — provider usage / invoice.
- Важное уточнение по официальному Interactions usage примеру: поле `total_tool_use_tokens` может отсутствовать, когда tools не использовались. В PR #158 это теперь трактуется как 0, а не как неполная статистика. Добавлен тест на точную форму официального примера.
- Источник тарифов: Google Cloud Omni pricing: input $1.50/M, text output $9/M, 720p video output $12/M; 5,792 video tokens/sec. Это подтверждает $0.069504/sec только для video-output компонента, без входа и reasoning.

### PR #159 — фактическая стоимость TTS
- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/159
- Latest head: `ee59abf4a56a651fac305294672a3496a3f5912b`.
- Переносит usage из Gemini Interactions provider в speech service; actual cost рассчитывается по фактически применённым ставкам текущей quote, а не по оценке.
- Принимает документированный usage без необязательного `total_tool_use_tokens` (отсутствие = 0), при неизвестных/неполных полях оставляет actual null.
- Если модель сообщает неожиданные thought/non-audio output tokens, расчёт fail-closed.
- Предыдущий run `47516482883` завершился **FAIL** на тесте fixture с неверным ожидаемым числом Omni usage. Исправлено: helper и тест теперь учитывают optional tool-use field и проверяют официальную форму payload.
- Новый backend run `47516591595` queued/in progress на момент записи; результат ещё не подтверждён.

### PR #160 — фактическая стоимость image
- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/160
- Head: `f836ea7a4f68c21c838c72ceaa2d5ba6b57d749a`.
- Backend unit run `47516146068` — **PASS**.
- Переносит `usageMetadata` из provider; actual cost учитывает prompt/tool input, текстовое/thought output и фактические IMAGE output tokens по Standard тарифу.
- Требует совпадения image token count с выбранным размером 1K/2K; при неполных/неожиданных данных actual остаётся null.
- Фиксированный image output component сверяется с опубликованными ценами $0.067 (1K) / $0.101 (2K); additional input/response usage учитывается отдельно.

### PR #161 — фиксированная цена Lyria после успешного provider generation
- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/161
- Head: `a077af338159341463ee7c4bc9929d540677cbec`.
- Backend unit run `47516187991` — **PASS**.
- Lyria 3.5 Full Song — $0.08 за успешный запрос; Lyria 3 Clip Preview — $0.04 за успешный запрос. Actual cost записывается только после provider success + проверки MP3, но до Storage upload, чтобы не потерять факт тарифицируемой генерации при последующей ошибке хранилища.
- Тест подтверждает успешный roundtrip и сохранение actual cost; при ошибке регистрации asset cost остаётся зафиксированным, поскольку provider generation уже была успешной.
- Тарифы подтверждены официальной страницей Gemini API pricing.

### Общие ограничения по PR #158–161
- Все PR draft/open/unmerged; никаких live Gemini/Lyria вызовов и списаний не выполнялось.
- Backend unit CI — mocked; не является доказательством реального provider billing или live storage.
- Никакие production Render, Supabase или Mirror настройки/данные не менялись.
- Actual cost остаётся provider usage / published per-successful-request evidence, не estimate.


### Последующие проверки usage payload и video cost fields

- PR #159 corrected-head backend unit run `47516591595` — **PASS**. Он проверяет TTS actual-cost helper с documented Interactions usage без необязательного `total_tool_use_tokens`.
- PR #158 после добавления того же compatibility test и отдельного теста completed status пока проходит новый backend run `47516686971` (queued/in progress на момент записи).
- В PR #158 дополнительно исправлена семантика API-ответа video status: поля `estimated_cost_usd` и `actual_cost_usd` теперь всегда разделены. Ранее при наличии actual cost endpoint ошибочно подставлял его в поле estimated cost; теперь estimate остаётся estimate, actual — actual. Аналогично исправлены metadata media asset.
- Добавлен unit test, подтверждающий раздельную выдачу estimate/actual при повторном чтении завершённого видео.
- Тарифная модель Omni 1.2 подтверждена официальной таблицей Google Cloud: input $1.50/M, text/reasoning output $9/M, video output $12/M; 720p — 5,792 video tokens/sec. Источник: `https://cloud.google.com/model-garden/pricing`.
- Официальный Interactions video example показывает usage без `total_tool_use_tokens`; поэтому поле optional, default 0 only when absent; malformed values still fail closed.


## Обновление: тарифы и фактическая стоимость провайдера — 2026-12-05

### PR #157 — Gemini TTS тарифы с 01.01.2027

- Head `42c0ecff14a095cbadf1635decc3c6c1b56e214a`.
- Backend unit CI run `47515643109` — **PASS**.
- Официальная таблица Google подтверждает:
  - Flash TTS: $0.50 input / $9 audio за 1M до 31.12.2026; $1 / $18 с 01.01.2027.
  - Flash-Lite TTS: $0.50 / $6 до 31.12.2026; $1 / $12 с 01.01.2027.
- Источник: https://aistudio.google.com/docs/pricing
- Автоматический UTC effective-date switch и quote hash включают текущие ставки/срок действия. PR open/draft/unmerged.

### PR #158 — полная стоимость Gemini Omni 1.2

- Head `c8f32737cd87d85ec21d209fb4fe49caa0d9f94c`.
- Первоначальный CI run `47516686971` failed из-за некорректного тестового owner-scoped object path, не из-за расчёта. Fixture исправлен на путь с фактическим owner UUID.
- Повторный Backend unit CI run `47516783456` — **PASS**.
- Фактическая стоимость теперь учитывает input + tool-use input по $1.50/M, текстовый output + thought по $9/M и video output по $12/M.
- Если обязательные usage поля отсутствуют/некорректны или видео-токены не согласуются с total output, actual cost остаётся null. Не подменяется estimate.
- Официальная тарификация Omni 1.2 Standard подтверждена в Google AI Studio pricing; 5,792 video tokens/sec при 720p.
- PR open/draft/unmerged.

### PR #159 — Gemini TTS usage accounting

- Head на момент проверки `ee59abf4a56a651fac305294672a3496a3f5912b`.
- Backend unit CI run `47516591595` — **PASS**.
- Provider adapter возвращает usage metadata; расчёт actual cost использует применённые ставки, учитывает input + tool-use + audio output и оставляет actual null при неполных/неоднозначных данных.
- PR open/draft/unmerged.

### PR #160 — Gemini image usage accounting

- Head `f836ea7a4f68c21c838c72ceaa2d5ba6b57d749a`.
- Backend unit CI run `47516146068` — **PASS**.
- Сохраняется provider usage metadata; cost учитывает input, text/thought output и IMAGE output tokens при проверенном разрешении 1K/2K. Неполные или несогласованные usage данные не дают actual cost.
- PR open/draft/unmerged.

### PR #161 — Lyria fixed successful-generation cost

- Head `a077af338159341463ee7c4bc9929d540677cbec`.
- Backend unit CI run `47516187991` — **PASS**.
- Успешный ответ Lyria фиксирует published per-successful-request amount ($0.08 для текущей модели/конфигурации), включая ситуацию, когда Storage/metadata позже завершаются ошибкой.
- PR open/draft/unmerged.

### PR #162 — устойчивость записи actual provider cost при временном сбое PostgREST

- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/162
- Branch: `fix/provider-cost-persistence-failures-2026-12-05`.
- Head `67da1709f8410b636ba3994ae803470dab239a03`.
- Ранний PATCH фактической стоимости теперь best-effort и не должен прерывать сохранение уже сгенерированного медиа.
- Терминальные success/failure PATCH повторяют запись actual cost; для TTS/Lyria после cleanup есть дополнительная попытка.
- Добавлены регрессионные тесты на временный сбой записи actual cost для TTS, image и Lyria.
- Backend unit run `47517016848` был in progress на момент записи. Не считать PASS до завершения.
- Нет реальных provider вызовов/списаний, production Supabase/Render/Mirror действий.

### Проверка официальных контрактов Google

- Gemini Interactions usage schema содержит modality-specific output token counts, total input/output, thought tokens и optional tool-use tokens; tool-use поле может быть опущено, поэтому код принимает omission как 0, но не принимает malformed values.
- Omni 1.2 Standard: input $1.50/M, text output $9/M, video output $12/M; 5,792 tokens/sec для 720p.
- Gemini 3.1 Flash Image Standard: input $0.50/M, text/thought output $3/M, image output $60/M; 1K = 1,120 image tokens, 2K = 1,680.
- Sources: https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/models/interactions-api ; https://aistudio.google.com/docs/pricing



### PR #162 — CI failure analysis and correction

- First run `47517016848` failed in the new TTS regression test.
- Root cause found: the Interactions schema marks `total_tool_use_tokens` optional, but the TTS helper still required it. The mocked documented payload omitted the field, so actual cost remained null and the test incorrectly treated the terminal success PATCH as the early telemetry write.
- Fixed the TTS parser to treat an omitted optional tool-use field as zero while still rejecting malformed/negative values.
- Corrected head: `8fdb1b4f06ff3a7080cc8cf8e175181366ac5603`.
- New backend CI run `47517095830` queued at update time; do not claim PASS until completed.
- This also closes a real accounting gap: documented Interactions responses without a tool-use count can now produce evidence-based TTS actual cost.



### PR #162 — follow-up hardening

- Further audit found TTS's usage helper still required optional `total_tool_use_tokens`; corrected it to default omission to zero. This matches the Interactions schema.
- Lyria charge assignment moved immediately after a successful provider response and before local MP3 validation. A provider-success response with invalid media still carries the fixed provider request charge into the failure-path accounting attempt.
- Added regression assertion for invalid MP3 response retaining the provider charge while avoiding Storage upload.
- Latest head: `925170ebf9bcd244b8e184bd48faac57c0f7a606`.
- New Backend CI run `47517153625` queued; result pending.


- PR #162 also now hardens the Omni 1.2 completion path: a transient actual-cost PATCH failure no longer causes a completed paid video to be discarded. The terminal success/failure update retains the known cost. Added an end-to-end mocked video completion regression test.
- Lyria actual charge is assigned immediately after provider success, before MP3 validation; the failure path retains the amount even if returned media is invalid.
- Latest PR #162 head: `8657a69bb1f395ae959429529c13849418757680`.
- Latest Backend CI run `47517217235` queued at register update time; pending.


### PR #162 — video usage optional-field correction

- Run `47517217235` failed in the new video regression test because the Omni usage helper still required `total_tool_use_tokens`, although Interactions marks it optional.
- Fixed video usage parsing: omitted tool-use tokens now default to zero; malformed or negative values still fail closed.
- Latest PR #162 head: `a049105b1e8e18dc4518416a2ac58cc1a8f936d3`.
- CI for this latest head not yet reported by GitHub at register update time.



- Additional video audit: compute provider usage before extracting/validating MP4. A completed paid interaction can have billable usage even if its returned media payload is malformed. Failure-path PATCH now retains that known actual cost.
- Added regression test for completed Omni interaction with usage metadata but failed media extraction.
- Latest PR #162 head: `29efe81ca8ff3622980e7b763e9598387ad738e4`.
- Latest Backend CI run `47517378429` queued; pending.


### PR #162 — estimate/actual separation audit

- Further review caught a response/metadata mapping defect in video completion: actual cost had been copied into the field named estimated cost.
- Fixed both API response and media_assets metadata so estimate remains the original job estimate and actual cost is stored independently.
- Regression test now asserts both values remain distinct in the completion response and saved media metadata.
- Latest head: `1cd3c787fe5c56abfc5eb5cbbfafb1834d9484da`.
- Backend CI run `47517454402` queued; pending.


- Final pass over all video cost fields found the same estimate/actual mix-up in the already-completed polling response. Fixed it to return estimated_cost_usd and actual_cost_usd independently; added a regression test for later status polls.
- Latest PR #162 head: `75aa0abce99f4269fd8cd3fb23443e19ac4e2f21`.
- CI run for this head pending.


### PR #162 — latest CI result

- Latest head `75aa0abce99f4269fd8cd3fb23443e19ac4e2f21`.
- Backend unit run `47517521826` — **PASS**.
- Regression coverage includes transient REST cost-write failures for TTS/image/Lyria/video, malformed video extraction preserving usage-based cost, Lyria invalid MP3 retaining the per-request charge, and separate estimate/actual values on initial completion and later video polling.
- PR #162 remains open/draft/unmerged. No production deployment or real provider call/charge.



## Quota admission hold TTL hardening — PR #163 — 2026-12-05

- Read-only route-to-quota trace on PR #149's cumulative branch confirmed all four modality services use the shared `create_job_with_quota` path and pass their quote IDs into atomic quote-claim handling.
- The atomic reservation migration previously set reservation expiry to the entire rolling quota window (`p_window_seconds`, up to 24 hours). If best-effort release failed, a stale, unattached reservation could continue consuming a quota slot for that whole period even after the request had ended.
- PR #163 adds migration 0025: reservation holds now expire after five minutes, while persisted generation jobs continue to be counted over the requested rolling quota window. This bounds stale false-denial without weakening concurrency admission during job creation.
- Added disposable PostgreSQL integration assertion that a one-hour quota window still creates a hold of no more than five minutes.
- PR: https://github.com/Lina1209/pwa-studio-creative-ai/pull/163
- Branch: `fix/short-lived-quota-reservations-2026-12-05`.
- Head SHA at creation: `30f105f97083f41125820f327c28d94c36b2540d`.
- PR #163 is draft/open/unmerged and stacked on PR #149. CI run not yet visible at register update time; no PASS is claimed.
- Migration 0025 has not been applied to any live database. No live Supabase, Render, Mirror, provider calls, charges, merge or deployment.


## PR #166 — расширение защиты ambiguous submit и durable pre-submit intent — 2026-12-05

- Актуальная ветка: `fix/image-speech-ambiguous-submit-2026-12-05`; PR #166 stacked on PR #165 → #164 → provider-cost PR #162.
- Последний head SHA: `8b91a424e86f3ae7049c1c1bc40970c967ed68ef`.
- PR открыт, draft, unmerged; GitHub сообщает mergeable=true.
- CI Backend unit tests run #1077 (run ID `47529275433`) — **IN PROGRESS** при последней проверке; job `backend-tests` выполнял установку зависимостей. PASS пока не подтверждён.

### Новые изменения, подтверждённые исходным кодом

1. Добавлен общий helper `backend/app/services/provider_submission.py`.
2. Все четыре direct modality services — video, image, speech и music — теперь перед внешним provider POST вызывают helper, который сохраняет в `generation_jobs.settings`:
   - `submission_state=submitting`;
   - `submission_started_at`;
   - `reconciliation_required=true`.
3. PATCH ограничен конкретным `job_id`, `owner_id` и текущим `status=processing`; используется `Prefer: return=representation`, чтобы подтвердить, что строка действительно обновлена.
4. Если pre-submit marker не удалось подтвердить (ошибка REST или пустой ответ), helper fail-closed и не разрешает вызывать provider. Это закрывает crash window до provider call: после сохранения marker падение процесса оставляет job с явным in-flight/reconciliation состоянием.
5. Для image/speech добавлены adapter-level mocked tests: 4xx definitive rejection; 5xx, timeout, malformed JSON и 2xx без пригодного media — uncertain.
6. Добавлены helper tests: marker persisted, отсутствие строки/ошибка записи блокирует дальнейший путь, отсутствующий job ID запрещает отправку.
7. Существующие service-level uncertain tests остаются; provider calls не выполняются реально.

### Границы и остаток

- Новый marker не является provider idempotency key и не доказывает, что провайдер принял запрос. Он фиксирует только то, что приложение собиралось отправить запрос.
- Если процесс падает после marker, но до отправки, job всё равно требует operator reconciliation; автоматический retry запрещён до выяснения фактов.
- Для image/speech/music нет подтверждённого provider lookup ID; Lyria stateless request не имеет recoverable interaction ID. Video recovery возможен только если interaction ID успел сохраниться.
- Owner-only reconciliation UI/queue, stale-submitting scanner, automatic provider log matching и safe operator resolution ещё не реализованы.
- CI для последнего head ожидает результата; никаких PASS не заявляется.
- Production Supabase/Render, отдельный Mirror, migrations, paid provider calls, merge и deployment не затрагивались.

### Межблочное влияние

- Блок 4 — все четыре generator paths получают durable pre-submit marker и fail-closed guard.
- Блок 5 — speech/music платные submit теперь не должны уходить без persisted marker.
- Блок 8 — unknown/submitting job сохраняет quota/job hold; provider actual cost остаётся null без evidence.
- Блок 9 — появляется единый helper для owner/job-scoped state transition; production schema migration не требуется, так как marker хранится в уже используемом JSON settings поле (runtime schema compatibility всё ещё должна быть проверена в isolated integration).

### Следующие действия

1. Дождаться CI #1077 и проверить результат/логи.
2. Добавить failure-injection tests на каждом modality service: marker write fails → provider mock не вызван; marker write succeeds → provider вызывается ровно один раз.
3. Проверить owner-only reconciliation query и отображение `submitting` отдельно от `unknown`.
4. Добавить bounded stale-submitting reconciliation process; никаких автоматических повторных provider calls.
5. После CI проверить, что terminal success не остаётся в активном reconciliation backlog, а failed-before-submit корректно освобождает/фиксирует quota reservation.


### PR #166 — CI result update

- На head `8b91a424e86f3ae7049c1c1bc40970c967ed68ef` Backend unit tests run #1077 (run ID `47529275433`) завершился **PASS**.
- Job `backend-tests`: completed/success; checkout, Python setup, dependency install и весь backend unit test step — success.
- Это подтверждает backend unit suite на текущем head; не заменяет isolated PostgreSQL integration, provider live round-trip или production verification.
- PR #166 остаётся open/draft/unmerged. Production/Mirror не менялись.


## Сверка provider submission и owner cabinet — 2026-12-05

### PR #166 — durable pre-submit intent для image/speech
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/166
- Branch: `fix/image-speech-ambiguous-submit-2026-12-05`
- Head SHA: `8b91a424e86f3ae7049c1c1bc40970c967ed68ef`
- Backend unit run #1077 / `47529275433` — PASS.
- Добавляет durable `submission_state=submitting` marker до provider POST; если marker нельзя подтвердить, запрос провайдеру не отправляется.
- Timeout/transport/5xx/malformed response и unusable 2xx трактуются как uncertain; не запускается автоматический повтор, job сохраняется для reconciliation, actual cost остаётся null.
- Не гарантирует provider idempotency и не доказывает принятие запроса. Crash после marker до POST тоже оставляет задание на ручную сверку.

### PR #165 — Lyria stateless/ambiguous submit
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/165
- Branch: `fix/lyria-stateless-ambiguous-submit-2026-12-05`
- Head SHA: `3a5ce5ea08064461822265209d585e224f681fc5`
- Backend unit run #1070 / `47527606943` — PASS.
- Lyria Interactions API отправляется с `store=false`; stateless Lyria 3 Clip/Pro не имеет durable interaction id. Unknown outcome сохраняется без blind retry; ручная сверка требует provider billing/log/support evidence.

### PR #164 — ambiguous video submit
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/164
- Branch: `fix/video-ambiguous-submit-reconciliation-2026-12-05`
- Head SHA: `18f0c60e2cde0237e6ec37ca1c91525a384c8f19`
- Backend unit run #1069 — PASS; PostgreSQL integration для этого PR не подтверждён.
- Unknown submit не превращается в обычный failed/refundable job; provider interaction id отсутствует в случаях потерянного/неполного ответа, автоматический повтор не выполняется.

### PR #167 — owner-only reconciliation API foundation
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/167
- Branch: `feat/owner-generation-reconciliation-2026-12-05`
- Latest verified head SHA: `43afd7415563ee27e44426e50413d9090543d06c`
- Backend unit run #1079 / `47530610198` — PASS.
- Endpoint: `GET /api/admin/generation-reconciliation`, protected by `require_admin`.
- Read-only bounded queue (limit max 100); safe allow-list excludes prompts, raw settings, object paths, provider payloads, credentials and raw provider `error_message`.
- Categories: `unknown_submit`, `submitting`, `succeeded_cost_unknown`, `needs_review`.
- Crucial semantic rule: local job status `succeeded` is not independent proof of provider acceptance or provider billing. The queue is an operator worklist, not provider reconciliation.
- Added route tests for owner 200 / non-owner 403 (latest CI pending).
- Added disposable PostgreSQL + PostgREST JSONB OR-filter fixture and dedicated workflow; execution pending because the new workflow file is not yet present on the PR base branch.
- No retry, refund, quota release, provider call, database mutation or migration.

### PR #168 — owner-facing reconciliation UI
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/168
- Branch: `feat/owner-generation-reconciliation-ui-2026-12-05`
- Latest verified head SHA after static cache-bust update: `0022cae5ac26162594fd2efa522175d7d4ec6310`; branch was created from the earlier PR #167 head and must be synchronized with latest PR #167 before merge.
- Stacked on PR #167; frontend branch is 4 commits ahead of PR #167 base and 0 behind at the last compare.
- Adds a section inside the existing owner account panel, displays safe job metadata and estimate/actual cost, unknown-cost state, timestamps and error code; refresh action is separate.
- Existing moderation list loading is isolated from reconciliation API failures.
- Cache-busting versions updated for `styles.css` and `app.js`.
- Files fetched back from branch and verified: `index.html`, `app.js`, `styles.css`.
- Frontend syntax check run #190 / `47530889050` — PASS; job `frontend-syntax`, JavaScript syntax step succeeded. Backend run #1079 belongs to PR #167, not PR #168.
- UI requires PR #167 endpoint to be merged and backend deployed before the queue can load. No merge/deploy has occurred.

### Provider reconciliation limits
- Google Cloud Interactions API has get/list only for stored interactions; available retention is 7 days. Requires a bounded candidate scan and exact API/credential surface verification.
- Lyria stateless mode has no stored interaction id.
- Image generation uses synchronous `models/{model}:generateContent`; no durable operation id identified.
- TTS synchronous Interactions path does not currently persist a returned interaction id.
- No universal provider idempotency or lookup contract has been established.
- Automatic worker/operator resolution, evidence attachment and audit resolution workflow remain unimplemented.

### Updated next actions
1. Validate PR #167 endpoint contract against a disposable PostgREST fixture, especially JSONB `or` filter semantics and owner authorization (no production database).
2. Review whether raw `error_message` is sufficiently sanitized before exposure; prefer error code or curated safe text.
3. Synchronize PR #168 with latest PR #167, then rerun frontend syntax/browser smoke tests in isolated CI or local test harness.
4. Once PR #167 is accepted/deployed with explicit approval, verify owner-only 200 and non-owner 403 plus empty/populated queue; do not use production until authorized.
5. Build evidence attachment and manual resolution workflow with audit trail; never infer provider acceptance from local job status.
6. Keep both PRs draft/open and do not deploy until full review and explicit user approval.

**Safety:** production Render, production Supabase and separate Mirror were not accessed or changed during this work. No provider calls, migrations, merges or deployments.


### PR #167 hardening follow-up — 2026-12-05
- Latest head SHA: `43afd7415563ee27e44426e50413d9090543d06c`.
- Owner queue no longer returns raw `error_message`; only curated `error_code` is retained for display.
- Added FastAPI route tests: non-owner receives 403; owner receives 200 and the queue service is invoked.
- Added disposable Postgres/PostgREST fixture with the exact JSONB OR expression used by the endpoint, including positive unknown-submit/cost-unknown rows and a negative ordinary failed row.
- Added dedicated GitHub Actions workflow. It is present in the PR branch, but GitHub does not execute a newly introduced pull_request workflow until that workflow exists on the PR base branch; integration result therefore remains pending.
- Latest unit CI has not yet been observed for the new route tests; prior run #1079 only validates the earlier head.



### PR #167 — CI failure investigation and corrections (2026-12-05)

- Latest CI on earlier head `43afd7415563ee27e44426e50413d9090543d06c` exposed two independent test-harness/code blockers; the earlier PASS run #1079 does **not** validate the later route-test additions.
- Backend unit run #1082 / `47531138320` — **FAIL**. Importing `app.main` raised `NameError: name 'job_id' is not defined` because three generation-job route decorators interpolated `{job_id}` inside an f-string at module import time. Corrected all three route paths to escaped FastAPI placeholders `{{job_id}}` in `backend/app/main.py`.
- PostgREST integration run #3 / `47531138313` — **FAIL** at readiness check. The workflow used HTTP GET / with `curl --fail`; PostgREST's root route did not provide the expected 2xx readiness response. The fixture step never ran, so its `CREATE ROLE anon` was never executed; the later PostgREST log messages about missing `anon` are downstream symptoms, not a separate production-schema issue.
- Corrected the integration workflow readiness step to wait for TCP listener availability on port 3000, then let the disposable fixture create `anon`, create the isolated table, grant SELECT, seed fixtures and reload the PostgREST schema.
- Fix commits: main.py route correction `b58747e21a2202ffb3615a8a763305ff24e5295c`; workflow readiness correction `401716c6fe46d19c70e9e679d6a79f21094d289e`. Latest PR #167 head after these commits: `401716c6fe46d19c70e9e679d6a79f21094d289e`.
- The two corrected workflows have not yet produced a verified rerun on the latest head. Status remains **pending revalidation**, not PASS.
- No production database, Supabase, Render, Mirror, paid provider, migration, merge or deployment was touched.



### PR #167 — повторная CI-проверка после исправлений (2026-12-05)

- На head `401716c6fe46d19c70e9e679d6a79f21094d289e` Backend unit run #1083 / `47532970631` — **PASS**. Исправление FastAPI route placeholders подтверждено тестовым набором.
- На том же head PostgREST integration run #4 / `47532970675` — **FAIL** только из-за отсутствующей зависимости `PyJWT` в шаге установки integration dependencies; fixture script завершился до подключения к PostgREST. Это не ошибка JSONB OR фильтра.
- Добавлена зависимость `PyJWT` в workflow. Fix commit: `cbdc3ac5ea677b22843241555c50e90821d4b4ac`.
- На head `cbdc3ac5ea677b22843241555c50e90821d4b4ac` PostgREST integration run #5 / `47533764986` — **PASS**: disposable PostgreSQL/PostgREST fixture создал таблицу и роли, а реальный PostgREST принял точный JSONB OR filter и вернул ожидаемые две строки без обычной failed-записи.
- Backend unit run #1084 / `47533764902` на том же head был **IN PROGRESS** при обновлении реестра; итоговый PASS пока не заявляется.
- Все проверки — только disposable CI containers; не подключались к live Supabase/Render/Mirror и не использовали реальные пользовательские данные или provider calls.

### PR #169 — синхронизированный owner reconciliation UI

- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/169
- Branch: `feat/owner-generation-reconciliation-ui-sync-2026-12-05`
- Base: latest PR #167 branch head `cbdc3ac5ea677b22843241555c50e90821d4b4ac`.
- Перенесены `index.html`, `app.js`, `styles.css` из UI PR #168; файлы повторно прочитаны из GitHub после записи.
- Удалён устаревший вывод `row.error_message`; интерфейс показывает только curated `error_code`, соответствующий safe API allow-list.
- PR #169 открыт как draft, unmerged; frontend CI/browser E2E ещё не подтверждены. GitHub первоначально вернул `mergeable=false` при создании; повторная проверка требуется после пересчёта GitHub.
- Исходный PR #168 оставлен открытым, не закрыт и не изменён.
- PR #169 не делает UI доступным в production: требуется отдельное review/merge/deploy backend API и затем изолированный browser/auth test.
- No merge, deployment, production DB changes, migrations or paid provider calls.



### PR #167 — окончательный результат CI на head cbdc3ac (2026-12-05)

- Backend unit run #1084 / `47533764902` — **PASS**.
- Disposable PostgREST integration run #5 / `47533764986` — **PASS**.
- Таким образом, оба обязательных backend-проверочных контура на head `cbdc3ac5ea677b22843241555c50e90821d4b4ac` зелёные: unit/route authorization tests и фактический PostgREST JSONB OR-filter integration.
- Это не production E2E, не provider billing reconciliation и не проверка развёрнутого endpoint. PR #167 остаётся отдельным draft/unmerged изменением.
- UI PR #169 сравнен с этим base: `ahead_by=3`, `behind_by=0`; UI ветка синхронизирована с актуальным API base. На её head отдельный frontend CI run пока не обнаружен.
- Реестр обновлён после завершения обоих CI runs; no merge/deploy or production changes.



### PR #169 — owner reconciliation UI CI (2026-12-05)

- Frontend syntax run #191 / `47533829675` — **PASS** on UI head `bcb3b0d24e25913a81ba717c7ad08ef6965a8c0e`.
- JavaScript syntax step completed successfully.
- UI branch compare against API base `cbdc3ac5ea677b22843241555c50e90821d4b4ac`: `ahead_by=3`, `behind_by=0`; no backend-base commits missing.
- PR #169 GitHub mergeability was recalculated to true in subsequent PR inspection. Still draft/open/unmerged; no browser E2E.
- The UI remains read-only; evidence submission and resolution controls are not implemented.

### PR #170 — evidence-backed manual reconciliation design

- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/170
- Branch: `docs/generation-reconciliation-evidence-resolution-design-2026-12-05`
- Head: `b5c0926c70626479b14263d78c088e5f1537fb45`
- Design-only draft PR; one Markdown document. No schema migration or runtime code.
- Defines append-only provider evidence, explicit resolution state machine, atomic job + audit-log transaction, owner-only API/UI contract, and disposable PostgreSQL/PostgREST/API/browser test gates.
- Critical rule: provider `not_found` is not proof of no charge. Never automatically retry ambiguous provider submissions or infer cost from estimates/local status.
- Review found historical PR #58 proposal `generation_provider_attempts` assumes a different generation job schema (`user_id/job_type/request_snapshot` and worker leases) from the current generator path (`owner_id/kind/settings`). It is not a drop-in migration and must not be copied into current migrations.
- Current actual-cost implementation work exists in open PRs #159–#162 (Gemini TTS usage, Gemini image usage, Lyria fixed successful-request price, and resilience to temporary accounting writes). All remain unmerged; no claim that those behaviors are live.
- Before implementation, verify the actual current `generation_jobs` schema using a controlled schema snapshot. No production SQL or live Supabase access performed.

### Reconciliation stage checkpoint

- PR #167 backend unit #1084 and PostgREST integration #5: **PASS**.
- PR #169 frontend syntax #191: **PASS**.
- PR #170 evidence/resolution design: **draft, review pending**.
- Browser E2E, live staging verification, provider billing reconciliation, evidence mutation API and immutable resolution flow: **not implemented / not verified**.
- No merge/deploy, production DB change, migration, provider call, Render change, or Supabase Mirror access.


### Dependency and CI audit of provider-cost / reconciliation PR stack (2026-12-05)

All listed PRs remain draft/open/unmerged at this checkpoint. GitHub reports mergeable=true for each except superseded PR #168 (mergeable=false). Do not flatten/merge out of order: these are intentionally stacked, with each child targeting its immediate parent branch.

Verified dependency chain and CI:
- #155 Gemini TTS Interactions API adapter → base branch from earlier audio cleanup; Backend unit run #? `47514635420` PASS.
- #156 Gemini Omni 1.2 model/rate alignment → base #155; Backend unit `47515537558` PASS.
- #157 Gemini TTS 2027 pricing schedule → base #156; Backend unit `47515643109` PASS.
- #158 full Gemini Omni 1.2 usage-cost calculation → base #157; Backend unit `47516783456` PASS.
- #159 Gemini TTS usage-based actual cost → base #158; Backend unit `47516591595` PASS.
- #160 Gemini image usage-based actual cost → base #159; Backend unit `47516146068` PASS.
- #161 Lyria fixed cost after confirmed successful generation → base #160; Backend unit `47516187991` PASS.
- #162 preserve provider-confirmed costs across transient accounting-write failures → base #161; Backend unit `47517521826` PASS.
- #164 ambiguous video submission handling → base #162; Backend unit `47526077536` PASS.
- #165 stateless Lyria ambiguous submission handling → base #164; Backend unit `47527606943` PASS.
- #166 ambiguous image/speech submission handling + durable pre-submit marker → base #165; Backend unit `47529275433` PASS.
- #167 owner-only reconciliation queue API → base #166; Backend unit #1084 `47533764902` PASS and disposable PostgREST integration #5 `47533764986` PASS.
- #169 owner reconciliation UI sync → base #167; frontend syntax #191 `47533829675` PASS.
- #170 evidence/resolution design → base #167; documentation only, no CI required, no runtime code.

Audit findings:
1. This is a true stacked-PR chain. A green child check does not mean the full stack is merged or deployed. Preserve parent order and re-run checks against each final merge result. GitHub's own guidance explains PR checks and simulated merge refs: https://docs.github.com/en/pull-requests/reference/pull-requests and https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows.
2. PR #162 is specifically based on #161 and protects TTS/image/Lyria actual-cost data from a transient accounting PATCH failure. It must remain after #159–#161 in the chain.
3. #164–#167 depend on #162 and form the ambiguous-submission/reconciliation API continuation.
4. #169 is the current UI PR. #168 is an older unsynchronized UI draft, still open and mergeable=false; do not merge it. No need to close it without owner instruction.
5. #170 is a documentation-only sibling of #169 based on #167, not a runtime dependency.
6. Provider cost computations use only provider usage evidence or documented fixed successful-request price. Missing/incomplete usage must remain null; estimates are not actual cost.
7. Current CI evidence is unit tests and one isolated PostgREST integration; it does not establish production schema compatibility, browser E2E, provider invoice settlement, or live deployment.
8. Before any migration or staging action, verify actual deployed `generation_jobs` schema from a controlled, owner-approved schema snapshot. The historical PostgreSQL 17 proposal #58 uses a different schema and is not compatible by assumption.

Safety unchanged: no merges, deployments, production DB/Supabase/Render/Mirror changes, migrations or paid provider calls.


### Manual-resolution schema gate and append-only audit test (2026-12-05)

- Confirmed from the current generator service in PR #167 that application code uses `public.generation_jobs` and accesses: `id, owner_id, project_id, scene_id, kind, provider, model, status, prompt, settings, estimated_cost_usd, actual_cost_usd, currency, confirmation_required, confirmed_at, created_at, updated_at, completed_at, error_code, error_message` (some are selected only by specific routes).
- Confirmed historical proposed migration `supabase/proposed/20261203_generation_reconciliation.sql` instead references `public.customer_generation_jobs`, `generation_outbox`, worker leases/fencing tokens, and a different state model. It is not a valid drop-in schema for current generation service.
- Repository search did not locate an authoritative CREATE TABLE migration for the deployed `generation_jobs`. Thus current source proves application assumptions, not the exact deployed Supabase schema. A controlled schema-only snapshot is still required before any resolution migration/API that updates job state.
- Verified existing `supabase/migrations/0005_moderation_admin.sql`: `admin_audit_log` columns are `id bigint identity`, `actor_user_id uuid`, `action text`, `target_user_id uuid nullable`, `entity_type text`, `entity_id text nullable (max 120)`, `metadata jsonb`, `created_at timestamptz`. Migration grants service_role SELECT/INSERT and explicitly revokes UPDATE/DELETE/TRUNCATE; anon/authenticated receive no access.
- Created draft PR #171: `https://github.com/Lina1209/pwa-studio-creative-ai/pull/171`, branch `test/admin-audit-append-only-postgres-2026-12-05`, head `1326cd571749d07843241555c50e90821d4b4ac`. It adds a disposable PostgreSQL integration test applying the existing moderation migration and checking audit append-only grants, alongside the existing PostgREST filter test. No live database is contacted.
- PR #171 is open/draft/unmerged. CI run has not yet been observed for its head; do not mark test as passed until GitHub Actions reports success.
- No manual-resolution write path, SQL migration, schema changes, or production actions have been created. Next safe step after CI: use a controlled owner-approved schema-only export to compare live column types/defaults/constraints/indexes/RLS/grants against source assumptions; redact all row data and secrets. Then implement manual resolution against verified schema in disposable PostgreSQL first.


### PR #179–#182 — reusable character library, version history and generator wiring (2026-12-05)

#### PR #179 — canonical reusable character library
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/179
- Adds owner-private `character_library` with visual identity lock, voice metadata, provenance/consent fields, version number and optional private media reference.
- Disposable PostgreSQL migration replay and owner/RLS/reuse tests: PASS on branch head `ed1b50dab92cabdac7e577f05c506a5c1369e360`.
- Legacy `characters` and `studio_characters` families are not automatically migrated.

#### PR #180 — Mini Cinema ↔ reusable character library
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/180
- Character cards can save/update a canonical library identity or load it into a project-specific snapshot.
- Frontend syntax CI run #195 / `47541039915`: PASS on `5e07fbe1281a3abe8999fb46fd7fabbb18d0035f`.
- Project snapshot persistence includes the optional `library_character_id` link. PR depends on #179.

#### PR #181 — append-only character version history
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/181
- Migration `0028_character_library_version_history.sql` captures the previous profile transactionally when visual/voice/reference/consent/provenance fields change; current version increments.
- Owner-private history is read-only for authenticated users; no client insert/update/delete. Deleting the canonical identity cascades its history, while project snapshots remain detached/preserved.
- CI on final head `3f7e80042bc4b83548fdebf18ccfae7860f6f2f4`: frontend syntax PASS, backend unit PASS, full historical migration replay PASS.
- Mini Cinema cards show up to 30 previous versions. Restore action is not implemented.

#### PR #182 — reusable character identity in image/video generators
- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/182
- Latest verified head at this checkpoint: `9e0190e68d378ff9abb6ecf200797ac76e483bd1`.
- Image/video estimate and generation requests accept optional `character_id`; server resolves only the authenticated owner's non-archived character.
- Generator appends bounded visual-identity context and, when configured, downloads the private `studio-media` reference asset using server-side credentials. Validates owner, bucket, owner-prefixed object path, MIME allowlist, size, downloaded length and actual PNG/JPEG/WebP signature. Explicit uploaded image overrides the library reference.
- Image generator lets the owner pin a newly generated portrait as the canonical reference for the selected character; the version trigger captures this reference change. The same reference then becomes available to image and video generation.
- Generation job settings retain `character_id` for traceability. Character selector lists only RLS-visible, non-archived library entries and refreshes after authentication changes.
- CI on latest head `9e0190e68d378ff9abb6ecf200797ac76e483bd1`: frontend syntax PASS (run `47541879501`), backend unit PASS (run `47541879491`, 140 tests including five character-context security tests), full historical migration replay PASS (run `47541879524`).
- Limitations: voice profile is not yet wired into TTS; provider consistency is reference/prompt-based, not guaranteed identical pixels; current generator accepts one reference image; images above 5 MiB cannot be pinned as character reference.
- PR #182 is draft/open/unmerged and stacked on #181 → #180 → #179. No production migration, live Supabase access, provider call, merge or deployment.

#### Updated block statuses
- **Block 2 — Characters:** partially implemented in candidate PR chain #177–#182. Canonical owner-private identity, project snapshots, version history, visual reference reuse and image/video selector wiring are code- and CI-backed. Consent UX, upload/asset management beyond generated portrait pinning, voice-to-TTS binding, restore/version comparison UI and cross-module browser E2E remain open.
- **Block 3 — Mini Cinema:** structured scene/character records and library linkage are in draft PR chain #177–#182; real rendering/export and browser E2E remain unverified.
- **Block 4 — Generators:** image/video can now consume selected library character context and a private reference image in candidate code. Real provider + storage round-trip remains unverified; no paid provider calls were made.
- **Block 7 — Media library:** generator reference uses existing private `studio-media` objects and owner-scoped `media_assets` metadata. End-user reference asset upload/management and production schema/grants are not verified.

**Safety:** all checks described above ran in GitHub Actions disposable CI only. PRs #179–#182 remain draft/unmerged. Production Render, production Supabase and separate Mirror were not modified; no production migration, provider call or deployment occurred.


### PR #183 — character voice profiles connected to Gemini TTS (2026-12-05)

- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/183
- Draft/open/unmerged; branch `feat/character-voice-profile-tts-2026-12-05-v2`; base is PR #182's candidate branch.
- Adds optional `character_id` to speech estimate/generation. Server resolves only the authenticated owner's active character and reads the existing `voice_profile` JSONB without downloading reference imagery.
- Supports allow-listed Gemini preset voices: Kore, Aoede, Leda, Zephyr, Puck, Charon. Validates language tag; bounds voice notes and sends them as speech-style metadata.
- Mini Cinema character cards now expose Gemini voice and language controls; save/load persists voice, language and voice-direction notes.
- Audio studio has a reusable character selector. When selected, the saved profile is applied automatically. Quote-first confirmation remains in place; quote is recalculated using the resolved voice settings.
- Selected character ID is persisted in speech generation job settings.
- No migration required; uses existing `character_library.voice_profile`.
- CI on head `f9d46ed4f43fea3ce8bd3524b0a05591b2ebd694`: frontend syntax PASS (run `47542362726`); backend unit PASS, 144 tests including four voice-profile tests (run `47542362735`).
- Limitations: only Gemini preset voices are supported; no custom voice cloning and no HeyGen/ElevenLabs voice IDs. No real provider call, browser E2E or live Supabase test.

**Updated block statuses**
- **Block 2 — Characters:** voice and language profile can now be saved and reused in speech generation in candidate PR #183. External/custom voice provider binding and voice audition/preview remain open.
- **Block 5 — Voice/music:** candidate code connects character voice profile to quote-first Gemini TTS; provider generation/storage round-trip and browser E2E remain unverified.

**Safety:** PR #183 is draft/unmerged and stacked on #182 → #181 → #180 → #179. No production changes, provider calls, merge or deployment.


### PR #184 — Kati local voice audition and spoken replies (2026-12-05)

- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/184
- Draft/open/unmerged; branch `feat/kati-voice-preview-settings-2026-12-05`; stacked on PR #183.
- Kati assistant screen now has local browser voice selection, rate/pitch controls, sample playback, stop, and optional automatic speech for assistant replies.
- Settings are stored in localStorage on the current device only; they are not synced to the account.
- Uses browser/device speech synthesis. It is not Gemini TTS, HeyGen, ElevenLabs, voice cloning, or microphone input. No mic auto-activation, network call, provider charge, Supabase write or migration.
- CI at head `b66d7921e67e16e6439bbc9b70cd5a98fb45e1ca`: frontend syntax check queued at time of register update; Android/desktop browser playback not yet verified.
- **Block 1 — Kati:** local voice preview and optional spoken replies are implemented in candidate PR #184; account-synced voice preference and real-time microphone conversation remain open.
- **Block 5 — Voice/music:** character-linked Gemini TTS profile support is in PR #183; actual provider-backed voice auditions and HeyGen/ElevenLabs integration remain open.
- Dependency chain: #179 → #180 → #181 → #182 → #183 → #184. All draft/unmerged; no merge/deploy or production change.


### PR #185 — owner-synced Gemini voice profile and explicit-cost audition (2026-12-05)

- Draft/open/unmerged; stacked on PR #184 → #183 → #182 → #181 → #180 → #179.
- Adds migration `0029_kati_voice_settings.sql`: one row per owner; RLS owner-only reads; service-role-only writes; voice ID, language and style constraints.
- Adds owner-only GET/PUT `/api/admin/kati-voice`; REST read is explicitly filtered by current owner; writes use owner-keyed upsert.
- Settings UI exposes 30 Gemini prebuilt voices with their official characteristic/gender labels, Russian/English selection and bounded style notes.
- “Prepare Gemini test” only fills the existing quote-first speech workflow. It does not call Gemini automatically; user must request a cost estimate and explicitly confirm before generation.
- Character library voice profiles and speech generator support the 30-voice allow-list.
- CI at head `3659d6e7d7439b584d809010c6f80b6bb82ff7de`: full migration replay and Kati owner/RLS/permission test PASS (run `47549523956`); frontend syntax PASS (run `47549523982`). Backend unit run `47549523944` PASS: 149 tests, including five Kati voice settings tests.
- No production migration, live provider call, merge or deployment. Chat remains text-first; direct streamed Gemini voice replies are not yet wired.

**Current voice direction:** PR #184 provides free device/browser voice comparison and optional spoken replies; PR #185 adds the saved cloud Gemini voice profile and a paid, quote-confirmed audio audition. Keep HeyGen Evgeniya/ElevenLabs separate until provider compatibility and costs are validated.


### PR #187 — safe Kati spoken-reply integration design (2026-12-05)

- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/187
- Draft/open/unmerged; docs-only; base is PR #185 candidate branch.
- Audited the actual text-only `/api/chat` handler, local browser speech synthesis, owner-only Gemini voice settings, and existing quote-first speech estimate/generation endpoints.
- Defines a separate owner-only per-reply Gemini audition: estimate first, explicit second confirmation, private stored WAV, non-autoplaying player.
- Guest chat remains text-only for paid cloud speech; device voice remains independent and free.
- Explicitly preserves owner-only RLS; any future studio-wide profile read requires a separately designed read-only contract.
- Defines backend/frontend/browser E2E, cost, privacy and security acceptance tests.
- No runtime code, schema change, provider call, production change, merge or deployment.

### PR #188 — explicit Gemini audio action on Kati replies (2026-12-05)

- URL: https://github.com/Lina1209/pwa-studio-creative-ai/pull/188
- Draft/open/unmerged; branch `feat/kati-gemini-reply-audio-2026-12-05`; base is PR #185 candidate branch.
- Adds an owner-only per-assistant-reply action using the saved owner Kati voice profile.
- First click calls only `POST /api/generation/speech/estimate`; the displayed USD range and duration precede a separate `Подтвердить платную генерацию` action.
- Confirmed generation reuses existing `POST /api/generation/speech` and the server-side quote verification, quota reservation, provider submission, private storage and media registration flow.
- Success displays an inline audio player with no autoplay; audio URL is short-lived.
- Guest chat and creators without owner profile do not get the paid Gemini action. Local device speech controls remain separate.
- In-memory profile is cleared on account switch; async operations are guarded against stale account context. Reply text is bounded to 5,000 characters with a truncation notice.
- Backend and schema unchanged. No provider call, production change, merge or deployment.
- Frontend syntax/browser E2E and real Gemini/storage playback are not yet verified; the commit currently has no reported CI status.

**Updated block statuses**
- **Block 1 — Kati:** free device speech and optional read-aloud remain in PR #184; owner-only paid Gemini per-reply audition UI is implemented in candidate PR #188, but CI/browser/provider round-trip are not yet verified. Microphone listening and real-time voice conversation remain unimplemented.
- **Block 5 — Voice/music:** saved cloud voice profile is in PR #185; PR #188 adds a quote-first owner-only speech action using existing endpoints. Real Gemini generation/storage playback remains unverified.
- Dependency for PR #188: #179 → #180 → #181 → #182 → #183 → #184 → #185 → #188. PR #187 is a parallel design-only document based on #185. All remain unmerged.

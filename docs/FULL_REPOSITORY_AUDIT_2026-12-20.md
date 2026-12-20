# PWA Studio — полный аудит веток и карта запуска
Дата среза: 2026-12-20
Базовая ветка: main
Базовый commit: 90e124a0efc2f8e1351e91ffaf0c8e5189310458

## Объём проверенного среза
- Получено 346 имён веток через GitHub Branch Search (5 страниц, без следующего cursor).
- Получено 161 открытый PR: 100 в первой странице GitHub Search и 61 во второй странице REST API.
- На main зафиксирован commit 90e124a0.
- Для этого commit успешно завершились Pages build/deployment, CodeQL security analysis и «Проверка Кати».
- На предыдущем main commit bef73d31 успешно проходили Backend unit tests и Graphify read-only audit.
- Graphify workflow существует: .github/workflows/graphify-readonly-audit.yml; статический граф не заменяет runtime/device/security tests.

## Важное ограничение
Это инвентаризационный аудит Git refs, открытых PR, документов статуса и выборочной метаинформации PR. Это НЕ построчная проверка всех 346 деревьев и НЕ доказательство runtime готовности. Production, Supabase schema/data, Render secrets и платные AI вызовы не менялись.

## Основные подтверждённые факты
1. Main обновлён интеграционным аудитом от 18 декабря. В нём отмечены уже включённые PR #325, #326, #327, #328 и #330.
2. PR #314 (export capability preflight) и #315 (локальный MP4 export одного trimmed clip) открыты и помечены Draft. #315 зависит от #314. Это не полноценный multi-clip renderer.
3. PR #313 документирует архитектуру/route map, не является реализацией рендера.
4. PR #316 / feature/multi-clip-timeline-composition-2026-12-18 описан как timeline plan compiler, а не общий MP4 renderer и пока не подключён к workspace-studio.js.
5. PR #129 (character library alignment) открыт Draft. Интеграционный аудит предупреждает, что старые сервисы/схемы нельзя переносить целиком поверх canonical main.
6. PR #275 и #276 открыты Draft и имеют mergeable=false на момент проверки; требуют разрешения конфликтов и security review.
7. PR #280, #265, #225, #233 — части Mem0/memory/outbox/gateway стека. Нельзя объединять частями без проверки consent fencing, приватного gateway, порядка событий и удаления/отзыва согласия.
8. PR #88 и #2 — крупные integration PR с сотнями изменённых файлов и mergeable=false; не использовать как shortcut массового объединения.
9. Ветки содержат семейства альтернативных реализаций: media library (#118/#122/#133), character library (#129 и #177–183), Kati voice (#184–195), generation finance/recovery (#137–166), owner office (#264–280), memory/Mem0 (#225–280), video editor (#313–316). Каждая ветка требует diff-level review.

## Карта рисков и решений
| Направление | Решение | Следующий критерий |
|---|---|---|
| Mainline fixes #325–330 | Считать включёнными согласно integration audit | Проверить deployment/runtime на устройстве |
| Video export #314–316 | Не объявлять готовым видеоредактором | PR-specific checks, Android smoke test, настоящий multi-clip render, playable MP4 |
| Character library #129, #177–183 | Не переносить stacked ветки целиком | Canonical schema, media IDs, RLS, owner scope, актуальный UI |
| Media library #118/#122/#133 | Не вводить вторую модель хранения/архива | Единая schema/API, private upload/preview/download/delete, account switch |
| Kati voice #184–195 | Сравнить варианты, не включать все | Consent, permissions, fallback, rate limits, mock tests |
| Mem0 / memory #225–280 | Оставить opt-in/feature flags выключенными | Consent fencing, deletion, namespaces, gateway auth/mTLS, tests |
| Owner office #264–276 | Не объединять пока есть конфликты | Server-side owner/MFA, no secret leakage, audit trail |
| Generation billing #137–166 | Отдельный критичный поток | Atomic reservations, idempotency, ambiguous submit recovery, actual cost |
| Mega-PR #2/#88 | Не использовать для массового merge | Малые PR от актуального main с узким diff |

## Безопасный порядок дальнейшей работы
1. Сформировать branch inventory: имя, HEAD SHA, ahead/behind main, общий ancestor, PR, changed files.
2. Для активных PR получить полный diff, файлы, проверки, ревью и сравнить с main.
3. Группировать ветки по функциям и выбирать один canonical путь на модуль.
4. Создавать свежие ветки от актуального main и переносить минимальные изменения; не merge старые stacked цепочки.
5. Запускать unit, integration, PostgreSQL migration replay, CodeQL, Graphify и browser/device smoke tests.
6. Только после зелёных проверок и review — PR в main. Production миграции и секреты не менять без отдельного плана.
7. После merge проверить Pages/Render deployment, health, auth/account isolation, private media, generation lifecycle и mobile UX.

## Release gates
- Auth: login/logout/account switching и изоляция двух аккаунтов.
- AI: реальные provider requests проверены с backend secrets; ключи не во frontend.
- Media: private upload/list/preview/download/delete, MIME/size checks, owner scope.
- Character library: CRUD, reference privacy, continuity across scenes.
- Mini Cinema: save/restore, cloud conflict/deletion, scene-to-asset links.
- Video: actual multi-clip render, playable MP4 verification, Android/browser matrix.
- Audio: upload, TTS/music/SFX jobs, cost/quota handling, export.
- Billing: idempotency, refunds, provider actual cost, no duplicate charges.
- Owner tools: server-side authorization, MFA freshness, audit records.
- Safety/community: moderation, reports, rate limits, appeals, privacy/retention.
- PWA: install, offline/cache recovery, accessibility, Android touch input.
- Operations: monitoring, backup/restore, health checks, deployment rollback.

## Следующий приоритет
Diff-level review: PR #314/#315/#316; затем #129 vs canonical character/media implementation; затем конфликтные owner PR #275/#276 и memory stack #225–280. Не выполнять массовый merge и не удалять ветки.

## Исправление, внесённое в ходе аудита
- В PR #315 найден дефект CI workflow: одна запись `paths` объединяла два имени тестов в одну строку, а команда `node --test` не запускала `video-timeline-composition.test.cjs`; push path filter также не включал timeline source/test.
- Исправлено в ветке `feature/local-mp4-clip-export-2026-12-18`: commit `1b360629542e0cc5011aa0b523022486c154ea27`. Теперь timeline test включён отдельно в pull_request/push filters и в команду тестирования.
- После исправления запущены новые Actions на commit `1b360629`: ShowFactory, Graphify, Video editor tests, Backend unit tests. На момент записи все 4 queued; результат ещё не подтверждён.
- У PR #314 ранее зафиксирован CodeQL success на commit `12106c0e`; поэтому старое замечание о высоком CodeQL alert в историческом аудите не считать подтверждённым для текущего head без повторного finding.
- PR #315 остаётся Draft и основан на PR #314; merge не выполнялся.


## Дополнительная проверка 2026-12-20

### Результаты CI после исправления PR #315

Для head-коммита `1b360629542e0cc5011aa0b523022486c154ea27` завершились успешно:
- Video editor capability and storage tests;
- ShowFactory tests;
- Backend unit tests;
- Graphify read-only architecture audit.

Исправленный workflow теперь явно проверяет синтаксис `video-timeline-composition.js` и запускает тесты компилятора таймлайна вместе с renderer/capability/storage тестами. Это CI-проверка, не Android/browser E2E.

### Проверка PR #314–#316

- PR #314 остаётся Draft, base `main`; он добавляет capability preflight и локальное IndexedDB-хранилище.
- PR #315 остаётся Draft, base — feature-ветка PR #314; на head `1b360629` все четыре перечисленных workflow завершились успешно.
- PR #316 закрыт как merged в feature-ветку PR #315 (merge commit `7df08c8178fac08ddaedfd78ccef6339af987954`), а не в `main`.
- PR #315 умеет экспортировать один выбранный видеофайл с trim in/out. Компилятор нескольких дорожек вычисляет последовательные позиции, но его результат не подключён к renderer как полноценный multi-clip render pipeline. В коде явно указано `renderImplemented: false`; общий фильм из нескольких клипов не создаётся.
- `workspace-studio.js` подключает renderer к действию «Экспорт MP4» для одного clip; интеграции `PWAStudioTimelineComposition.compileTimeline` в рендерный путь не найдено.
- Нужен реальный smoke test на Android и других целевых браузерах/кодеках до снятия release gate.

### PR #129 — не интегрировать

PR #129 остаётся Draft и основан на старой ветке `feature/mini-cinema-scene-generator-handoff`, а не на `main`. Его собственное описание указывает, что канонические character/media API и migrations 0013–0024 уже обновлены в main; старый generation service несовместим с текущими jobs/finance. Ветка годится только как источник отдельных идей/адаптеров Google Lyria, Gemini TTS и Gemini Omni Video. Перенос возможен только отдельными адаптерами с повторной интеграцией через текущие owner-scoped jobs, reservation/settlement, media upload и idempotency. Целиком PR не переносить.

### Security gate

Для PR #314 в описании сохранено предупреждение об одном high-severity CodeQL alert на более раннем head-коммите. CodeQL workflow на зафиксированном head `12106c0e` завершился success, но это само по себе не доказывает, что отдельный alert закрыт. До получения точных деталей alert и проверки текущего состояния security gate PR #314 не считать готовым к merge.


### Дополнительный аудит Owner / Memory stack

#### PR #275 — блокировать интеграцию целиком

PR #275 остаётся Draft, не mergeable, 41 файл / около 4 тыс. добавлений. Его описание подтверждает критические расхождения с текущим main:
- Ветка предлагает старую migration `0012_assistant_memories.sql`, тогда как canonical memory schema уже находится в migrations `0044` и `0045`.
- В старой migration #275 отсутствует более строгая политика, исключающая `finance_auditor` из обычного authenticated read.
- Workflow проверяет фиксированное число migration-файлов (38), в то время как актуальная main-ветка имеет более длинную цепочку.
- Это не безопасный кандидат на массовый rebase/merge. Owner UI, finance, memory и health snapshot нужно портировать отдельными узкими PR от актуального main.

#### PR #276 — только после пересборки родительской ветки

PR #276 остаётся Draft и stacked на #275. Его health endpoint имеет полезную модель честного статуса: отделяет runtime-конфигурацию от непроверенных внешних зависимостей, использует no-store и аудит доступа. Но он не готов к main, пока родительская ветка не пересобрана и не пройдены owner auth/MFA и UI regression tests.

#### PR #280 — Mem0 gateway

PR #280 описывает более сильную архитектуру: отдельный приватный mTLS gateway, фиксированные authority pins, запрет redirects/proxy, отдельные service-role и Mem0 credentials, consent/lease fencing, минимизация содержимого outbox. Его собственные тесты описаны как прошедшие на конкретном feature head. Тем не менее PR остаётся Draft и не должен быть объединён изолированно: необходимо проверить всю migration ancestry, повторно прогнать актуальную полную цепочку миграций и проверить deployment topology/secret separation в staging. Никаких production migrations или secrets не менять.

#### PR #225 / #233 / #265 — память ассистентов

Ветка #225 не mergeable и основана на старой интеграционной ancestry. PR #233 зависит от нескольких Draft PR и описывает consent-gated retrieval для Кати, Pixel и финансового аудитора. PR #265 добавляет важную повторную проверку согласия после удалённого ответа Mem0 и перед fallback. Этот принцип обязателен для любой будущей интеграции: отзыв согласия во время запроса должен приводить к пустому контексту, без возврата stale remote или canonical memory.

**Решение:** не объединять PR #225/#233/#265/#275/#276/#280 напрямую. Сначала построить актуальную dependency map и перенести проверенные функции отдельными PR на текущий main; сохранить stricter RLS, consent fencing, outbox minimization, private gateway и finance fail-closed defaults.



### Интеграция персонажей и Mini Cinema — проверка 2026-12-20

#### Уже безопасно перенесено в main: PR #327 и #328

- PR #327 **merged** в main (merge commit `e0d99160b5e5571085f53677b6cf497b0dd8e3c1`). Перенесены глубокие snapshots истории Mini Cinema, owner-scoped загрузка облачных проектов и более надёжное восстановление версии/этапа.
- PR #328 **merged** в main (merge commit `835e0726cad0954a5311a6c062782ddbd865f264`). Добавлена строгая проверка owner namespace для character reference paths, запрет traversal/absolute/backslash paths, allowlist PNG/JPEG/WebP/GIF и фильтрация удаляемых media assets. Storage path не выдаётся в публичном объекте reference.
- Для обоих merge commits получены завершённые успешные push workflows: Graphify, Backend unit tests, CodeQL security analysis и «Проверка Кати». Это подтверждает указанные CI-проверки, но не заменяет Android/browser E2E и hosted Supabase round-trip.

#### PR #177 / #179 / #180 — не переносить как есть

- PR #177 (structured Mini Cinema scenes/project characters) остаётся Draft и не merged.
- PR #179 (reusable character library) остаётся Draft и не merged.
- PR #180 (Mini Cinema UI wiring) остаётся Draft и не merged; зависит от #179.
- Их migrations #0026/#0027 относятся к старой последовательности и конфликтуют по номерам с текущим main: в main #0026 — media upload idempotency, #0027 — image generation quotes; текущая цепочка уже продолжается до #0045.
- PR #180 обращается к таблице `character_library`, тогда как текущая каноническая библиотека в main использует `public.characters` и `character_media_references`. Нельзя объединять UI без пересборки схемы/API-контракта от текущего main.
- Следовательно, эти PR — только источник продуктовых идей (повторное использование персонажа и project snapshots). Для интеграции нужно создать новую migration с актуальным следующим номером, определить совместимый контракт на базе существующей `characters`, затем добавить API/UI и тесты. Не применять старые migrations к hosted Supabase.

#### Текущие границы проверки

- Main HEAD на момент аудита: `90e124a0efc2f8e1351e91ffaf0c8e5189310458`.
- Проверены character service, media upload/download service, canonical migrations #0022–#0026, UI auth regression tests и связанные Draft PR.
- Подтверждены server-side owner scoping, приватное хранилище, signature validation, idempotency ledger и path/MIME validation для character references.
- Не подтверждены реальный Android upload/preview/restore, межаккаунтный E2E на hosted Supabase и end-to-end handoff персонажа с reference asset в image/video generation и Mini Cinema.

**Решение:** оставить #177/#179/#180 в Draft как исторические кандидаты; не мержить. Следующий безопасный этап — проследить фактический generation payload и Mini Cinema persistence в main и определить минимальный адаптер к существующей `characters`/media/jobs модели. Production не изменять.


#### Сквозной handoff: Mini Cinema → генерация (дополнительная проверка)

- В `app.js` Mini Cinema загружает список персонажей через `/api/characters`, а выбранные ID/имена сохраняет в `project.characterLinks` в JSON-проекте. В изученном участке это ещё не серверная связь `project_characters`/scene-character links; в проектный этап не передаются сами reference asset IDs.
- Этап «Персонажи» в Mini Cinema формирует текстовый prompt для Studio AI (описание/continuity rules), но в проверенном handoff не обнаружено автоматического извлечения прикреплённых приватных reference images и передачи их image/video generation.
- `image_service.py` принимает reference как base64 PNG/JPEG/WebP до 5 MiB. Проверенный контракт не принимает character_id/reference_asset_id напрямую и не загружает reference из приватной Media Library сам.
- `video_generation_service.py` умеет валидировать owner-scoped character_id и reference_asset_ids, требует, чтобы выбранные assets были связаны с выбранным персонажем через `character_media_references`; однако ответ явно содержит `provider_submission_enabled: false`. Это подготовка/валидация заявки, а не фактическая отправка в видеопровайдер.
- Отдельный `creative_asset_resolver.py` умеет разрешать персонажа, его референс, фон и narration из приватных библиотек, но это другой workflow contract; его наличие не доказывает, что Mini Cinema или image/video generator уже вызывают его в end-to-end цепочке.

**Вывод:** текущие блоки хранения персонажей и приватных референсов существуют, но полный автоматический handoff из Mini Cinema в генерацию не подтверждён. Нужна отдельная интеграционная работа: передавать character_id + выбранные reference_asset_ids в единый backend request; на сервере повторно проверять owner/visibility/MIME/character linkage; безопасно читать reference из private storage; затем подключать к текущему quote/job/finance pipeline. Для image generation нужно расширить quote fingerprint и execution contract asset-based references, не помещая приватные URL или service-role credentials в браузер. Для Mini Cinema — сохранять связи в облачном проекте и сценах с owner/project constraints. Provider submission и реальные платные вызовы не включать до тестов и отдельного допуска.


### Уточнение после проверки реальных UI и video foundation (20 декабря)

Предыдущий вывод о том, что image/video references не передаются в генерацию, нужно уточнить:

- **Image Generator уже умеет использовать референс персонажа.** `image-generator-ui.js` загружает персонажей и их приватные ссылки, выбирает первый доступный PNG/JPEG/WebP, читает его через авторизованный `/api/media/{asset_id}/preview`, ограничивает размер 5 MiB и отправляет base64 + MIME в image estimate/generate. Backend повторно проверяет MIME/размер, включает SHA-256 референса в quote fingerprint и передаёт байты Gemini. Этот путь реализован, но текущий UI выбирает только первый референс и не даёт выбрать конкретный из нескольких.
- **Отдельная форма Video Generator также умеет выбирать до 8 референсов.** `video-generation-ui.js` загружает owned characters и linked references и отправляет character_id/reference_asset_ids в `/api/generation/video/prepare`. Backend проверяет owner scope, архивность, MIME и связь каждого asset с выбранным персонажем. В будущем worker path умеет читать private references на backend и строить Kling payload.
- **Критический разрыв видео — не выбор референсов, а admission/запуск.** `docs/VIDEO_GENERATION_FOUNDATION.md` явно фиксирует: preparation endpoint не создаёт job и не списывает кредиты; durable-job migration 0040 помечена как proposal/unapplied; нет admission route, который переводит подготовленную заявку в queued; worker не развёрнут; нет полного quote + customer-credit + provider-budget atomic reservation и lifecycle orchestration. В коде `admit_kling_video_job` есть helper, но code search нашёл только его определение, без вызова из API route/service.
- **Mini Cinema остаётся отдельным UX gap:** его `project.characterLinks` сохраняет ID/имена персонажей локально в JSON проекта; на проверенном участке не обнаружено передачи выбранных персонажей и reference asset IDs в Image Generator/Video Generator request. Нельзя путать наличие формы Video Generator с полной интеграцией Mini Cinema.

**Исправленный статус:** image reference handoff — реализован для первого референса; video reference selection/preparation — реализованы; paid video admission/worker deployment — не завершены и безопасно выключены; Mini Cinema → генерация — не подтверждён. Не включать платные вызовы и не применять migration 0040 к production до отдельной финансовой и миграционной проверки.

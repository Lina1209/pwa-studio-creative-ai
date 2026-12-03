# PWA Studio — углублённый аудит и реестр интеграции

**Дата снимка:** 2026-12-03  
**Репозиторий:** `Lina1209/pwa-studio-creative-ai`  
**Проверенная основная ветка:** `main` @ `3274c19184e7d23362423cd8773feb047392d3aa`  
**Каноническая интеграционная ветка:** `integration/canonical-studio-assembly` (создана от указанного HEAD; не production и не deploy target).

> Этот документ фиксирует проверенное состояние и план сборки. «Есть в ветке», «описано в документации», «есть API» и «готово для пользователя» — разные статусы. Ничего из незавершённых PR не объявляется готовым без проверки diff, зависимостей и end-to-end сценария.

## 1. Краткий итог

На момент снимка GitHub API вернул **83 открытых Pull Request**. Основная ветка содержит PWA frontend, FastAPI backend, Supabase integration, базовые функции Кати, сообщества и Миникиностудии. Значительная часть новых возможностей находится в stacked PR и отдельных ветках.

Главный риск — не отсутствие идей или кода, а фрагментация интеграции: ряд PR направлен не в `main`, а в родительские feature/doc ветки. Нельзя считать их независимыми и нельзя переносить нижний PR в обход родительской цепочки.

**Решение:** использовать `integration/canonical-studio-assembly` как единственную временную интеграционную линию. Собирать функциональные вертикали по одной, после проверки полного сценария. В `main` ничего не переносить до прохождения релизных ворот и отдельного подтверждения.

## 2. Объём и метод проверки

Проверены:
- GitHub repository metadata, HEAD основной ветки и recursive tree;
- README и основные roadmap/security/finance/generator документы;
- список открытых PR (83 записи), их заголовки, head/base ветки, SHA, draft status и даты обновления;
- текущие backend routes из `backend/app/main.py`;
- workflow `.github/workflows/kati-checks.yml`;
- имена миграций и структура основной ветки;
- ранее полученные read-only сведения о целевой Supabase схеме.

Ограничение: этот проход не является полным построчным review diff всех 83 PR и не доказывает прохождение CI каждого head SHA. Поэтому первичная классификация PR ниже — **триаж по метаданным и зависимости**, а не окончательное техническое одобрение.

## 3. Проверенное состояние основной ветки

### 3.1 Структура
На снимке recursive tree содержит 68 entries (включая каталоги/объекты дерева); 56 файловых объектов было отражено в предыдущем сводном подсчёте. Основные части: `index.html`, `app.js`, `styles.css`, `audio-lab.js`, `backend/app`, `supabase/migrations`, `docs`, `.github/workflows`.

### 3.2 Подтверждено кодом основной ветки
- PWA оболочка, навигация, адаптивный интерфейс, темы и service worker.
- Supabase Auth frontend flows.
- FastAPI backend, health endpoint, JWT verification через Supabase JWKS.
- Текстовый endpoint Кати и endpoint работы с prompts.
- LiteLLM provider adapter (OpenAI, DeepSeek, Anthropic, Ollama при наличии серверных credentials).
- AI usage telemetry с token/cost metadata; тексты prompt/response и секреты не должны попадать в telemetry.
- Основные маршруты сообщества: профили, личные сообщения, блокировки, уведомления, жалобы и административная модерация.
- UI/логика локальных черновиков Mini Cinema и миграционная основа облачных проектов.

### 3.3 Не считать завершённым без дополнительных проверок
- Сквозную генерацию image/video/music/speech реальными провайдерами.
- Полный приватный upload/read/delete media round-trip.
- Синхронизацию проектов между устройствами и восстановление конфликтов.
- Полноценную библиотеку персонажей, повторное использование reference в генераторах и непрерывность персонажа.
- Durable generation queue, transactional outbox, retry/idempotency, recovery и cleanup.
- Монтажную timeline, рендер и MP4 export.
- Живой voice conversation Кати (speech-to-text → assistant → TTS).
- Маркетинговую/аватарную студию как законченный продукт.
- Пользовательский wallet/ledger, покупки, подписки, refunds и creator payouts.
- Production-grade anti-bot/load controls и завершённый Owner Office.
- Автономный Pixel Work с подтверждённым бюджетом и безопасным исполнением.

## 4. Риски и несовместимости, требующие обязательного закрытия

1. **Дублирующий номер миграции:** в `main` присутствуют две миграции с префиксом `0005` — `0005_cloud_projects_and_storage.sql` и `0005_moderation_admin.sql`. Нужен единый migration ledger/порядок и сверка уже применённых миграций. Не переименовывать/переигрывать миграции без плана для существующей базы.
2. **Различие legacy и live schema:** часть старых PR/миграций ориентирована на `studio_projects`, `studio_scenes`, `studio_media`; проверенная целевая схема использует `public.projects`, `public.scenes`, `public.media_assets`. Не создавать legacy-таблицы ради удовлетворения старого кода.
3. **Финансовая изоляция:** Pixel Work, запросы Кати и пользовательские генерации должны иметь независимые бюджеты/ledger и явно ограниченные policy. Не переносить глобальные cap/seed migrations, способные неожиданно ограничить обычный трафик.
4. **PR #2:** большой draft integration с большим количеством файлов и миграций; ранее зафиксирована несовместимость с текущей схемой и риск воздействия общих лимитов. Не использовать как единый merge bundle.
5. **Тестовый пробел:** основной workflow проверяет JS syntax, Python compile и наличие UI элементов Кати. Он не заменяет интеграционные тесты API, RLS, owner isolation, billing, storage и генераций.
6. **CI PR #86:** актуальный SHA `acfde4c85264cd8fbba1694aa7168d62bdfad32b` ранее запускался и завершился ошибкой в SQL contract stage: повторная вставка synthetic users после предыдущего fixture/schema test. Это тестовая последовательность; пока не исправлено и не получен зелёный run на актуальном SHA, concurrency tests нельзя считать пройденными.
7. **Защита основной ветки:** до релизной фазы включить branch protection/ruleset, обязательный CI и review; не полагаться на ручную дисциплину.

## 5. Канонический порядок интеграции

### 5.1 Правило веток
- `main` — только проверенная релизная линия.
- `integration/canonical-studio-assembly` — единственная временная интеграционная линия для функциональных вертикалей.
- Feature branches — исходники изменений; их не объединять в main напрямую.
- Docs/proposal branches — архитектурные решения и контракты; они не считаются реализацией.
- Stacked PR сначала распутываются по цепочке base/head. Если родительская ветка не принята, дочерняя ветка не интегрируется отдельно.
- Не удалять ветки, файлы, изображения, примеры и ассеты в рамках чистки без отдельной проверки и разрешения.

### 5.2 Классификация
Каждый PR получает одну первичную категорию:
- **READY-CANDIDATE** — независим, diff просмотрен, тесты пройдены; только тогда допускается интеграционный PR.
- **DEPENDENT** — зависит от parent PR/ветки; сначала интегрировать/перебазировать родителя.
- **DUPLICATE/OVERLAP** — дублирует или конфликтует с другим решением; выбрать canonical implementation.
- **STALE** — заменён более актуальной веткой/контрактом; закрытие только после подтверждения, что нужный код перенесён или не нужен.
- **NEEDS-WORK** — ошибки, отсутствующие тесты, схема несовместима или контракт не завершён.
- **DOC/PROPOSAL** — документация/предложение; принять как источник решения, но не считать runtime-кодом.

Статус PR в реестре ниже предварительный, основан на его назначении и base branch. Он не равен разрешению на merge.


### 5.3 Первый diff-level проход (3 декабря)

Выполнен первичный просмотр diff для PR #6, #9, #24, #47, #49, #52, #56, #57 и #71. Это начало подробного ревью, не полная проверка всех 83 PR.

| PR | Наблюдение по diff | Обновлённый предварительный статус |
|---|---|---|
| #6 | Account-switch guards добавляют повторную проверку user ID после await при синхронизации/удалении локальных movie tombstones. Изменение компактное, но требуется тест с переключением аккаунта во время каждого async участка. | READY-CANDIDATE; regression test обязателен |
| #9 | Централизует заголовки Supabase service-role/secret key и добавляет backend unit workflow. | OVERLAP с #49; пока не выбирать без сравнения точного diff и тестов |
| #49 | Та же область и тот же объём изменений, что #9 (8 файлов, 99 additions, 37 deletions); diff не побайтно одинаковый. Вероятно конкурирующая/переработанная версия общего решения. | OVERLAP; сравнить implementation и CI, выбрать один canonical PR |
| #24 | Крупная основа unified generation pipeline: 24 файла, около 2.5k additions, меняет интерфейс и добавляет генерационные компоненты. | NEEDS-WORK/FOUNDATION; нужен полный контрактный review и тесты до подключения провайдеров |
| #47 | Уточняет официальное имя Кати и распознаваемые варианты; небольшой diff в system prompt и документации. | READY-CANDIDATE после проверки отсутствия противоречивых labels |
| #52 | Добавляет backend contract tests, но одновременно включает доменную логику admission, новые Gemini settings и тестовую основу. Это не только тестовый PR. | NEEDS-WORK; отделить тестовый фундамент от runtime/конфигурационных изменений |
| #56 | Усиливает JWT validation: ограничение размера bearer token, bounded JWKS lookup/cache, проверка role=authenticated и канонического UUID. | READY-CANDIDATE после проверки совместимости с реальными Supabase access tokens и регрессионных тестов |
| #57 | Большая приватная media API вертикаль (50 файлов, около 4.9k additions), содержит API, сервисы, workflow и PostgreSQL tests. | NEEDS-WORK до полного security/storage review; не переносить одним пакетом |
| #71 | Ограничивает историю Кати 12 сообщениями и 16k символами, добавляет серверный selector и тесты. Хороший cost-control, но нужно проверить поведение при длинных сообщениях и сохранение последнего контекста. | READY-CANDIDATE после тестов границ и качества контекста |

**CI для документационного PR #88:** workflow «Проверка Кати» завершился успешно на head SHA `4e6822539887741aa9c260e2bbbf6879ddb35a48` (run #47041293156). Это подтверждает только проверки, которые выполняет данный workflow; это не доказывает готовность функций из остальных PR.

## 6. Реестр 83 открытых PR

Формат: **PR — направление — head → base — предварительный триаж**.

### Pixel Work и база (PR #75–87)
| PR | Содержание | Зависимость / base | Триаж |
|---|---|---|---|
| #87 | Readiness against live schema | head `pixel-work-live-compatibility-plan` → main | DOC/PROPOSAL; использовать как архитектурный gate |
| #86 | PostgreSQL 17 contracts | `test/pixel-work-postgres17-fixture` → `docs/pixel-work-schema-snapshot` | DEPENDENT + NEEDS-WORK; исправить SQL contract и добиться зелёного CI |
| #85 | Live schema metadata snapshot | `docs/pixel-work-schema-snapshot` → `docs/pixel-work-migration-baseline-audit` | DEPENDENT; часть цепочки #83–86 |
| #84 | Schema/advisor snapshot | `docs/pixel-work-live-schema-snapshot` → `docs/pixel-work-migration-baseline-audit` | DOC; сверить с #85, исключить дублирование |
| #83 | Migration baseline gaps | `docs/pixel-work-migration-baseline-audit` → `test/pixel-work-policy-ci` | DEPENDENT; документальный слой |
| #82 | No-provider policy CI | `test/pixel-work-policy-ci` → `docs/pixel-work-isolated-test-plan` | DEPENDENT; проверить CI на текущем SHA |
| #81 | Isolated PostgreSQL test plan | `docs/pixel-work-isolated-test-plan` → `docs/pixel-work-live-schema-mapping` | DOC/DEPENDENT |
| #80 | Live schema mapping | `docs/pixel-work-live-schema-mapping` → `docs/pixel-work-supabase-reconciliation` | DOC/DEPENDENT |
| #79 | Supabase reconciliation | `docs/pixel-work-supabase-reconciliation` → `docs/pixel-work-durable-admission` | DOC/DEPENDENT |
| #78 | Durable task admission design | `docs/pixel-work-durable-admission` → `docs/pixel-work-budget-architecture` | DOC/DEPENDENT |
| #77 | Isolated budget architecture | `docs/pixel-work-budget-architecture` → `pixel-work-policy-prototype` | DOC/DEPENDENT |
| #76 | Safe policy prototype | `pixel-work-policy-prototype` → `docs/pixel-work-agent-spec` | NEEDS-WORK/DEPENDENT; runtime prototype требует отдельного review |
| #75 | Pixel agent specification | `docs/pixel-work-agent-spec` → main | DOC/PROPOSAL |

**Вывод по Pixel:** не включать в пользовательский релиз до успешных PG17 contract/concurrency tests, изолированного бюджета, same-owner checks, idempotency и явного human approval для действий с побочными эффектами.

### Кати, память и голос (PR #28, #31–32, #47, #71–74)
| PR | Содержание | Зависимость / base | Триаж |
|---|---|---|---|
| #74 | TTS provider strategy | head `docs/tts-provider-strategy-2026-12-01` → main | DOC/PROPOSAL |
| #73 | Explicit user-controlled memory implementation | `feature/kati-explicit-memory-stacked-2026-12-01` → `feature/kati-bounded-context-clean-2026-12-01` | DEPENDENT; stacked on #71 |
| #72 | Explicit long-term memory proposal | `proposal/kati-explicit-memory-2026-12-01` → main | DOC/PROPOSAL; compare with #73 |
| #71 | Bounded conversation context | `feature/kati-bounded-context-clean-2026-12-01` → main | READY-CANDIDATE after diff/test/privacy review |
| #47 | Canonical Kati name | `fix/kati-canonical-name` → main | READY-CANDIDATE; verify all aliases/strings and tests |
| #31 | Gemini TTS API integration fix | `fix/gemini-tts-interactions-api` → `feature/studio-generators-foundation` | DEPENDENT; do not merge without provider contract and no-cost test |
| #28 | Voice/emotion/presence roadmap | `docs/kati-voice-and-presence-roadmap` → main | DOC/PROPOSAL |
| #32 | Restore guest chat on current foundation | `fix/kati-guest-chat-rebased` → `feature/unified-generation-foundation` | DEPENDENT; compare with #25 |
| #25 | Secure guest chat foundation | `feature/kati-guest-chat-foundation` → `feature/unified-generation-foundation` | DEPENDENT/OVERLAP with #32 |

### Медиа, генерация и durable jobs (PR #54, #57–69)
| PR | Содержание | Зависимость / base | Триаж |
|---|---|---|---|
| #69 | Cleanup ambiguous media upload failures | `fix/media-upload-ambiguous-failure-cleanup-2026-12-01` → `feature/private-media-read-api-2026-11-30` | DEPENDENT; child of #57 |
| #68 | Bound private media download streams | `fix/media-download-byte-cap-2026-12-01` → `feature/private-media-read-api-2026-11-30` | DEPENDENT; child of #57 |
| #67 | Shared API rate limits / anti-bot design | `security/shared-abuse-controls-design-2026-11-30` → main | DOC/PROPOSAL; implement after policy review |
| #66 | Atomic private generated media repository | `feature/generation-media-atomic-repository-2026-11-30` → `feature/generation-media-cleanup-worker-cycle-v2-2026-11-30` | DEPENDENT; deep child chain |
| #65 | Private generation history UI | `feature/generation-history-ui-2026-11-30` → `feature/generation-job-history-api-2026-11-30` | DEPENDENT; requires #64/#63/#58 |
| #64 | Owner-scoped generation history API | `feature/generation-job-history-api-2026-11-30` → `feature/generation-job-owner-status-api-2026-11-30` | DEPENDENT; requires #63 |
| #63 | Owner-scoped generation job status API | `feature/generation-job-owner-status-api-2026-11-30` → `proposal/generation-jobs-outbox-postgres17-2026-11-30` | DEPENDENT; requires #58 contract |
| #62 | Generated media cleanup worker | `feature/generation-media-cleanup-worker-cycle-v2-2026-11-30` → `feature/generation-private-ingestion-adapter-2026-11-30` | DEPENDENT; requires #59 |
| #60 | Atomic media asset commit proposal | `proposal/generation-media-asset-commit-2026-11-30` → main | DOC/PROPOSAL; reconcile with #59/#66 |
| #59 | Private generated media ingestion adapter | `feature/generation-private-ingestion-adapter-2026-11-30` → #57 branch | DEPENDENT; child of #57 |
| #58 | Owner-scoped jobs + transactional outbox proposal | `proposal/generation-jobs-outbox-postgres17-2026-11-30` → main | DOC/PROPOSAL; foundational contract |
| #57 | Private media API / validated upload | `feature/private-media-read-api-2026-11-30` → main | READY-CANDIDATE only after full storage round-trip/security tests |
| #55 | Reconcile generation quotes with finance | `design/atomic-generation-credit-reserve-2026-11-30` → #54 branch | DEPENDENT/NEEDS-WORK; compare against canonical finance ledger |
| #54 | Preserve legacy media compatibility | `fix/generator-media-legacy-compat-2026-11-30` → `feature/studio-generators-foundation` | DEPENDENT; test against live canonical schema |

### Общая интеграция, безопасность и финансовая архитектура (PR #2–23, #48–53, #56)
| PR | Содержание | Зависимость / base | Триаж |
|---|---|---|---|
| #56 | Supabase auth hardening | `security/auth-hardening-review-2026-11-30` → main | READY-CANDIDATE after auth regression suite |
| #53 | Production schema reconciliation audit | `audit/production-schema-reconciliation-2026-11-30` → main | DOC; compare with latest live snapshot |
| #52 | Generator backend contract test baseline | `integration/generators-current-main-2026-11-30` → main | READY-CANDIDATE for tests only after review |
| #51 | Finance/credit/provider-cost source of truth | `docs/finance-credit-source-of-truth-2026-11-30` → main | DOC/PROPOSAL; canonical finance reference |
| #50 | Canonical community data contract | `docs/canonical-community-data-contract-2026-11-30` → main | DOC/PROPOSAL |
| #49 | Centralize Supabase service-role headers | `integration/reconciliation-2026-11-30` → main | READY-CANDIDATE after secret-key regression tests |
| #48 | Owner Operations Office / Finance Guardian design | `docs/owner-operations-office` → main | DOC/PROPOSAL |
| #10 | Atomic AI budget admission | `feat/atomic-ai-budget-admission-2026-11-29` → #9 branch | DEPENDENT; isolate Pixel vs Kati budgets |
| #9 | Supabase secret API key headers | `fix/supabase-secret-key-headers-2026-11-29` → main | READY-CANDIDATE after provider/auth tests |
| #8 | Mainline security/release checkpoint | `audit/mainline-followup-2026-11-29` → main | DOC/AUDIT |
| #4 | Supabase REST auth compatibility | `fix/supabase-key-compat-2026-11-23` → main | OVERLAP with #9/#49; choose one canonical fix |
| #3 | Read-only finance/integrity audit | `audit/finance-integrity-foundation` → #2 branch | DEPENDENT; read-only audit, not runtime finance |
| #2 | Large security/reliability/finance integration bundle | `integration/clean-review` → main | NEEDS-WORK; do not merge wholesale; schema and global cap risks |
| #1 | Foundation audit and hardening | `audit/full-project-review` → main | AUDIT; harvest findings, not blanket merge |

### Сообщество, хранение, модерация (PR #11–21)
| PR | Содержание | Зависимость / base | Триаж |
|---|---|---|---|
| #21 | Atomic moderation and audit records | `fix/atomic-moderation-audit-2026-11-29` → #20 branch | DEPENDENT |
| #20 | Message self-delete participant ownership | `fix/atomic-message-self-delete-authorization-2026-11-29` → #19 branch | DEPENDENT |
| #19 | Read-only Storage rollout audit | `docs/storage-rollout-readonly-audit-2026-11-29` → #18 branch | DEPENDENT/DOC |
| #18 | Secure media upload API contract | `docs/media-upload-api-contract-2026-11-29` → #17 branch | DEPENDENT/DOC |
| #17 | Lock down legacy direct storage writes | `feat/lockdown-direct-storage-writes-2026-11-29` → #16 branch | DEPENDENT |
| #16 | Server-owned storage quota ledger | `feat/storage-quota-ledger-foundation-2026-11-29` → #15 branch | DEPENDENT |
| #15 | Media byte-signature validation | `feat/media-byte-signature-validation-2026-11-29` → #14 branch | DEPENDENT |
| #14 | Secure media upload validation foundation | `feat/media-upload-validation-foundation-2026-11-29` → #13 branch | DEPENDENT |
| #13 | Duplicate report cooldown | `feat/report-duplicate-cooldown-2026-11-29` → #12 branch | DEPENDENT |
| #12 | Atomic community action rate limits | `feat/community-action-rate-limits-2026-11-29` → #11 branch | DEPENDENT |
| #11 | Atomic DM rate limit | `feat/atomic-direct-message-rate-limit-2026-11-29` → #9 branch | DEPENDENT |

### Миникиностудия, персонажи, галерея и генераторы (PR #6–46)
| PR | Содержание | Зависимость / base | Триаж |
|---|---|---|---|
| #46 | Authenticated private image reference proxy | `feature/private-image-reference-proxy` → #45 branch | DEPENDENT |
| #45 | Scene cards → image/video generator handoff | `feature/mini-cinema-scene-generator-handoff` → #44 branch | DEPENDENT |
| #44 | Link scenes to saved characters | `feature/mini-cinema-scene-character-links` → #43 branch | DEPENDENT |
| #43 | Scene production cards | `feature/mini-cinema-scene-production-cards` → #42 branch | DEPENDENT |
| #42 | Cast saved characters into scenes | `feature/movie-scene-character-casting` → #41 branch | DEPENDENT |
| #41 | Character identity in prompts | `feature/character-prompt-continuity` → #40 branch | DEPENDENT |
| #40 | Character references in image/video generators | `feature/character-reference-to-image-video` → #39 branch | DEPENDENT |
| #39 | Private character library v1 | `feature/character-library-v1` → #38 branch | DEPENDENT |
| #38 | Saved gallery images as character references | `feature/reuse-saved-image-as-reference` → #37 branch | DEPENDENT |
| #37 | Save image generations into history | `feature/image-generation-history-link` → #36 branch | DEPENDENT |
| #36 | Private image version history | `feature/image-version-history` → #35 branch | DEPENDENT |
| #35 | Browse/manage personal collections | `feature/image-collection-browser` → #34 branch | DEPENDENT |
| #34 | Private image collections | `feature/personal-image-collections` → #33 branch | DEPENDENT |
| #33 | Private favorites | `feature/image-favorites` → #30 branch | DEPENDENT |
| #30 | Persistent personal gallery | `feature/persistent-image-gallery` → #29 branch | DEPENDENT |
| #29 | Fresh quotes and atomic image limits | `fix/image-quote-and-atomic-limits` → #26 branch | DEPENDENT; reconcile with finance |
| — | PR #28 is the Kati voice/emotion/presence roadmap (already listed in the Kati section above); no additional PR row. | — | Cross-reference only |
| #26 | Shared generator studio foundation | `feature/studio-generators-foundation` → #25 branch | DEPENDENT; base generator contract |
| #25 | Kati guest chat foundation | `feature/kati-guest-chat-foundation` → #24 branch | DEPENDENT; compare #32 |
| #24 | Unified AI generation pipeline | `feature/unified-generation-foundation` → main | READY-CANDIDATE only after API/provider contract tests |
| #23 | Durable generation jobs and billing lifecycle | `docs/generation-jobs-lifecycle-2026-11-29` → #22 branch | DOC/DEPENDENT |
| #22 | Connected generator studios architecture | `docs/generator-studios-architecture-2026-11-29` → #21 branch | DOC/DEPENDENT |
| #7 | Character Library foundation | `feature/character-library-foundation` → main | OVERLAP with #39 chain; compare before selecting |
| #6 | Protect movie sync on account switch | `fix/movie-sync-account-guards` → main | READY-CANDIDATE after account-switch regression test |

## 7. Предварительные дубли и места пересечения

Это не решение о закрытии PR, а точки обязательного сравнения diff:
- #25 и #32 — guest chat implementation/fix.
- #72 и #73 — explicit memory proposal vs implementation; #73 зависит от #71.
- #4, #9 и #49 — Supabase secret key/header compatibility.
- #7 и #39 — character library foundations.
- #30 и #33–38 — gallery/favorites/collections/version/reference chain; должны стать одной вертикалью, а не конкурирующими галереями.
- #58, #60, #62, #66 — generation job/outbox, asset commit, cleanup worker and atomic repository; выбрать согласованный lifecycle.
- #2, #3, #10, #51, #55 — финансовые основы и reconciliation; не создавать второй wallet/ledger/quote path.
- #54/#55 — media compatibility и финансовая оценка должны проверяться совместно, но оставаться разными concerns.

## 8. Целевая продуктовая архитектура

Пользовательские модули:
1. Главная / рабочее пространство.
2. Mini Cinema — сценарий, сцены, персонажи, постановка и кинопроизводство.
3. Image Studio.
4. Video Studio.
5. Audio Studio — музыка, речь, звуковые эффекты.
6. Character Studio — персонажи, аватары, 2D/3D.
7. Marketing Studio — реклама, презентации товаров, короткие ролики, социальные видео, обучение и коучинг.
8. Prompt Studio.
9. Video Editor — timeline, субтитры, эффекты, рендер и экспорт.
10. Media Library — личные материалы, коллекции, версии и references.
11. Кати — текстовый и голосовой компаньон.
12. Community — публикации, профили, комментарии, сообщения и модерация.
13. Owner Office — финансы, лимиты, расходы провайдеров, безопасность и операции владельца.

Общий backend-фундамент:
- единый auth/owner context;
- canonical project/scene/character/media IDs;
- provider adapters;
- durable jobs + transactional outbox;
- quote → reserve → execute → settle/refund;
- idempotency keys;
- isolated budgets and ledgers;
- private storage and signed access;
- observability, retries, cleanup and recovery.

## 9. План реализации и релизные ворота

| Этап | Что делаем | Приоритет | Критерий завершения |
|---|---|---|---|
| 0 | Разбираем ветки, PR и зависимости | Критический | Все 83 PR классифицированы по diff, parent/base и тестам; выбран порядок вертикалей |
| 1 | Закрепляем актуальную схему Supabase и миграции | Критический | Schema snapshot, migration ledger, RLS matrix, no legacy table assumptions |
| 2 | Доводим безопасность, авторизацию и ограничения | Критический | Auth/RLS/owner/abuse tests, fail-closed limits, admin protection |
| 3 | Завершаем приватную медиатеку и загрузку файлов | Высокий | Upload/read/delete, byte validation, owner isolation, quotas, cleanup |
| 4 | Объединяем библиотеку персонажей и сцены | Высокий | Create/edit/reference/cast/scene round-trip; continuity tests |
| 5 | Подключаем единую систему генераторов | Высокий | One provider contract, estimate/confirm, adapter tests, safe failure |
| 6 | Реализуем устойчивую очередь заданий и восстановление | Критический | Durable jobs, outbox, retries, idempotency, cancellation, recovery |
| 7 | Завершаем кредиты и финансовый учёт | Критический | Atomic reserve/settle/refund, ledger invariants, provider-cost reconciliation |
| 8 | Подключаем голосовую Кати | Высокий | STT→Kati→TTS conversation, interruption, privacy and latency tests |
| 9 | Развиваем рекламную и аватарную студию | Высокий | End-to-end short-form content workflow with avatar/voice/background |
| 10 | Доводим монтаж и экспорт | Высокий | Timeline editing, render job, export/download integrity |
| 11 | Тестируем сообщество, модерацию и Owner Office | Высокий | Reports, actions, audit trail, role gates, finance visibility |
| 12 | Нагрузочные, интеграционные и мобильные испытания | Критический | CI matrix, two-user isolation, concurrency, mobile smoke, backup/restore |
| 13 | Подготовка публичного запуска | Финальный | Release checklist, rollback, monitoring, support and privacy docs |

### Обязательные правила до production
- Ни одна роль не может читать/изменять чужие проекты, сообщения или private media.
- Цена и лимиты показываются до запуска платной генерации.
- Повтор запроса не приводит к двойному списанию или двойному выполнению.
- Неопределённый результат провайдера обрабатывается безопасно; резерв не теряется и не списывается дважды.
- Provider secrets остаются на сервере.
- Ошибка/отмена/timeout оставляют проверяемую запись и путь восстановления.
- Backup и restore проверены.
- Мобильный сценарий проверен на реальном устройстве.
- Rollback и monitoring подготовлены.

## 10. Следующие конкретные действия

1. На интеграционной ветке завершить этот реестр по полным diff всех 83 PR: changed files, conflicts, test evidence, commit ancestry, parent PR и migration impact.
2. Составить dependency graph; первыми рассматривать независимые безопасные исправления и schema/auth baseline.
3. Снять актуальный Supabase schema snapshot read-only и оформить migration ledger; не применять миграции.
4. Исправить PR #86: тесты должны использовать один согласованный fixture lifecycle; добавить явный запуск `tests/pixel_work_pg17_live_schema_compat.py` в workflow и добиться зелёного CI на актуальном SHA. Последний доступный failing run #46949841438 теперь разобран: шаги policy tests, создание fixture и live-schema compatibility прошли; SQL contract упал на повторной вставке двух synthetic `auth.users` (fixture уже создаёт их), поэтому concurrency test был пропущен. Исправление должно убрать повторное создание пользователей или сделать fixture ownership однозначным, затем повторить полный workflow.
5. Выбрать одну функциональную вертикаль для первой сборки — рекомендуется auth/security + private media API, поскольку медиатека нужна всем генераторам.
6. После каждого этапа обновлять статус PR и acceptance evidence.




### Canonical code slice PR #89 — Supabase REST headers
- Создана отдельная ветка `integration/supabase-rest-header-slice` от канонического integration branch и draft PR #89 в base `integration/canonical-studio-assembly` (не в main).
- Перенесены только 8 ожидаемых файлов из предпочтительного PR #49: общий helper, пять сервисов, unit tests и backend workflow. PR diff сверён: ровно эти 8 файлов.
- На head `1908efb3f8cfd074f7f60ebc3aeddad07149f3e3` оба CI запуска #47042309603 и #47042292355 завершились success: установка полных зависимостей, compileall и полный backend unit test suite.
- PR #89 остаётся draft; после последующих обновлений audit на canonical branch GitHub сейчас показывает `mergeable=false` (base branch продвинулся на два документационных commits). CI на исходном head зелёный, но перед интеграцией в canonical нужно обновить branch relation и повторно проверить diff/checks. В main не переносить без отдельного review/approval.

## 13. Stage 1 — read-only live Supabase schema reconciliation (target project, 2026-12-03)

Проверка выполнена в целевом проекте `kpfhliahuhdwskldilrl` (PWA Studio Cr AI, eu-central-1). Зеркальный проект не затрагивался. Все запросы в этом этапе были SELECT/read-only; никаких миграций, grants, policy updates или storage writes не выполнялось.

### Подтверждённая структура
- В `public` найдено 19 таблиц; RLS включён на всех 19.
- Подтверждены актуальные имена рабочих таблиц: `projects`, `scenes`, `media_assets`; legacy `studio_projects/studio_scenes/studio_media` не используются как canonical schema.
- Дополнительные текущие таблицы включают `characters`, `voice_profiles`, `assistant_conversations`, `assistant_messages`, `ai_usage`, `user_reports`, `user_suspensions`, `admin_audit_log`, community/DM tables и `kati_realtime_voice_usage`.
- Bucket `studio-media`: private, 100 MiB configured limit, разрешены image/audio/video типы. Bucket `studio-exports`: private, 1 GiB, разрешены MP4/QuickTime/MP3/WAV/SRT. Для `studio-media` есть owner-folder RLS policies на SELECT/INSERT/UPDATE/DELETE; для `studio-exports` прямые пользовательские policies не обнаружены (похоже на server-only design; подтвердить контрактом экспорта).
- Совместимость PR #57 с Storage подтверждена по конфигурации bucket: его разрешённые MIME types совпадают с `studio-media.allowed_mime_types`; API upload limit 50 MiB ниже Storage limit 100 MiB. Путь `owner_id/uploads/<uuid>.<ext>` соответствует текущей owner-folder policy (первый сегмент имени объекта = `auth.uid()`). Metadata RLS также ограничивает owner_id. Это подтверждение конфигурационной совместимости, не замена тесту полного upload/download с реальным JWT.
- 4 таблицы с RLS без policy: `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, `user_suspensions`. Это не публичная дыра: проверка table grants показала отсутствие доступа anon/authenticated; доступ ограничен postgres/service_role (в соответствии с backend-managed data model).

### Критический migration baseline gap
- `supabase_migrations.schema_migrations` в целевом проекте отсутствует; Supabase MCP также возвращает пустой migration list.
- В GitHub на main найдены 12 migration files, но два файла имеют один и тот же prefix `0005`: `0005_cloud_projects_and_storage.sql` и `0005_moderation_admin.sql`.
- Поэтому автоматическое применение migration chain сейчас запрещено: нет надёжной applied-history, duplicate prefix может ломать упорядочивание/сверку, а часть schema могла создаваться вручную.
- Следующий шаг: собрать schema baseline из read-only catalog и сопоставить каждую migration с фактическим состоянием; затем оформить baseline/repair plan отдельно. Не запускать `db push`, `apply_migration` или повторное применение существующих SQL.

### Security advisor findings (не меняли)
- Advisor отмечает leaked-password protection выключенной. Рекомендуется включить после отдельного согласования в Auth settings.
- Advisor помечает `handle_new_user()` и `rls_auto_enable()` как SECURITY DEFINER с PUBLIC EXECUTE. Read-only проверка показала, что первая — trigger function на `auth.users`, вторая — event-trigger function `ensure_rls`; обычные роли не имеют CREATE на public. Это не доказательство эксплуатируемого RPC endpoint, но стоит явно отозвать лишний PUBLIC/anon/authenticated EXECUTE в проверенной миграции, сохранив trigger/event-trigger execution.
- `is_admin()` — SECURITY DEFINER, но EXECUTE только у authenticated/service_role; функция без параметров проверяет `auth.uid()` против текущего профиля и используется RLS. Не удалять её без перепроектирования policy.
- 4 таблицы без policies остаются закрытыми для anon/authenticated по grants; не добавлять широкие policies только ради устранения INFO advisor.

### Performance advisor findings (не меняли)
- 18 RLS policies повторно вычисляют `auth.uid()` на каждую строку; рекомендуемая оптимизация — `(select auth.uid())` после тестов.
- 8 FK constraints без covering indexes (включая admin audit target, assistant messages user, DM sender, media_assets project, reports и suspensions). Добавлять индексы только после проверки существующих индексов и нагрузки.
- Дублирующиеся permissive policies на `projects` и `profiles`; особенно на `projects` две ALL policies выражают один owner check. Свести к одному policy после regression tests.
- 12 неиспользованных индексов отмечены advisor; не удалять сейчас — проект малонагружен, отсутствие использования пока не доказывает ненужность.

### Итог этапа 1
- Live schema snapshot подтверждён, основные сущности согласуются с архитектурой студии.
- Migration history отсутствует и дублирующийся prefix 0005 делает migration baseline главным блокером перед любыми schema changes.
- Все текущие данные и настройки оставлены без изменений.

## 12. Diff-level review: security/auth and private media (обновлено 2026-12-03)

### PR #56 — Supabase JWT hardening
- Изменения: ограничение bearer-токена 8192 символами; JWKS timeout/cache; обязательные claims `exp/sub/iss/aud/role`; проверка `role=authenticated`; UUID subject canonicalization; тесты.
- Предварительная оценка: сильный security-кандидат, но не готов к интеграции без проверки реальных access tokens целевого Supabase (ES256/RS256, claim role, формат sub), теста owner UUID с конфигурацией и полного CI. Workflow запускает весь `backend/tests`, но устанавливает только минимальный набор зависимостей — проверить, что этого достаточно для всего набора.
- CI PR #56 run #46425884802 на head `68e983ab2502d6c94feb2f7117b392b3a5626d10` прошёл полностью: auth unit tests, JS/Python syntax и проверка UI элементов Кати — success.
- Статус: CI-GREEN, но NEEDS-LIVE-JWT-COMPATIBILITY-TEST; не merge-ready до подтверждения на целевом проекте и проверки `OWNER_USER_ID`.

### PR #57 — Private media vertical
- Это не маленький API PR, а большая вертикаль: upload/list/read/download, frontend, лимит тела запроса, удаление/outbox/worker, PostgreSQL tests и большой пакет архитектурных/security-документов.
- Положительное: backend определяет владельца из JWT; upload проверяет размер и file signature, использует случайный storage path; download делает owner-scoped lookup и проксирует private object без выдачи signed URL браузеру; есть body limit middleware и lifecycle tests.
- Обязательная проверка до интеграции:
  1. Полный путь upload → media_assets → private Storage → list/read/download/delete; проверить cleanup/rollback при сбое между Storage и metadata.
  2. Совместимость миграций/политик с фактическими bucket limits и текущей таблицей `media_assets`; не применять предложенные миграции автоматически.
  3. Проверить project ownership, MIME/signature edge cases, multipart без Content-Length, streaming timeout/disconnect и корректное закрытие upstream.
  4. Сверить три workflow: сейчас они привязаны к конкретным feature branches/разным PR base filters, что может приводить к пропуску тестов на итоговой интеграционной ветке.
  5. Проверить, что все media endpoints и frontend используют единый API prefix и не конфликтуют с существующим app.js.
- Статус: HIGH-VALUE, но SPLIT-BEFORE-INTEGRATION; отдельные upload/read/delete slices должны пройти самостоятельные проверки. Не переносить PR целиком.

### PR #9 и #49 — общий Supabase REST helper
- Сравнение changed-file lists: одинаковые 8 путей; обе реализации добавляют `service_role_headers` и заменяют дублированные заголовки в messaging/moderation/notifications/profiles/usage.
- Основная логика helper совпадает: opaque `sb_secret_*` только в `apikey`; JWT-shaped legacy key также в `Authorization: Bearer`; опциональный Prefer.
- Отличия главным образом в CI: #9 — unittest с минимальными зависимостями; #49 — установка backend requirements + pytest/compileall, но workflow триггеры/ветки тоже нужно проверить на переносимость.
- Решение: считать конкурирующими вариантами одного изменения, не интегрировать оба. Предварительный предпочтительный кандидат — реализация helper из #9/#49 после сравнения точных commits и проверки всех сервисов, особенно upload/download services, которые пока имеют собственные header helpers.
- Статус: DUPLICATE/OVERLAP; выбрать один канонический commit и добавить тесты для secret/JWT/blank key и всех вызовов.


### Дополнительная проверка PR #57: upload guard и состояние ветки
- Обнаружено: middleware body limit сравнивал URL с константой `/api/media/upload`, хотя FastAPI route строится из конфигурируемого `settings.api_prefix`. При нестандартном префиксе защита не срабатывала бы на фактическом upload route.
- Исправлено в ветке PR #57: middleware принимает `upload_path`, приложение передаёт путь из `settings.api_prefix`, добавлен unit test для нестандартного префикса. Добавлен `workflow_dispatch` в Private media API tests.
- Новый PR #57 head `8004a30f4785e6ca4954d8de3863eaae04c3b25e` прошёл CI: `media-api`, `postgres-invariants` и `Проверка Кати` — success. GitHub сейчас показывает `mergeable=true`.
- Compare `main...feature/private-media-read-api-2026-11-30`: ветка отстаёт от main на 1 commit и ahead на 145 commits. Несмотря на mergeable=true, это большой stacked diff. Нужна отдельная проверка dependency chain и выделение минимальных срезов; не переносить весь PR целиком и не выполнять автоматический rebase без diff review.


### PR #9 vs #49: exact overlap comparison
- Compared all five service implementations: `messaging_service.py`, `moderation_service.py`, `notification_service.py`, `profile_service.py`, `usage_service.py` are byte-identical between the two branch heads.
- `supabase_rest.py` implements the same behavior in both; differences are documentation comments only. `test_supabase_rest.py` is byte-identical.
- Workflow differs materially: #9 runs unittest without installing the complete backend requirements; #49 installs `backend/requirements.txt` + pytest, compiles backend and runs the full pytest suite. Both branches have green recorded CI, but #49 has stronger validation.
- Preliminary decision: prefer PR #49 as the canonical Supabase header change; mark #9 as duplicate/superseded, do not merge both. Before integration, verify no consumers remain with duplicate hand-built headers and consolidate the media upload/download helper introduced by #57.

### Проверка CI PR #86
- Установлено по job logs: no-provider policy tests, disposable fixture creation и live-schema compatibility test прошли.
- SQL contract остановился на первой вставке: synthetic users создаются предыдущим шагом `pixel_work_pg17_live_schema_compat.py`, а contract повторно вставлял те же UUID → duplicate primary key. Исправление уже внесено в PR #86: повторная вставка удалена из contract; workflow дополнен `workflow_dispatch`. Новый head `bd4470242840ebc63013ccae0ab5c65ac6a78f2f`. Исправление подтверждено двумя успешными GitHub Actions runs #47041776621 и #47041771444 на head `bd4470242840ebc63013ccae0ab5c65ac6a78f2f`: policy tests, fixture creation, live-schema compatibility, PostgreSQL 17 contract и concurrency race test прошли. Это только disposable PG17 test evidence, не production readiness; PR #86 остаётся draft из-за stacked dependency chain.
- Исправление: единый владелец fixture lifecycle (предпочтительно создавать synthetic users только в fixture, а contract не должен дублировать их), затем повторить весь workflow и проверить race test. Это тестовая среда PostgreSQL 17; никакого подключения к Supabase нет.

## 11. Что сделано при закреплении аудита

- Создана ветка `integration/canonical-studio-assembly` от проверенного `main` SHA.
- README обновлён: описывает реальный статус, ограничения, канонические правила интеграции и план запуска.
- Этот документ предназначен стать единым реестром аудита и интеграции.
- Последний commit канонической ветки `4c18b7dd41d5aa343362dc87a9f6923323c50771` получил успешный GitHub Actions run #47041377933 («Проверка Кати»). Это подтверждает только документационный commit, не продуктовые end-to-end тесты.
- Draft PR #88 остаётся открытым; изменений в `main` нет.
- PR #86 остаётся draft и не проходит контрактный этап: точная причина — повторная вставка synthetic users в `tests/pixel_work_pg17_contract.sql`; concurrency race test ещё не запускался в failing run.
- Изменения пока не объединены в `main`; Supabase, Render и production не затрагивались.

---
*Документ — живой реестр. После просмотра diff и выполнения тестов предварительные категории PR необходимо заменить на окончательные статусы с датой и ссылкой на CI evidence.*

## Дополнительный diff-level review — 2026-12-03 (PR #56 и #89)

### PR #56 — Supabase Auth hardening
- Проверен полный patch трёх файлов: `.github/workflows/kati-checks.yml`, `backend/app/services/auth.py`, `backend/tests/test_auth.py`.
- Положительное: лимит bearer-токена 8 KiB до JWKS-запроса; JWKS timeout 5 секунд и обновление кэша; проверка `role=authenticated`; закреплены issuer/audience/algorithms; `sub` должен быть каноническим UUID; добавлены негативные тесты.
- Зависимости совместимы с диапазоном проекта: `PyJWT[crypto]>=2.10,<3.0`; используемые параметры `PyJWKClient` доступны в поддерживаемой версии.
- Тесты PR проверяют поведение через mock JWT, но не доказывают совместимость с фактическим JWT из целевого Supabase и не подтверждают, что production `OWNER_USER_ID` настроен на UUID владельца.
- Решение: оставить PR #56 draft. Перед интеграцией выполнить безопасную проверку структуры реального пользовательского JWT без публикации/логирования самого токена и отдельно сверить owner UUID с владельцем проекта. Не менять Render env и секреты в рамках этого этапа.

### PR #89 — Supabase REST header slice
- Повторная проверка показала, что PR #89 остаётся draft и его base SHA отстаёт от текущей канонической ветки; GitHub в текущем снимке сообщает mergeable=true, но это само по себе не доказывает отсутствие смысловых конфликтов.
- Сравнение пяти сервисов с канонической веткой выявило расхождения в содержимом помимо простого совпадения файлов. Поэтому переносить их целиком поверх canonical нельзя: это может затереть уже внесённые изменения.
- Три файла отсутствуют в canonical и могут быть кандидатами на перенос после отдельной проверки: `backend/app/services/supabase_rest.py`, `backend/tests/test_supabase_rest.py`, `.github/workflows/backend-unit-tests.yml`.
- Следующий безопасный шаг — ручной минимальный diff: перенести общий helper и тесты, затем точечно подключить helper к актуальным версиям пяти сервисов, сохраняя существующую бизнес-логику; повторно прогнать backend unit tests и Kati checks.
- Никакие PR не объединялись; Supabase, Render, production и secrets не изменялись.

## Supabase migration reconciliation — 2026-12-03

Read-only review of all 12 SQL migration files and the target project's live catalog is documented in [MIGRATION_RECONCILIATION_READONLY_2026-12-03.md](MIGRATION_RECONCILIATION_READONLY_2026-12-03.md).

Key decision: **migration execution remains blocked**. The migration listing is empty and no migration-history relation was found, but the live database contains 19 populated/RLS-enabled public tables and several objects not explained by the 12 files. Migration 0001 creates obsolete `studio_*` tables; the two 0005 files collide; 0002 and 0005 have conflicting Storage bucket/policy settings. Live `studio-exports` has no direct user policies, which must not be widened accidentally.

Next: obtain a schema-only catalog snapshot, trace provenance of the extra live objects, build statement-to-catalog equivalence matrix, then design and test a baseline on a disposable project. No SQL, DDL, DML, migration repair, or production setting was changed.

Cross-branch provenance check added: PR #2's `integration/clean-review` carries a separate 98-file migration sequence through `0098`, but early generation migrations still depend on legacy `studio_*` tables absent from the live canonical schema. PR #2 is draft/unmergeable and must not be merged or replayed as a batch. The Storage subsystem ledger `storage.migrations` exists, but it is not the application's migration ledger. Details are in the migration reconciliation report.


## Live schema provenance follow-up — 2026-12-03

A read-only object-level comparison now records partial and conflicting migration matches, including the live `projects` default drift, unattributed `scenes`/`studio_prompts`/`voice_profiles`/`kati_realtime_voice_usage`, the structural match of `characters` to feature-branch migration 0012, and the incompatible `media_assets` definitions in feature migrations 0012 vs 0013. See [LIVE_SCHEMA_PROVENANCE_READONLY_2026-12-03.md](LIVE_SCHEMA_PROVENANCE_READONLY_2026-12-03.md). Migration execution remains blocked; no production changes were made.


### Provenance follow-up update

The live schema provenance report now includes exact live constraints and RLS policies, plus deeper comparison of PR #1, PR #7 and PR #39 migration definitions. Key correction: live `characters` matches the core columns of PR #7 migration 0012, but live `media_assets` lacks the `character_id` and composite owner FK that migration would add; PR #39 creates a different `studio_characters` model and is not the source for live `characters`. `scenes`, `studio_prompts`, `voice_profiles` and `kati_realtime_voice_usage` remain unattributed. Do not apply either character-library migration chain to production.


## Reproducible catalog snapshot and PostgreSQL 17 fixture plan — 2026-12-03

A fresh read-only catalog capture is recorded in [LIVE_CATALOG_SNAPSHOT_AND_PG17_FIXTURE_PLAN_2026-12-03.md](LIVE_CATALOG_SNAPSHOT_AND_PG17_FIXTURE_PLAN_2026-12-03.md). It records 19 public tables, 151 columns, 89 constraints, 48 indexes, 19 RLS policies, three triggers and six public functions, with no application row contents. All 19 public tables have RLS enabled. The report also records core creative table definitions, current policy/grant observations, and Storage bucket boundaries.

PR #86 already supplies a disposable PostgreSQL 17 runner for Pixel Work's own contract; its small creative-context schema is not a full live-schema replica. The new plan explicitly keeps that fixture unchanged and calls for a separate synthetic creative-core fixture in a separate test-only branch. The production database was queried read-only; no SQL writes, migrations, Storage changes, secrets, Render settings, or deployments occurred. Migration execution remains blocked pending provenance and history reconciliation.


## Creative-core PostgreSQL 17 fixture — Stage 1 CI success (2026-12-03)

PR #90's dedicated PostgreSQL 17 workflow completed successfully: run [47055698010](https://github.com/Lina1209/pwa-studio-creative-ai/actions/runs/47055698010), commit `107a7e0a0399dba1674fcdb9409ef504c009003d`. Schema creation and owner-isolation/RLS contract checks passed for the seven-table synthetic creative-core fixture. This is a bounded test result only, not full live-schema parity or production readiness.

A second metadata-only catalog capture recorded all 151 public columns, 89 constraints, 19 RLS policies and role/table grants. Stage-2 coverage is planned for assistant history, community/DM, moderation, notifications, usage/audit and Kati voice quota. The new report [PG17_CREATIVE_CORE_STAGE1_CI_AND_STAGE2_PLAN_2026-12-03.md](PG17_CREATIVE_CORE_STAGE1_CI_AND_STAGE2_PLAN_2026-12-03.md) documents exact security boundaries and sequencing. PR #90 remains draft and unmerged. No production changes were made.


## Authentication hardening — compatibility and release gates (2026-12-03)

PR #56 (`security/auth-hardening-review-2026-11-30`) adds meaningful protections: an 8 KiB bearer-token cap before JWKS lookup, bounded JWKS timeout/cache, required `role=authenticated`, pinned issuer/audience/algorithms, and canonical UUID validation for `sub`. Its unit suite uses mocked JWKS and mocked JWT decoding; this proves application branching, not compatibility with the target project's active signing-key configuration.

**Critical compatibility gate:** the implementation currently allows only `ES256` and `RS256` and obtains keys from the asymmetric JWKS endpoint. Supabase documents that the JWKS endpoint contains asymmetric public keys and returns no keys when the project is still using legacy symmetric HS256 signing. Therefore, before adopting PR #56, verify in the target project's Auth → JWT Signing Keys settings that the active and any still-trusted previous signing keys are asymmetric and discoverable, and confirm the corresponding `kid` values are served by JWKS. Do not assume this from a successful mocked test. Do not add HS256 by reusing or exposing the legacy JWT secret as a shortcut.

**Owner identity gate:** the PR deliberately preserves `OWNER_USER_ID` and a transitional `OWNER_EMAIL` fallback. The actual production `OWNER_USER_ID` value has not been independently verified in this audit, and no Render environment variable or secret was read or changed. Before owner/admin authorization is accepted, confirm the configured immutable UUID against the intended Supabase Auth user through an authorized private procedure; never place the JWT, service-role key, or other secret in chat, logs, GitHub issues, or source control. If the UUID is not configured, the email fallback remains a release risk and must be treated as transitional.

**Additional validation gates before production adoption:**
1. Privately verify one fresh, ordinary authenticated user access token end-to-end against the active signing key; do not share the token itself.
2. Verify a service-role token is rejected as a user session, and confirm admin routes return 403 for a non-owner and 200 only for the confirmed owner.
3. Confirm JWKS rotation behavior: current and still-trusted previous keys work; revoked keys stop working within the documented cache window.
4. Confirm the backend's actual PyJWT version supports the configured JWKS timeout/cache options; the PR's dependency range is `PyJWT[crypto]>=2.10,<3.0`.
5. Keep the owner identity source immutable; do not rely on mutable email when the UUID is available.

**Decision:** PR #56 remains draft. Its code-level hardening is promising, but it is not production-ready until the active signing algorithm/JWKS and owner UUID are verified. No production resources or secrets were accessed or modified for this review.


---

## Integration progress update — 2026-12-03 (current checkpoint)

### Canonical branch consolidation completed

The canonical integration branch remains `integration/canonical-studio-assembly`. The following reviewed PRs were merged into this branch (not into `main`):

| PR | Integrated vertical | Exact-head evidence |
|---|---|---|
| #91 | Admin-route authorization contract and owner smoke-test runbook | CI passed; mocked owner/creator/missing-token contract only |
| #92 | Creative-core PG17 synthetic contracts: all 19 table names, owner/participant privacy, selected grants, private Storage boundary, triggers and Kati quota | PG17 CI passed on exact restaged head |
| #93 | Shared Supabase REST headers for legacy JWT service-role and opaque secret keys; surgical adoption in messaging, moderation, notifications, profiles and usage services | Backend unit suite and compileall passed on exact head |
| #94 | Kati identity (Кати / Катарина and accepted variants) plus bounded chat context (12 turns / 16,000 characters) | Kati checks, backend unit tests and admin authorization contract all passed on exact head |
| #95 | Consolidated design/audit documents for abuse controls, Supabase Auth, TTS provider strategy and Pixel Work | Backend unit tests and admin authorization contract passed on exact head |

### Superseded duplicate branches closed

- #89 was replaced by #93; stale service copies were not merged.
- #90 was replaced by #92; the restaged test suite was merged.
- #47 and #71 were replaced by #94.
- #67, #74 and #75 documentation branches were replaced by #95.
- #91, #92, #93, #94 and #95 are merged into canonical; none is merged into `main`.

### Current integration priorities

1. **Authentication hardening (#56):** retain as blocked pending verification of the target Supabase JWT signing algorithm/JWKS compatibility and private owner UUID alignment. Existing registration/login and owner/creator/guest user-flow testing is already recorded; do not ask the owner to repeat it. Do not read Render secrets or change auth configuration as a workaround.
2. **Private media vertical (#57):** keep isolated until a safe staging Storage roundtrip, rollback/orphan verification, quotas/rate limits, moderation/publishing controls and frontend cutover are reviewed. Its existing CI is not proof of real Supabase object upload/download.
3. **Generation jobs and media ingestion (#58–66):** preserve the dependency chain. Reconcile job/outbox schema, owner-scoped APIs, atomic media ingestion and cleanup before transferring a complete vertical; do not merge stacked PRs independently.
4. **Pixel Work (#76–86):** preserve its distinct task/budget admission model. Its PG17 fixture is synthetic; integrate the complete tested vertical only after reconciling the branch chain and live-schema compatibility. Do not treat usage telemetry as a wallet or budget ledger.
5. **Abuse controls (#67 design now documented here):** choose and price a shared atomic store before implementing runtime rate limiting. Do not use process-local counters or hot-path Supabase writes as a substitute.
6. **Kati voice/TTS:** use the provider-neutral strategy as a decision record; no provider or voice is considered production-verified until Russian voice audition, account/region/price/license checks and an end-to-end consent-based test pass.

### Current release boundary

- Canonical branch is a review/integration workspace, not a production release.
- PR #88 remains the documentation checkpoint from canonical to `main`.
- No feature bundle has been merged into `main`; no production Supabase migrations/writes, grants, RLS changes, Storage mutations, Render changes, secrets access, provider spending or deployment occurred in this checkpoint.
- Synthetic PostgreSQL tests, mocked API contracts, configuration comparisons and prior UI scenario tests must remain clearly distinguished from live production acceptance evidence.


### Duplicate source closure addendum — 2026-12-03

After PR #93 landed, the original Supabase REST header source branches PR #9 and PR #49 were also closed as superseded. The canonical implementation is now the helper in `backend/app/services/supabase_rest.py`, its unit tests, and the five updated backend services in the canonical integration branch. Do not reopen or merge either duplicate source PR unless a new regression is discovered.


### Canonical integration CI checkpoint — 2026-12-03

After merging PRs #91–#95 and enabling push checks on the canonical branch, the integrated canonical head `89010502a273eec0e997615f3d01c2eea0e49167` completed all five GitHub Actions checks successfully:

- Creative-core PostgreSQL 17 stages 1–4 — success.
- Kati JavaScript/Python/UI checks — success (two event runs).
- Backend compileall and full backend unit suite — success (two event runs).

This is the first combined CI checkpoint for the assembled canonical branch. It validates the current repository code and synthetic fixtures together; it does not prove live production JWT, Storage HTTP roundtrip, provider generation/TTS, or production deployment acceptance.


### Private media backend vertical — PR #96 integrated

PR #96 was squash-merged into the canonical integration branch at `ad396753c8b2fe2134d1af4bfb899724f16c43a9`.

Included: owner-scoped media list/detail/download routes, backend-proxied upload, private Storage path checks, 50 MiB file limit, bounded multipart middleware, metadata redaction, deletion-visibility filtering, and reuse of the canonical Supabase REST header helper. Focused CI run #47063514807 passed on exact head `a5b674ab9414e582e166e1a7c385954415d898ce` (30 focused tests; all passed).

PR #57 remains a draft source for its frontend Media Library changes and deletion lifecycle work. Its large UI diff was not copied wholesale because it predates newer canonical UI changes. No live Supabase/Storage roundtrip was performed; this backend slice remains subject to the staging and abuse-control gates in `docs/PRIVATE_MEDIA_CANONICAL_BACKEND_SLICE_2026-12-03.md`.


### Private Media Library + Mini Cinema frontend — PR #98 integrated

PR #98 was squash-merged into the canonical integration branch at `fa747702ae410a26ad03f334042f98c52cd20223`.

The frontend now replaces the empty Media Library placeholder with authenticated list/upload/preview/download controls that call only the backend proxy. It includes media-type and project filters, filename search, sorting, pagination, account-switch request invalidation, and object-URL cleanup. Mini Cinema stages can attach existing library assets by ID; references and minimal display snapshots are saved for both drafts and completed stages.

Exact-head checks on PR #98 all passed:
- Kati JavaScript/Python/UI checks.
- Focused private-media backend + frontend contract suite.
- Full backend unit tests and compile.
- Admin authorization contract.

The focused frontend contract test verifies required library controls, backend-only media routes (no direct Storage URL helper), stale request cancellation/object URL cleanup, and persistence of media assignments in both draft and completion handlers.

### Media integration remaining gates

The private media backend and frontend are now assembled in canonical, but this is not yet a production release:
- Real isolated-staging Supabase Storage upload/list/download roundtrip with two users and cross-owner denial remains unperformed.
- Failed metadata insert compensation/orphan verification must be exercised against staging.
- Upload quotas and shared atomic rate limiting are not implemented.
- Malware/media inspection, moderation approval and public publishing remain disabled/not implemented.
- Legacy browser-side direct writes to media tables/Storage must be audited before any permission cutover.
- The deletion outbox/worker from PR #57 is intentionally not integrated; its schema and lifecycle require separate reconciliation and isolated PostgreSQL acceptance before use.

PR #57 remains a draft source for deletion lifecycle/worker artifacts only. PR #97 was closed as a stale-base duplicate of PR #98. Neither PR #96 nor #98 was merged into `main`.


### Deletion worker readiness audit — PR #99 integrated

PR #99 was squash-merged into canonical at `ad032e09abeec479466d39c494655a5d5505339c`. The detailed review is in `docs/PRIVATE_MEDIA_DELETION_WORKER_READINESS_AUDIT_2026-12-03.md`.

Decision: the old PR #57 deletion/outbox prototype is **not ready for integration or activation**. Key blockers:
- Current media API hides deletion using a JSON metadata predicate, while the proposed schema uses a dedicated status column/lifecycle table; these are inconsistent sources of truth.
- No durable owner-derived deletion request route/RPC/repository atomically hides the asset and creates exactly one outbox event.
- The PostgreSQL adapter is hardcoded to the disposable fixture schema and its `object_path` name, not the audited live `media_assets.storage_path` contract.
- Prototype stores raw lease tokens despite the hash-only security contract.
- Operator-action failures lack pause/alert behavior; concrete Storage client, worker process, scheduler, lease renewal, kill switch and operational metrics are absent.
- Synthetic tests do not verify Supabase Auth roles/RLS/grants or real Storage DELETE behavior.

The old PR #57 has been closed after backend API and frontend functionality were integrated via #96/#98. Its deletion prototype remains historical source only. The next safe step is schema/RPC design against a reconciled disposable staging baseline, not enabling the existing worker.

### Runtime dependency correction

The canonical backend requirements now explicitly include `python-multipart`, required by FastAPI's multipart `UploadFile` route at application import/runtime. The admin authorization contract and full backend CI both passed after this dependency was added.

### Current private media state

- PR #96: backend API slice — merged to canonical.
- PR #98: Media Library + Mini Cinema asset references — merged to canonical.
- PR #99: deletion-worker readiness audit — merged to canonical.
- PR #57: closed as a superseded stacked source branch.
- No media deletion endpoint/worker, production migration, quota limiter, moderation/publishing workflow, real staging Storage roundtrip, Render worker or deployment is active.


## 7. Повторный проход после снимка: интеграция и проверки

**Текущая рабочая линия:** `integration/canonical-studio-assembly`. На момент этого обновления ветка содержит последние интеграционные коммиты до `dfbafefdfd43df242f11d181c8efad5364546646`. Сравнение с `main` показывает diverged history: integration на 329 коммитов впереди и на 4 позади относительно общего предка `3274c19184e7d23362423cd8773feb047392d3aa`. Не выполнять массовый merge/перебазирование вслепую; четыре новых main-коммита и пересекающиеся файлы проверять отдельно.

### 7.1 Подтверждённые объёмы

- GitHub показывает 65 открытых PR и 118 веток. Это не означает, что все 65 PR независимы: многие являются stacked PR и зависят от родительских feature/doc веток.
- PR #88 остаётся единым черновым release-gate в `main`; он не объединён.
- PR #2 остаётся крупным (273 файла по описанию) и merge-conflicted; использовать его как источник решений, не переносить целиком.
- PR #111 — небольшой Kati voice-cancellation fix относительно своей экспериментальной базы, но его исходная ветка содержит отдельный голосовой стек. Не переносить всю ветку в canonical assembly.

### 7.2 Durable generation и финансы — повторная проверка

В канонической ветке уже есть последовательность предложенных (не production-applied) контрактов: customer wallet → atomic generation admission → encrypted payload → outbox worker → generation settlement → generation reconciliation.

- Workflow PG17 run #144 дошёл до нового reconciliation test и выявил загрязнение fixture: после предыдущих шагов оставались pending `generation.submit` события, поэтому тест захватывал старую задачу.
- Исправлена только изоляция disposable fixture: перед тестом reconciliation закрываются оставшиеся pending `generation.submit` и `generation.reconcile` события.
- Повторный workflow PG17 run #145 завершился **SUCCESS**; все шаги wallet, atomic admission, encrypted payload, outbox, settlement и reconciliation прошли.
- Этот результат относится только к синтетическому PostgreSQL 17 CI. SQL в `supabase/proposed/` не применялся к live Supabase; реальные provider calls, capture/refund и workers не включались.

### 7.3 Pixel Work — что проверено и что уже перенесено

- Текущий head PR #86 (`bd4470242840ebc63013ccae0ab5c65ac6a78f2f`) имеет успешный PostgreSQL 17 workflow: no-provider policy tests, live-schema compatibility fixture, SQL contract и concurrency race. Проверка конкурентности: 8 параллельных попыток, ожидаемо 4 допуска и 4 отказа с согласованными балансом/резервами/ledger/outbox. Только синтетическая база.
- PR #87 остаётся документацией/readiness gate; он не создаёт runtime Pixel и не применяет миграции.
- В canonical integration перенесены только безопасные Python-модули планирования `work_policy.py`, `work_dispatcher.py` и их unit tests. Они создают `planned_not_queued`, разрешают только read_repository/search_web/analyze_files и не подключены к FastAPI, Supabase, LiteLLM, GitHub write или внешним инструментам.
- На commit `b86cbb6d71e5cdabda9ae365133995a8a1f1918b` Backend unit tests (#557), Backend contract tests (#268), Kati, Admin authorization и Private media workflows завершились SUCCESS.
- В canonical branch также сохранены Pixel PG17 fixture/contract/concurrency tests и отдельный workflow. Они остаются тестовыми артефактами; отдельный запуск на canonical head требует ручного workflow dispatch, поскольку коммиты интеграционного приложения не всегда запускают этот workflow автоматически.
- **Не готово:** Pixel runtime/API, реальный durable Pixel budget ledger, task worker, provider/tool adapters, реальный settlement. Текущая тестовая схема — не production migration. Перед runtime нужно решить, является ли Pixel budget единым studio operating account или аккаунтом на пользователя; отделить `requested_by` от владельца budget account и не полагаться на `auth.uid()` внутри service-role RPC без подтверждённого user-claim handoff.

### 7.4 Kati voice — статус без преувеличения

- Текущая canonical frontend не содержит `stopKatiRealtime`; значит realtime voice implementation не следует считать интегрированной.
- PR #111 CI проверяет отмену старта/освобождение busy-lock и stale microphone stream, но это исправление относится к отдельному voice feature stack. Сначала нужно проверить и перенести совместимую голосовую вертикаль, затем применить fix и тест.
- Текстовый чат Кати остаётся независимым и не должен зависеть от доступности Pixel или voice provider.

### 7.5 Новые запреты на интеграцию целиком

- Не переносить PR #2, PR #24/#26 и генераторную ветку целыми пакетами: их модели jobs, schema, provider calls и billing не совпадают с текущей canonical durable pipeline.
- Не объединять Pixel budget с customer wallet или Kati usage telemetry. Нужен отдельный Pixel account namespace/ledger и отдельная книга фактических расходов.
- Не включать платные provider calls, auto top-up, payments/refunds, workers, live migrations, Render deploy или production settings в рамках этой интеграционной фазы.

### 7.6 Следующий порядок

1. Продолжить diff-level triage оставшихся 65 PR и 118 branches; сначала определить parent/base chain, затем выбрать минимальные файлы/коммиты, а не переносить ветки wholesale.
2. Зафиксировать Pixel как единый studio-wide operating account (решение принято в `docs/PIXEL_WORK_BUDGET_ACCOUNT_SEMANTICS_2026-12-03.md`), отдельно от пользовательских кредитов и бюджета Кати. В планировщике переименовано поле `owner_user_id` в `requested_by_user_id`, чтобы requester не смешивался с владельцем бюджетного счёта. Следом перепроектировать PG17 fixture/RPC с явным trusted identity handoff; не переносить текущий `auth.uid()` + service_role паттерн в production.
3. Интегрировать Kati realtime voice как отдельную вертикаль с provider cost/quota, consent, Android Chrome lifecycle и cancellation tests.
4. Только после этих основ подключать генераторы через общий quote → explicit confirmation → atomic reservation → outbox/worker → private ingest → verified settlement pipeline.

**Безопасность:** на этом проходе изменялась только canonical integration branch. Live Supabase, Render, `main`, secrets, provider balances и платежи не изменялись.


### 7.7 Pixel budget decision — 2026-12-03

- Принят вариант одного studio-wide Pixel Work operating account; per-user money wallets не создаются. Отдельные user quotas/rate caps ограничивают злоупотребления, но не превращаются в индивидуальные бюджеты.
- Зафиксировано в `docs/PIXEL_WORK_BUDGET_ACCOUNT_SEMANTICS_2026-12-03.md`.
- В non-executing plan builder requester identity теперь называется `requested_by_user_id`; это только поле плана, не авторизация и не DB ledger.
- Обнаружено, что synthetic PG17 RPC полагается на `auth.uid()` при service-role исполнении, а тест подставляет JWT subject вручную. Этого недостаточно для production trust boundary. Следующая задача — явный, проверяемый backend-to-DB identity handoff и тесты против подмены requester ID.
- Unit/CI для последних двух переименованных файлов ещё не подтверждены; не считать этот небольшой refactor прошедшим CI, пока workflow не запущен и не завершён.


### 7.8 Pixel authenticated planning boundary — 2026-12-03

- Added `backend/app/services/pixel_work_admission.py`: the planning boundary requires the backend's verified `StudioUser` principal and a server-owned `PixelWorkServerPolicy`; it derives `requested_by_user_id` only from the verified principal and takes the studio operating account ID only from server policy.
- Added `backend/tests/test_pixel_work_admission.py`: covers verified-principal identity, rejection of raw client identity, absence of client-overridable requester/account/model/price/approval parameters, disabled Pixel, missing account configuration, and exhausted planning allowance.
- The module remains planning-only: no FastAPI route, database RPC, persistent quota counter, provider, queue, or external tool is connected. The account ID is a server policy input, not a live account or DB record.
- The existing `WorkBudget` is still an in-memory prototype allowance. It does **not** implement daily/rolling per-user quotas, global daily/monthly spend caps, per-task monetary hard caps, concurrency limits, approval workflow, or actual-cost settlement. Token estimates remain heuristics, not billing measurements.
- CI was queried for the latest push commit and returned no workflow runs. Therefore these new tests are **not yet CI-verified**.
- This work changes only the canonical integration branch; no production service, live database, provider, billing, or worker was touched.


### 7.9 Pixel Work trusted identity contract — 2026-12-03

- Added isolated synthetic PG17 fixture and contract: `tests/pixel_work_identity_pg17_fixture.sql` and `tests/pixel_work_identity_pg17_contract.sql`.
- The new contract stores `requested_by_user_id` separately from the single `studio-pixel-operating-account`; it does not use `auth.uid()` inside the service-role function.
- The RPC requires the privileged service-role claim, a non-null known requester, and the fixed studio account key. It rejects direct authenticated-role invocation, requester omission, account substitution, and verifies idempotent retry and one shared account balance.
- Workflow updated to include the authenticated Python planning tests and the new SQL fixture/contract. A workflow-dispatch action is not available through the current GitHub connection; automated commit-triggered runs have previously been absent. Do not mark this as passed until a fresh Actions run is observed.
- Trust boundary is explicitly limited: after backend JWT verification, PostgREST service-role RPC cannot independently prove the explicit requester UUID's JWT provenance. The API must derive it exclusively from verified `StudioUser`; no Pixel API route or DB adapter has been wired yet.
- This is a synthetic contract only, not a production migration or proof of live Supabase/PostgREST behavior.

# Настройка Render Cron для восстановления загрузок медиатеки

Этот документ описывает отдельный серверный запуск recovery worker. Он не меняет существующий Web Service и не требует публичного Storage.

## Перед настройкой

1. Убедитесь, что целевой Supabase — основной проект PWA Studio: `kpfhliahuhdwskldilrl`.
2. Не используйте настройки отдельного проекта Mirror.
3. Проверьте стоимость Cron Job в Render Dashboard до создания: тариф и стоимость зависят от текущих условий Render.
4. Не вставляйте секреты в GitHub, Blueprint YAML, frontend или сообщения.

## Создание Cron Job в Render Dashboard

Создайте новый Cron Job со следующими параметрами:

- Repository: `https://github.com/Lina1209/pwa-studio-creative-ai`
- Branch: `main`
- Region: `Frankfurt` (рядом с backend)
- Runtime: `Docker`
- Dockerfile path: `backend/Dockerfile`
- Docker context: корень репозитория (`.`)
- Docker command: `python -m scripts.reconcile_media_uploads`
- Schedule: `*/30 * * * *` (каждые 30 минут, UTC)

Не задавайте отдельный Build Command: используется существующий Dockerfile backend.

## Переменные окружения Cron Job

В Environment Cron Job вручную добавьте только две переменные:

- `SUPABASE_URL` — значение из Environment существующего Render Web Service `pwa-studio-creative-ai`.
- `SUPABASE_SERVICE_ROLE_KEY` — то же серверное значение из Environment существующего Render Web Service.

Копируйте значения непосредственно между страницами Environment в Render Dashboard. Не передавайте их в чат и не сохраняйте в репозитории. Service-role key остаётся только в серверной среде Cron Job и backend.

Не копируйте переменные AI-провайдеров: recovery worker их не использует.

## Проверка до включения расписания

1. Убедитесь, что Cron Job успешно собрался и его команда указана точно.
2. Выполните один ручной запуск через Render Dashboard.
3. В логах ожидается JSON-сводка с полями `claimed`, `completed`, `failed`, `deferred`.
4. Проверьте отсутствие ключей, токенов, содержимого файлов и персональных данных в логах.
5. Не проводите проверку на production-данных путём искусственного создания/удаления Storage объектов. Сценарии восстановления сначала проверяются на staging.
6. После успешного ручного запуска оставьте расписание включённым и проверьте следующий scheduled run.

Worker использует lease claim для защиты от параллельной обработки одной операции. Он не удаляет Storage объекты. Временные ошибки учитываются как deferred.

## Пауза и ручной запуск

- Для временной остановки расписания используйте Suspend в Render Dashboard для Cron Job. Это не приостанавливает основной Web Service.
- Для ручного запуска используйте Manual Run в карточке Cron Job.
- Для диагностики смотрите логи конкретного Cron Job и JSON-сводку; не публикуйте секреты или полные заголовки запросов.

## Ограничения проверки

Наличие Cron Job и успешный ручной запуск ещё не доказывают восстановление всех сценариев. До production-подтверждения нужны staging-тесты: существующая metadata, существующий объект без metadata, подтверждённо отсутствующий объект, временная ошибка Supabase и два одновременных worker. Также отдельно требуется проверить owner isolation.

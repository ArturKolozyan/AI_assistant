# MCP-сервер для чтения платформы

Этот текст описывает, как бот читает API платформы `https://green.ano-cst.ru` через MCP. Его можно передать команде платформы. Отправка наружу делается только владельцем.

## Зачем

Все GET-запросы к платформе и обмен кода привязки бот делает через свой MCP-сервер. Обмен кода — `POST /api/v1/auth/bot/exchange/` — отдельный инструмент. Остальные методы записи через MCP не открыты.

MCP живёт в том же сервисе, что и бот: `POST /mcp`. Отдельный публичный сайт для него не поднимается.

## Доступ

Запрос к MCP принимается только с заголовком `Authorization: Bearer <MCP_TOKEN>` или `X-MCP-Token: <MCP_TOKEN>`.

Если `MCP_TOKEN` пустой, MCP отвечает отказом и наружу данные платформы не отдаёт. Тогда бот читает платформу и обменивает код напрямую, как раньше.

Неверный или отсутствующий токен получает `401`. Заголовок `Origin`, если он передан, проверяется: он должен совпадать с хостом запроса, иначе ответ `403`.

Сервисный токен платформы хранится на сервере бота в `PLATFORM_SERVICE_TOKEN` и в ответ MCP не попадает.

## Протокол

Это MCP Streamable HTTP, JSON-RPC 2.0.

Поддерживаются методы:

- `initialize`
- `notifications/initialized`
- `tools/list`
- `tools/call`
- `ping`

Первым запросом клиент отправляет `initialize`. В ответе сервер выдаёт `Mcp-Session-Id`. После `notifications/initialized` клиент передаёт этот заголовок в следующих запросах. HTTP GET на `/mcp` возвращает `405`: поток событий сервер не открывает. Пакет JSON-RPC версии `2025-03-26` принимается, кроме пакета с `initialize`. Уведомление получает `202` без тела.

Инструменты:

1. `list_get_endpoints` — список GET-путей платформы, которые MCP умеет вызвать.
2. `platform_get` — один GET. Аргументы: `path`, необязательный `query`, необязательные `grant_token` и `platform_user_id`.
3. `platform_link_exchange` — обмен одноразового кода привязки. Аргумент: `code`.

`path` должен совпасть с одним из известных GET-путей платформы. Другой метод, чужой хост и путь с `..` отклоняются.

## Какие GET открыты

- `/api/v1/auth/me/`
- `/api/v1/auth/schools/`
- `/api/v1/auth/schools/{id}/`
- `/api/v1/auth/schools/directory/`
- `/api/v1/auth/student-registration/class/{invite_uuid}/`
- `/api/v1/auth/teacher/classes/`
- `/api/v1/auth/teachers/`
- `/api/v1/auth/teachers/{id}/`
- `/api/v1/diary/care-types/`
- `/api/v1/diary/care-types/{id}/`
- `/api/v1/diary/entries/`
- `/api/v1/diary/entries/{id}/`
- `/api/v1/diary/fertilizers/`
- `/api/v1/diary/fertilizers/{id}/`
- `/api/v1/diary/phenophases/`
- `/api/v1/diary/phenophases/{id}/`
- `/api/v1/diary/recommendations/`
- `/api/v1/diary/recommendations/{id}/`
- `/api/v1/plants/`
- `/api/v1/plants/{id}/`
- `/api/v1/plants/{id}/history/`
- `/api/v1/plants/{id}/photos/`
- `/api/v1/plants/map/`
- `/api/v1/plants/phenophases/`
- `/api/v1/plants/phenophases/{id}/`
- `/api/v1/plants/photos/{id}/content/`
- `/api/v1/plants/requests/`
- `/api/v1/plants/requests/{id}/`
- `/api/v1/plants/species/`
- `/api/v1/plants/species/{id}/`
- `/api/v1/plants/statuses/`
- `/api/v1/plants/statuses/{id}/`
- `/api/v1/watering/logs/`
- `/api/v1/watering/logs/{id}/`
- `/api/v1/watering/schedules/`
- `/api/v1/watering/schedules/{id}/`
- `/api/v1/watering/weather/`

MCP не расширяет права платформы. Если сама платформа требует JWT или grant, запрос без них получит её отказ.

## Как MCP ходит на платформу

К GET платформы MCP добавляет `X-Service-Token`, если сервисный токен задан.

Если переданы `grant_token` и `platform_user_id`, MCP добавляет `Authorization: Bearer <grant_token>` и `X-Platform-User-Id`. Так чтение остаётся в рамках этого пользователя.

JSON платформы возвращается текстом. Файл фото возвращается как изображение в base64 вместе с типом содержимого.

## Фото

Карточка `GET /api/v1/plants/{id}/` содержит список `photos`. У фото есть `file`, `thumbnail`, `has_children`, `consent` и `archived_at`.

Файл лежит по `/api/v1/plants/photos/{id}/content/`. Оригинал может быть WebP. Max для изображений принимает JPG, PNG, GIF, TIFF, BMP и HEIC, WebP в этом списке нет. Поэтому бот сначала берёт превью, если оно в подходящем формате.

Фото с детьми без согласия и архивные фото в чат не отправляются.

Бот скачивает файл, загружает его в Max через `POST /uploads?type=image` и прикладывает к ответу по токену Max. Это показ готового фото, а не разбор фотографии, которую прислал человек.

## Если платформа не ответила

Ошибка GET не останавливает ответ бота. Человек получает текстовый ответ по базе бота, без объяснения про платформу.

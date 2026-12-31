# TransitWatch

Hermes MCP agent для анализа пассажиропотока Малайзии. Python 3.12, SQLite, официальный MCP SDK 2.4.1. Бесплатные источники и локальный inference.

Быстрый воспроизводимый запуск требует uv и make.

```sh
make demo
make test
make lint
```

Демо использует синтетические данные во временной SQLite. Три независимых процесса MCP демонстрируют NEW → UNCHANGED → CHANGED после перезапуска. Последняя сессия проверяет поиск похожего события и отклонение prompt injection. Пользовательская база не затрагивается.

Для реальных данных и отчёта выполните `make live`. Данные сохраняются в `data/transitwatch.db`. Повторный запуск обновляет существующие записи. `make briefing` читает последний отчёт без загрузки данных.

## Hermes

`make hermes-test` устанавливает Hermes Agent 0.19.0 в отдельную .agent, проверяет stdio discovery и настоящий вызов get_briefing через registry Hermes. `make ops` выполняет загрузку, анализ, briefing и поиск памяти через Hermes по фиксированному сценарию, без весов LLM.

Для свободного диалога используйте `make agent` после установки Ollama и `ollama pull qwen3:0.6b`. По умолчанию используется только модель 0,6B. Конфигурация проекта хранится в .hermes и не меняет глобальный профиль. После завершения чата launcher отправляет Ollama команду выгрузки модели. Проверить результат можно через `ollama ps`.

В режиме экономии памяти модель выбирает инструмент через Ollama с контекстом 4096 токенов. Hermes Agent 0.19 выполняет вызов через собственный MCP-клиент и registry. Команда запускает проектный цикл диалога в hermes/chat.py. Каждый запрос самостоятелен. Для get_briefing оператор получает текст сервера с проверенными числами. Проверенный запрос — Give me the latest saved briefing with one highlight. Для выхода введите exit.

## Источники и лицензии

| Источник | Endpoint | Использование |
|---|---|---|
| PasarAPI | https://pasarapi.xyz/api/catalogue | Проверка наличия и бесплатности двух выбранных записей |
| KTMB | https://api.data.gov.my/data-catalogue/?id=ridership_ktmb_daily&limit=450&sort=-date | Ежедневные поездки |
| Headline | https://api.data.gov.my/data-catalogue/?id=ridership_headline&limit=90&sort=-date | Проверенные дневные значения, публикация ежемесячно |

Официальные страницы [KTMB](https://data.gov.my/data-catalogue/ridership_ktmb_daily) и [Headline](https://data.gov.my/data-catalogue/ridership_headline) указывают [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Атрибуция KTMB/MOT и Prasarana/MOT. Преобразования включают приведение типов, разворот колонок, выбор источника и расчёт отклонений. Эти вычисления принадлежат проекту и не являются официальной оценкой операторов.

Лицензия каталога PasarAPI не подтверждена. Проект не распространяет его дамп и не передаёт произвольные описания агенту. В базе сохраняется отметка проверки разрешённых записей. Два операционных датасета относятся к одному порталу. Если требуется два независимых поставщика, нужно добавить другой операционный источник.

Тестовые данные синтетические. Локальные модели распространяются на условиях их поставщика, см. [Qwen3 0.6B](https://ollama.com/library/qwen3:0.6b). Веса в репозиторий не включаются.

## MCP contract

Запуск `make server` использует stdio. REST endpoints отсутствуют.

| Tool | Аргументы | Результат |
|---|---|---|
| sync_data | source all/ktmb_daily/headline, days 1–365 | Счётчики, ошибки, свежесть |
| detect_anomalies | service?, start_date?, end_date? | ID запуска и NEW/CHANGED/UNCHANGED/RESOLVED/REOPENED |
| list_incidents | service?, severity?, status?, start_date?, end_date?, limit 1–100 | Сохранённые события |
| search_memory | incident_id?, query?, service?, event_type?, limit | Более ранние похожие события или текстовый поиск |
| get_briefing | analysis_run_id?, limit | Факты, изменения, рекомендации и готовый summary |

Resources `transitwatch://datasets` и `transitwatch://schema` возвращают JSON. Схемы Observation и Incident генерируются Pydantic. Tools возвращают structuredContent и текстовое JSON-представление.

## Правила данных и памяти

Наблюдение определяется source/service/date. Целые float и строки цифр преобразуются в int. Bool, дроби, отрицательные значения, null, неизвестные сервисы и будущие даты отклоняются. Ноль сохраняется. Идентичные дубли пропускаются, конфликтующие значения одного ответа отклоняются. UPSERT выполняется в транзакции.

Headline имеет приоритет над daily для совпадающей даты. Baseline — медиана минимум трёх из четырёх предыдущих одинаковых дней недели. Минимум 100 поездок. Пороги абсолютного отклонения 15/25/40 процентов соответствуют LOW/MEDIUM/HIGH. Праздники не учитываются, причина отклонения неизвестна.

По умолчанию анализируется вся сохранённая история, поэтому первая загрузка может дать много исторических NEW. Фильтры дат доступны через MCP и CLI. Параметр days задаёт лимит дневных строк, при неполном источнике это не гарантирует календарное покрытие. Повторная загрузка перекрывает историю и обнаруживает исправления внутри окна. Для более старых исправлений увеличьте окно до 365.

Событие определяется service/date. Сравнение типизированных полей заменяет хеш состояния. Версия растёт только при изменениях. При исчезновении строки событие не закрывается. RESOLVED означает исправление данных до нормы. ACTIVE означает сохранённое статистическое отклонение и не подтверждает текущую аварию.

SQLite сохраняет observations, incidents, incident_history, analysis_runs, ingestion_runs и dataset_metadata. FTS5 индекс содержит только контролируемый текст. Similarity учитывает сервис (40%), направление (30%), величину (20%) и день недели (10%). Это структурированная метрика, без embeddings. Поиск по incident_id возвращает только более ранние события. Текстовый поиск использует английские токены.

## Архитектура

```text
Operator
   |
Hermes Agent -- optional local Ollama 0.6B
   |
MCP stdio (5 tools + 2 resources)
   |
Python services
   +-- fixed HTTP adapters -- PasarAPI / data.gov.my
   +-- Pydantic cleaning
   +-- weekday baseline / severity
   +-- SQLite transactions / history / FTS5
   +-- factual operator summary
```

Расчёты и память находятся в backend. Qwen выбирает инструменты, Hermes вызывает их по stdio. В режиме ops последовательность вызовов фиксирована.

## Файлы

| Файл | Назначение |
|---|---|
| src/transitwatch/__init__.py | Python package |
| config.py | Настройки окружения и время |
| domain.py | Pydantic, очистка, baseline |
| sources.py | HTTP, retries, разрешённые источники, свежесть |
| storage.py | Соединения, транзакции, UPSERT |
| schema.sql | Таблицы, ограничения, FTS5 |
| analysis.py | Приоритет источников, анализ, версии событий |
| memory.py | Фильтрация и поиск похожих событий |
| briefing.py | Рекомендации и краткий текст |
| server.py | MCP tools и resources |
| cli.py | CLI |
| tests/conftest.py | Изолированные базы и синтетические fixtures |
| tests/test_domain.py | Пропуски, типы, дубли, пороги |
| tests/test_memory.py | Обновления, приоритет, история, similarity |
| tests/test_sources.py | Mock HTTP, retries, размер ответа, ошибки |
| tests/test_mcp.py | Реальный MCP protocol и перезапуск процесса |
| tests/test_prompt_injection.py | Вредоносные строки и подмена URL |
| tests/test_cli.py | Пользовательский CLI сценарий |
| demo/run.py | Три сессии с новым процессом сервера |
| hermes/launch.py | Изолированный профиль и выгрузка модели |
| hermes/chat.py | Локальный диалог Ollama с инструментами Hermes |
| hermes/probe.py | Проверка registry и ops без LLM |
| hermes/instructions.md | Инструкции для агента |
| pyproject.toml / uv.lock | Зависимости и lock |
| Makefile | Команды установки, запуска и проверок |
| Dockerfile / compose.yaml | Дополнительный контейнерный запуск |
| .github/workflows/ci.yml | CI с тестами, demo и Hermes probe |
| .gitignore / .dockerignore | Исключение локальных данных |
| .env.example | Пример конфигурации |

.env не загружается автоматически. Используйте export, например `export TRANSITWATCH_DB=data/custom.db`. Порог minimum и timeout также настраиваются окружением. Python-пороги severity находятся в Settings.

## Проверки и ограничения

Проверено на macOS arm64 / Python 3.12.16. 36 pytest-тестов прошли, покрытие 96.95%. Ruff, форматирование и mypy проходят. Live import получил 450 KTMB и 1260 headline observations. Два последовательных запуска через Hermes дали 144 NEW, затем 144 UNCHANGED без новых событий.

Prompt-injection test проверяет границу данных и выход MCP. Проверка поведения реальной LLM с вредоносным содержимым ещё не проведена. HTTP URLs фиксированы, редиректы отключены, SQL параметризован. Внешний текст описаний не передаётся в briefing. Это локальный сервер без публичного HTTP-интерфейса.

Dockerfile и Compose подготовлены. Docker CLI отсутствует на машине разработки, поэтому локальная сборка образа не запускалась. После установки Docker выполните `make docker-check`, затем `docker compose up --build demo` или `docker compose --profile live run --rm live`. Основной проверенный запуск одной командой — `make demo`.

Не добавляйте .env, базы, логи, .hermes и веса моделей в Git. Публичные API не требуют ключей. Git-репозиторий инициализирован локально, внешняя публикация не выполнялась.

## Учебный порядок

Разбирать код удобно по блокам по 30–60 минут. Сначала config/domain с `uv run pytest tests/test_domain.py`, затем sources/storage с `uv run pytest tests/test_sources.py`, затем analysis/memory с `uv run pytest tests/test_memory.py`. После этого MCP с `uv run pytest tests/test_mcp.py`, безопасность с `uv run pytest tests/test_prompt_injection.py` и Hermes с `make hermes-test`. Итоговый запуск — `make demo`.

# Производственное планирование

Система назначает операции заказов на сотрудников и станки и улучшает расписание имитацией отжига. Браузер показывает справочники, сроки, загрузку ресурсов и временную шкалу.

## Установка на Windows
Требуются Python 3.12, Git и PostgreSQL (проверено на версии 18).
1. Выполните git clone https://github.com/Lu9a/production-planning.git и перейдите в каталог production-planning.
2. В pgAdmin под администратором создайте роль planner_user с правом входа и паролем. Создайте базу production_planning и выберите эту роль владельцем базы.
3. Сохраните пароль в локальном db_password.txt (одна строка, UTF-8). Файл исключён из Git. Можно задать PGPASSWORD. Поддерживаются PGHOST, PGPORT, PGDATABASE и PGUSER.
4. Создайте окружение: py -3.12 -m venv .venv
5. Установите зависимости: .\.venv\Scripts\python -m pip install -r requirements.txt
6. Запустите сервер: .\.venv\Scripts\python -m uvicorn api:app --port 8050
7. Откройте http://127.0.0.1:8050/ и выберите «Планирование» → «Рассчитать». Описание API доступно по /docs.

При первом старте приложение создаёт таблицы и заполняет пустые справочники из data/resources.csv, products.csv, operations.csv и orders.csv. Повторный запуск сохраняет имеющиеся данные. Наборы для экспериментов лежат в data/experiments/small, medium и large.

Для итогового эксперимента запустите .\.venv\Scripts\python lab5_experiment.py. Требуется право создания схем. Сводные результаты записываются в lab5_comparison.csv, отдельные запуски — в lab5_runs.csv.

# nicksonar

**Сонар для никнеймов: пингуй 480+ сайтов и картографируй, где существует ник.**

![python](https://img.shields.io/badge/python-3.9%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)
![deps](https://img.shields.io/badge/dependencies-zero-9cf)
![sites](https://img.shields.io/badge/site%20db-480%2B-orange)

[English version](README.md)

Инструмент OSINT-поиска по нику в духе [Sherlock][sherlock], [Maigret][maigret]
и [Blackbird][blackbird] — построенный на одном принципе: **не изобретать
колёса, которые уже работают.**

- Самое ценное в таких инструментах — **вычищенная база сайтов**: правила
  детекции для сотен платформ. nicksonar её не переписывает: он
  **переиспользует `data.json` проекта Sherlock (MIT)**, сам скачивает его,
  кэширует и принимает любую кастомную базу в формате Sherlock через `--db`.
- Движок вокруг базы — **один файл на чистом Python без зависимостей**,
  с тем, чего не хватает классикам:

| | nicksonar |
|---|---|
| честные результаты | `found / not_found / invalid / ambiguous / error` — 403, 429 или 5xx **никогда** не считаются находкой |
| `--verify` | перепроверяет каждую находку — защита от ложных срабатываний |
| `--selftest` | пробит каждый сайт его `username_claimed` — детектор устаревания базы |
| отчёты | JSON / CSV / **Markdown-досье**, каждый с sha256 базы (доказательное происхождение) |
| безопасность | `--exclude-nsfw` (19 сайтов помечены 18+), таймауты, ретраи, конкурентность, фильтр `--site` |
| вес | один файл, только stdlib, установка curl-ом |

> **Этика.** Только для авторизованных OSINT-исследований: свои аккаунты,
> оценки безопасности, журналистика или с согласия человека. Инструмент
> запрашивает только публичные страницы профилей — те же, что покажет
> браузер. Не используйте его для преследования или травли.

## Быстрый старт

```sh
curl -fsSL https://raw.githubusercontent.com/tim4087/nicksonar/main/install.sh | bash
nicksonar <ник>
```

Первый запуск скачивает базу сайтов (480+ сайтов, ~100 КиБ) в
`~/.config/nicksonar/data.json`. Обновление — `--update-db`.

Требуется: python3 ≥ 3.9. Пакеты pip не нужны. Прокси — через стандартные
переменные `http_proxy` / `https_proxy`.

## Использование

```sh
nicksonar alice                        # поиск, результаты по мере поступления
nicksonar alice --found-only           # только находки
nicksonar alice --verify               # перепроверка каждой находки
nicksonar alice --json --out a.json    # машиночитаемо
nicksonar alice --csv --out a.csv
nicksonar alice --report dossier.md    # досье в Markdown
nicksonar alice --site GitHub --site GitLab   # прицельная проверка
nicksonar alice --exclude-nsfw         # пропустить 18+ сайты
nicksonar --selftest                   # проверка самой базы
nicksonar --update-db                  # обновить базу сайтов
nicksonar --list-sites [--verbose]     # что в базе
nicksonar --doctor                     # проверка окружения
```

Коды выхода: `0` — найден хотя бы один профиль, `1` — ничего не найдено,
`2` — ошибка (grep-дружелюбно для скриптов).

## База сайтов

- Источник: [sherlock-project/sherlock][sherlock] `data.json`, MIT —
  спасибо проекту и его сотням контрибьюторов.
- Кэш: `$XDG_CONFIG_HOME/nicksonar/data.json` (~/.config/nicksonar/).
- URL переопределяется переменной `NICKSONAR_DB_URL`
  (зеркала, свои эксперименты).
- Любой файл в формате Sherlock работает через `--db ПУТЬ`.

## Как работает детекция

Каждая запись базы описывает, как сайт сообщает «пользователь не найден»:

- `errorType: status_code` — «не найдено» это HTTP-статус (200 = находка,
  `errorCode`/404 = мимо, всё прочее — *ambiguous*)
- `errorType: message` — «не найдено» это подстрока в теле ответа
  (классическая страница «User not found»)
- `errorType: response_url` — несуществующие профили редиректят прочь;
  сравниваем финальный URL с `errorUrl`

Плюс: `regexCheck` проверяет формат ника **до** запроса (невалидный =
нуль запросов), `urlProbe` позволяет пробить API-эндпоинт, показывая
красивую ссылку на профиль, а POST-сайты отправляют `request_payload`
с подставленным ником.

## Тесты

49 герметичных тестов. Внешняя сеть не нужна: все сценарии (редиректы,
POST-API, медленные эндпоинты, флаки-находки, тела на 3 МиБ, таймауты)
обслуживает локальный потоковый HTTP-сервер на 127.0.0.1.

```sh
bash tests/run_tests.sh
```

## Авторы и лицензия

- База сайтов: [проект Sherlock][sherlock] (MIT).
- Вдохновение: Sherlock, Maigret, Blackbird, Snoop — всё семейство
  username-OSINT.
- Движок: MIT — см. [LICENSE](LICENSE).

[sherlock]: https://github.com/sherlock-project/sherlock
[maigret]: https://github.com/soxoj/maigret
[blackbird]: https://github.com/p1ngul1n0/blackbird

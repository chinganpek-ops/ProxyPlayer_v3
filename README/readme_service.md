# Proxy_player_service.exe

Служба Windows, которая принимает вызовы Dalet на порт 18080 и открывает
плеер у пользователя, **активного на консоли**.

## Зачем

Пользователь А не вышел из учётной записи, пользователь Б вошёл. Раньше
порт 18080 и канал `ProxyPlayerManager` принадлежали менеджеру А, и вызов
из Dalet у Б открывал плеер в невидимом сеансе А.

## Как работает

```
Dalet (браузер) ── GET :18080/open?file=<id> ──> служба (SYSTEM)
    служба сразу отвечает "Видео загружается"
    активный сеанс консоли = S
    есть канал ProxyPlayerManager_sS?  ── да ──> "ID:<id>" в канал
                                        └─ нет ─> ProxyPlayer.exe <id>
                                                  от имени пользователя S
```

- На консоли никто не вошёл: запрос отбрасывается, запись в логе.
- Менеджер ещё запускается: повторные запросы ждут его канал (до 60 с),
  второй экземпляр не запускается.
- Нечисловой ID отбрасывается: менеджер всё равно ищет только по числу.

## Что изменилось в плеере

- Каналы привязаны к сеансу: `ProxyPlayerManager_s<N>`,
  `ProxyPlayerIndexService_<хэш>_s<N>` (`utils/session.py`).
- Зеркала индекса раздельные по сеансам: `cache\idx_mirror\s<N>\`.
- Если служба установлена, менеджер порт 18080 **не открывает**.
  Если не установлена, всё работает как раньше.

## Сборка

```
pyinstaller ProxyPlayer.spec --noconfirm
pyinstaller Proxy_player_service.spec --noconfirm
```

`dist\Proxy_player_service.exe` положить в папку с `ProxyPlayer.exe`.

## Установка на ПК (от администратора)

```
Proxy_player_service.exe --startup auto install
sc failure ProxyPlayerService reset= 86400 actions= restart/5000/restart/5000/restart/5000
Proxy_player_service.exe start
```

Перед установкой закройте запущенные менеджеры ProxyPlayer у всех
пользователей: пока старый менеджер держит порт, служба ждёт и пишет
в лог «Порт занят».

Обновление плеера: остановить службу не нужно, если не меняется сам
`Proxy_player_service.exe`. Обновление службы:
`stop` → заменить exe → `start`.

Удаление: `Proxy_player_service.exe stop`, затем `remove`.

## Проверка

- Лог: `logs\service.log` рядом с exe.
- `Proxy_player_service.exe debug` запускает службу в консоли, но запуск
  плеера в сеанс пользователя работает только от SYSTEM, то есть как служба.

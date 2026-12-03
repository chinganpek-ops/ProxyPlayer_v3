# utils/sync_logger.py
"""
utils/sync_logger.py – отдельный логгер событий синхронизации.

События синхронизации идут на каждый кадр рендера и на каждый аудиопакет,
поэтому их нельзя пускать в общий лог: он стал бы нечитаемым за минуты.
Файл sync_monitor.log пишется отдельно и ротируется по размеру.

Формат строк:
    SYNC_VIDEO pts=... audio_clock=... delta=... buffer_count=...
    SYNC_VIDEO_CATCHUP dropped=... pts=... audio_clock=... delta=...
    SYNC_VIDEO_WAIT audio_clock=... buffer_count=...
    SYNC_AUDIO track=2 pts=... samples=... clock=...

ИЗМЕНЕНИЯ:
- Путь к файлу: <app_dir>/logs/sync_monitor.log вместо текущего рабочего
  каталога процесса. Раньше файл создавался там, откуда запущен плеер, —
  для дочерних процессов это могла быть любая папка, а общая очистка
  логов (main.py удаляет файлы старше суток) этот файл не находила.
- Форматтер времени: logging.Formatter с datefmt использует
  time.strftime, а тот не поддерживает %f — микросекунды есть только
  у datetime.strftime. На каждом вызове .debug(...) это давало
  ValueError: Invalid format string, и лог молча не писался.
  Переопределён formatTime: %f подменяется на вычисленные микросекунды
  до вызова strftime. Микросекунды берутся из record.created, а не из
  record.msecs — у msecs разрешение всего лишь миллисекундное, и младшие
  три знака всегда были бы нулями. Для разбора порядка событий внутри
  одного кадра (25 fps → 40 мс между кадрами, десятки событий в тике)
  это как раз то, что нужно.
"""

import logging
import time as _time

from utils.paths import log_dir as _log_dir


class _MicrosecondFormatter(logging.Formatter):
    """
    logging.Formatter, у которого datefmt понимает %f.

    Штатный formatTime вызывает time.strftime, а тот не знает %f и
    падает с ValueError на первом же сообщении. Переопределяем: сначала
    подставляем реальные микросекунды вместо %f, только потом вызываем
    strftime. Так формат остаётся обычным («...S.%f»), а в файл попадают
    микросекунды.
    """

    def formatTime(self, record, datefmt=None):
        ct = self.converter(record.created)
        if datefmt:
            if "%f" in datefmt:
                # record.msecs — миллисекунды внутри секунды (0..999);
                # умножать на 1000 бессмысленно, младшие три знака всегда
                # будут нулями. Считаем из record.created: целая часть —
                # секунды, дробная — доли.
                micros = int((record.created - int(record.created)) * 1_000_000)
                datefmt = datefmt.replace("%f", f"{micros:06d}")
            return _time.strftime(datefmt, ct)
        return _time.strftime("%Y-%m-%d %H:%M:%S", ct)


sync_monitor_logger = logging.getLogger("SyncMonitor")
sync_monitor_logger.setLevel(logging.DEBUG)

if not sync_monitor_logger.handlers:
    _sync_handler = logging.FileHandler(
        str(_log_dir() / "sync_monitor.log"), encoding="utf-8")
    _sync_handler.setFormatter(_MicrosecondFormatter(
        "%(asctime)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S.%f"))
    sync_monitor_logger.addHandler(_sync_handler)

# Не пробрасываем записи в корневой логгер: события идут на каждый кадр,
# и в основном player.log они бы полностью заглушили всё остальное.
sync_monitor_logger.propagate = False
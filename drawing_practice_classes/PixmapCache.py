from PyQt6.QtCore import QObject, QSize, QThreadPool, pyqtSignal
from PyQt6.QtGui import QPixmap


from pathlib import Path

from drawing_practice_classes._ImageLoadTask import _ImageLoadTask


# Собственный пул на всё приложение: не трогаем глобальный QThreadPool, но и
# не привязываем пул к времени жизни окна. Уничтожение пула с родителем даёт
# дедлок: его деструктор ждёт рабочие потоки, а те ждут GIL, удерживаемый GC.
_POOL: QThreadPool | None = None


def _shared_pool(max_threads: int = 4) -> QThreadPool:
    global _POOL
    if _POOL is None:
        _POOL = QThreadPool()
        _POOL.setMaxThreadCount(max_threads)
    return _POOL


class PixmapCache(QObject):
    """Фоновое декодирование картинок с кэшем по (путь, размер) и приоритетами.

    Размер кэша ограничен политикой удержания: хранятся только картинки из
    заданного набора под текущий размер окна, остальное вытесняется.
    """

    # (path, QSize, pixmap) — pixmap готов к показу под указанный размер.
    ready = pyqtSignal(object, object, QPixmap)
    # (path) — файл не удалось прочитать.
    failed = pyqtSignal(object)

    def __init__(self, parent: QObject | None = None, max_threads: int = 4):
        super().__init__(parent)
        self._thread_pool = _shared_pool(max_threads)

        # Ключ — (путь, ширина, высота): масштаб зависит от размера окна.
        self._cache: dict[tuple, QPixmap] = {}
        # Ссылки на активные задачи, чтобы Qt их не удалил раньше времени.
        self._tasks: dict[tuple, _ImageLoadTask] = {}

        # Политика удержания: какие пути и под какой размер разрешено кэшировать.
        self._keep: set[Path] | None = None
        self._keep_size: tuple[int, int] | None = None

    @staticmethod
    def _key(path: Path, size: QSize) -> tuple[Path, int, int]:
        return (path, size.width(), size.height())

    def set_retention(self, keep: set[Path], size: QSize) -> None:
        """Задаёт набор картинок, которые разрешено держать в кэше.

        Всё, что не входит в набор или снято под другой размер, удаляется.
        Политика действует и на результаты, которые приходят позже из потоков.
        """
        self._keep = set(keep)
        self._keep_size = (size.width(), size.height())
        self._prune()

    def request(self, path: Path, size: QSize, priority: int = 0) -> QPixmap | None:
        """Возвращает готовый pixmap из кэша или запускает фоновую загрузку.

        None означает, что картинки пока нет — результат придёт сигналом ready
        (или failed). Повторный запрос под тот же размер не дублирует задачу.
        """
        key = self._key(path, size)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        if key in self._tasks:
            return None

        task = _ImageLoadTask(path, size, key)
        task.signals.finished.connect(self._on_finished)
        task.signals.failed.connect(self._on_failed)
        self._tasks[key] = task
        self._thread_pool.start(task, priority)
        return None

    def _prune(self) -> None:
        """Удаляет записи, не входящие в набор удержания или снятые под другой размер."""
        if self._keep is None or self._keep_size is None:
            return
        for key in list(self._cache):
            path, width, height = key
            if path not in self._keep or (width, height) != self._keep_size:
                del self._cache[key]

    def _on_finished(self, key: tuple, path: Path, image) -> None:
        self._tasks.pop(key, None)
        self._cache[key] = QPixmap.fromImage(image)
        # Результат мог прийти уже после смены картинки или размера окна.
        self._prune()
        pixmap = self._cache.get(key)
        if pixmap is not None:
            self.ready.emit(path, QSize(key[1], key[2]), pixmap)

    def _on_failed(self, key: tuple, path: Path) -> None:
        self._tasks.pop(key, None)
        self.failed.emit(path)

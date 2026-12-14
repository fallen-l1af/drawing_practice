from PyQt6.QtCore import QObject, QSize, QThreadPool, pyqtSignal
from PyQt6.QtGui import QPixmap


from pathlib import Path

from drawing_practice_classes._ImageLoadTask import _ImageLoadTask


class PixmapCache(QObject):
    """Фоновое декодирование картинок с кэшем по (путь, размер) и приоритетами."""

    # (path, QSize, pixmap) — pixmap готов к показу под указанный размер.
    ready = pyqtSignal(object, object, QPixmap)
    # (path) — файл не удалось прочитать.
    failed = pyqtSignal(object)

    def __init__(self, parent: QObject | None = None, max_threads: int = 4):
        super().__init__(parent)
        self._thread_pool = QThreadPool.globalInstance()
        self._thread_pool.setMaxThreadCount(max_threads)

        # Ключ — (путь, ширина, высота): масштаб зависит от размера окна.
        self._cache: dict[tuple, QPixmap] = {}
        # Ссылки на активные задачи, чтобы Qt их не удалил раньше времени.
        self._tasks: dict[tuple, _ImageLoadTask] = {}

    @staticmethod
    def _key(path: Path, size: QSize) -> tuple[Path, int, int]:
        return (path, size.width(), size.height())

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

    def _on_finished(self, key: tuple, path: Path, image) -> None:
        self._tasks.pop(key, None)
        pixmap = QPixmap.fromImage(image)
        self._cache[key] = pixmap
        self.ready.emit(path, QSize(key[1], key[2]), pixmap)

    def _on_failed(self, key: tuple, path: Path) -> None:
        self._tasks.pop(key, None)
        self.failed.emit(path)

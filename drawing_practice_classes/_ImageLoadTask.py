from PyQt6.QtCore import QObject, QRunnable, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QImageReader


from pathlib import Path


# Задачи, которые ещё выполняются. Пул потоков Qt держит только сырой указатель
# на QRunnable, поэтому без этой ссылки Python может уничтожить объект прямо
# во время run() (use-after-free), если владелец (PixmapCache) уже удалён.
_ACTIVE_TASKS: set["_ImageLoadTask"] = set()


class _ImageLoadTask(QRunnable):
    """Фоновая задача декодирования картинки в QImage (вне GUI-потока)."""

    class Signals(QObject):
        # (cache_key, path, image)
        finished = pyqtSignal(object, object, QImage)
        # (cache_key, path)
        failed = pyqtSignal(object, object)

    def __init__(self, path: Path, target_size: QSize, cache_key: tuple):
        super().__init__()
        self.path = path
        self.target_size = QSize(target_size)
        # Ключ кэша фиксируется в момент постановки задачи: результат всегда
        # попадёт в правильную запись, даже если размер окна потом изменится.
        self.cache_key = cache_key
        self.signals = _ImageLoadTask.Signals()
        # Не позволяем C++ удалять объект: им владеет Python (см. PixmapCache._tasks).
        self.setAutoDelete(False)
        _ACTIVE_TASKS.add(self)

    def run(self) -> None:
        try:
            self._load_and_emit()
        finally:
            _ACTIVE_TASKS.discard(self)

    def _load_and_emit(self) -> None:
        try:
            reader = QImageReader(str(self.path))
            reader.setAutoTransform(True)  # учитываем EXIF-ориентацию
            image = reader.read()
            if not image.isNull() and self.target_size.isValid():
                # Масштабируем с сохранением пропорций прямо в фоновом потоке —
                # это самая дорогая операция, GUI-поток её не блокирует.
                image = image.scaled(
                    self.target_size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
        except Exception:
            image = QImage()

        # Окно могло закрыться, пока задача выполнялась, — тогда приёмник
        # (и сам объект сигналов) уже удалён, и emit выбросит RuntimeError.
        try:
            if image.isNull():
                self.signals.failed.emit(self.cache_key, self.path)
            else:
                self.signals.finished.emit(self.cache_key, self.path, image)
        except RuntimeError:
            pass

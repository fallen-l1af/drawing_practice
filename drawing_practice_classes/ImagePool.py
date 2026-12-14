import random
from pathlib import Path


class ImagePool:
    """Отвечает за поиск картинок в папке и выдачу файлов в случайном или последовательном режиме."""

    SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

    def __init__(self, folder: Path, sequential: bool = False):
        self.folder = folder
        self.sequential = sequential
        # Сортируем файлы по пути/имени для предсказуемого последовательного порядка
        self.all_images = sorted(
            (
                p for p in folder.rglob("*")
                if p.is_file() and p.suffix.lower() in self.SUPPORTED_EXTENSIONS
            ),
            key=lambda p: str(p).lower(),
        )
        self.session_queue: list[Path] = []

    def reset_session(self) -> None:
        """Готовит очередь показа для текущей сессии."""
        if not self.all_images:
            self.session_queue = []
            return

        if self.sequential:
            # Выбираем случайную стартовую точку и закольцовываем список от неё до конца и с начала
            start_idx = random.randrange(len(self.all_images))
            ordered = self.all_images[start_idx:] + self.all_images[:start_idx]
            # Разворачиваем, чтобы pop() забирал элементы строго по порядку от start_idx
            self.session_queue = list(reversed(ordered))
        else:
            self.session_queue = self.all_images.copy()
            random.shuffle(self.session_queue)

    def pop_next(self) -> Path | None:
        """Возвращает следующую картинку согласно выбранному режиму."""
        if not self.session_queue:
            return None
        return self.session_queue.pop()

    def peek_upcoming(self, count: int) -> list[Path]:
        """Возвращает ближайшие count картинок, которые выдаст pop_next, не удаляя их.

        Порядок совпадает с порядком будущих выдач: [следующая, послеследующая, ...].
        """
        if count <= 0 or not self.session_queue:
            return []
        # pop() забирает элементы с конца списка, поэтому ближайшие — последние.
        return list(reversed(self.session_queue[-count:]))
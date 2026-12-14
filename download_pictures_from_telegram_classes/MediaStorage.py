import json
import re
from pathlib import Path


class MediaStorage:
    """Отвечает за папки, имена файлов, журнал проверенных постов и группировку диапазонов."""

    LOG_FILENAME = ".history.json"
    RECENT_FILENAME = ".recent_channels.json"

    def __init__(self, base_folder: str):
        self.base_path = Path(base_folder).expanduser()

    @staticmethod
    def sanitize_name(name: str) -> str:
        """Заменяет символы, недопустимые в именах файлов, на подчеркивания."""
        return re.sub(r'[\\/*?:"<>|]', "_", name).strip()

    def get_channel_dir(self, channel_title: str, create: bool = True) -> Path:
        safe_title = self.sanitize_name(channel_title)
        channel_dir = self.base_path / safe_title
        if create:
            channel_dir.mkdir(parents=True, exist_ok=True)
        return channel_dir

    def get_channel_history(self, channel_dir: Path) -> tuple[set[int], set[int], list[list[int]]]:
        """
        Возвращает: (ID постов с картинками, ID постов без картинок, список проверенных интервалов [[start_id, end_id], ...]).
        """
        with_images: set[int] = set()
        without_images: set[int] = set()
        checked_spans: list[list[int]] = []

        if not channel_dir.exists():
            return with_images, without_images, checked_spans

        log_path = channel_dir / self.LOG_FILENAME
        if log_path.exists():
            try:
                data = json.loads(log_path.read_text(encoding="utf-8"))
                with_images.update(data.get("with_images", []))
                without_images.update(data.get("without_images", []))
                checked_spans = data.get("checked_spans", [])
            except (json.JSONDecodeError, OSError):
                pass

        for file_path in channel_dir.iterdir():
            if file_path.is_file() and "_" in file_path.name:
                prefix = file_path.name.split("_", 1)[0]
                if prefix.isdigit():
                    msg_id = int(prefix)
                    with_images.add(msg_id)
                    without_images.discard(msg_id)

        return with_images, without_images, checked_spans

    def save_channel_history(
        self,
        channel_dir: Path,
        with_images: set[int],
        without_images: set[int],
        checked_spans: list[list[int]],
    ) -> None:
        """Сохраняет историю и объединяет пересекающиеся проверенные интервалы ID."""
        merged_spans: list[list[int]] = []
        for start_id, end_id in sorted(checked_spans):
            if not merged_spans or start_id > merged_spans[-1][1] + 1:
                merged_spans.append([start_id, end_id])
            else:
                merged_spans[-1][1] = max(merged_spans[-1][1], end_id)

        log_path = channel_dir / self.LOG_FILENAME
        data = {
            "with_images": sorted(with_images),
            "without_images": sorted(without_images),
            "checked_spans": merged_spans,
        }
        log_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def get_recent_channels(self, limit: int = 9) -> list[dict]:
        """Возвращает список последних использованных каналов (не больше `limit`)."""
        recent_path = self.base_path / self.RECENT_FILENAME
        if not recent_path.exists():
            return []
        try:
            data = json.loads(recent_path.read_text(encoding="utf-8"))
            return data[:limit] if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []

    def add_recent_channel(self, title: str, identifier: str | int, limit: int = 9) -> None:
        """Добавляет канал в начало списка последних или поднимает его на 1-е место."""
        self.base_path.mkdir(parents=True, exist_ok=True)
        recent = self.get_recent_channels(limit=50)

        # Удаляем дубликат, если этот канал уже был в списке
        recent = [item for item in recent if str(item.get("identifier")) != str(identifier)]
        recent.insert(0, {"title": title, "identifier": identifier})

        recent_path = self.base_path / self.RECENT_FILENAME
        recent_path.write_text(json.dumps(recent[:limit], ensure_ascii=False, indent=2), encoding="utf-8")
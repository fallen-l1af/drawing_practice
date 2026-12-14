from pathlib import Path

from download_pictures_from_telegram_classes.InteractiveCLI import InteractiveCLI
from download_pictures_from_telegram_classes.MediaStorage import MediaStorage
from download_pictures_from_telegram_classes.TelegramImageDownloader import TelegramImageDownloader

DEFAULT_DOWNLOAD_DIR = "~/Downloads/Telegram/Pictures"


def load_config(config_path: Path) -> dict[str, str]:
    """Читает пары КЛЮЧ = ЗНАЧЕНИЕ из файла, игнорируя комментарии в строках."""
    if not config_path.exists():
        raise FileNotFoundError(f"Файл конфигурации не найден: {config_path}")

    config: dict[str, str] = {}
    for line in config_path.read_text(encoding="utf-8").splitlines():
        # Сначала отрезаем всё, что идет после символа '#', а затем убираем пробелы по краям.
        clean_line = line.split("#", 1)[0].strip()
        if not clean_line or "=" not in clean_line:
            continue

        key, value = clean_line.split("=", 1)
        config[key.strip()] = value.strip().strip("\"'")

    return config


def main() -> None:
    # Ищем config.txt в той же папке, где лежит этот скрипт.
    config_file = Path(__file__).parent / "config.txt"
    cfg = load_config(config_file)

    api_id = int(cfg["API_ID"])
    api_hash = cfg["API_HASH"]
    base_download_dir = cfg.get("BASE_DOWNLOAD_DIR", DEFAULT_DOWNLOAD_DIR)

    storage = MediaStorage(base_folder=base_download_dir)
    with TelegramImageDownloader(api_id=api_id, api_hash=api_hash, storage=storage) as downloader:
        cli = InteractiveCLI(downloader=downloader, storage=storage)
        cli.run()


if __name__ == "__main__":
    main()

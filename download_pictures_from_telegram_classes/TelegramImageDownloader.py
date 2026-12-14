from pathlib import Path
from typing import Union

import qrcode
from telethon.errors import SessionPasswordNeededError
from telethon.sync import TelegramClient
from telethon.tl.types import Channel, Chat, Message, User
from tqdm import tqdm

from download_pictures_from_telegram_classes.MediaStorage import MediaStorage

# Типы сущностей, которые может вернуть TelegramClient.get_entity.
Entity = Union[User, Chat, Channel]


class TelegramImageDownloader:
    """Управляет сессией Telegram, авторизацией по QR, проверкой каналов и скачиванием медиа."""

    def __init__(self, api_id: int, api_hash: str, storage: MediaStorage, session_name: str = "session_name"):
        self.client = TelegramClient(
            session_name,
            api_id,
            api_hash,
            device_model="Steam Deck",
            system_version="SteamOS",
            app_version="1.0.0",
        )
        self.storage = storage

    def __enter__(self) -> "TelegramImageDownloader":
        self.client.connect()
        if not self.client.is_user_authorized():
            self._authorize_via_qr()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.client.disconnect()

    def _authorize_via_qr(self) -> None:
        """Авторизация через QR-код."""
        qr_login = self.client.qr_login()
        print("\n=== Авторизация по QR-коду ===")
        print("1. Откройте Telegram на телефоне")
        print("2. Перейдите в Настройки -> Устройства -> Подключить устройство")
        print("3. Наведите камеру на QR-код ниже:\n")

        qr = qrcode.QRCode(border=1)
        qr.add_data(qr_login.url)
        qr.print_ascii(invert=True)

        try:
            qr_login.wait(timeout=60)
        except SessionPasswordNeededError:
            password = input("\nВключена двухэтапная аутентификация. Введите облачный пароль: ")
            self.client.sign_in(password=password)

        print("\nУспешная авторизация!")

    def get_channel_entity(self, channel_input: str) -> Entity:
        """Проверяет существование канала и возвращает его объект."""
        try:
            return self.client.get_entity(channel_input)
        except Exception as err:
            raise ValueError(f"Канал '{channel_input}' не найден или нет доступа ({err})") from err

    def get_channel_bounds(self, entity: Entity) -> tuple[int | None, int | None]:
        """Возвращает (ID самого нового поста, точный индекс самого старого поста с конца)."""
        result = self.client.get_messages(entity, limit=1)
        if not result:
            return None, None

        latest_id = result[0].id
        # result.total — точное число существующих сообщений без учета удаленных.
        total_posts = getattr(result, "total", None)
        max_offset = max(0, total_posts - 1) if total_posts is not None else None
        return latest_id, max_offset

    @staticmethod
    def _has_image(message: Message) -> bool:
        if message.photo:
            return True
        if message.document and message.document.mime_type:
            return message.document.mime_type.startswith("image/")
        return False

    @staticmethod
    def _save_image(message: Message, save_dir: Path) -> bool:
        """Сохраняет картинку из поста. Возвращает True, если файл был записан."""
        file_prefix = str(save_dir / f"{message.id}_")
        return message.download_media(file=file_prefix) is not None

    @staticmethod
    def _progress_text(downloaded: int, skipped: int) -> str:
        return f"скачано: {downloaded}, пропущено: {skipped}"

    def format_checked_spans_reverse(self, entity: Entity, checked_spans: list[list[int]]) -> str:
        """Быстро переводит интервалы ID в диапазоны с конца без скачивания всей истории канала."""
        if not checked_spans:
            return "нет"

        latest_id, _ = self.get_channel_bounds(entity)
        if latest_id is None:
            return "нет"

        index_ranges: list[list[int]] = []
        for span_min_id, span_max_id in checked_spans:
            start_idx = max(0, latest_id - span_max_id)
            end_idx = max(0, latest_id - span_min_id)
            index_ranges.append([start_idx, end_idx])

        # Склеиваем пересекающиеся диапазоны.
        merged: list[list[int]] = []
        for start_idx, end_idx in sorted(index_ranges):
            if not merged or start_idx > merged[-1][1] + 1:
                merged.append([start_idx, end_idx])
            else:
                merged[-1][1] = max(merged[-1][1], end_idx)

        return ", ".join(f"{s}-{e}" if s != e else f"{s}" for s, e in merged)

    def download_range(self, entity: Entity, start_from_latest: int, end_from_latest: int) -> None:
        """Скачивает картинки строго в диапазоне индексов с конца [start_from_latest .. end_from_latest]."""
        channel_title = getattr(entity, "title", str(entity.id))
        save_dir = self.storage.get_channel_dir(channel_title, create=True)
        with_images, without_images, checked_spans = self.storage.get_channel_history(save_dir)
        already_checked = with_images | without_images

        count = end_from_latest - start_from_latest + 1
        print(f"\nПроверка постов с {start_from_latest}-го по {end_from_latest}-й с конца (всего {count} шт.)...")

        downloaded_now = 0
        skipped_now = 0
        processed_ids: list[int] = []

        messages_iter = self.client.iter_messages(entity, limit=count, add_offset=start_from_latest)

        try:
            with tqdm(
                messages_iter,
                total=count,
                desc="Загрузка",
                unit=" пост",
                bar_format="{l_bar}{bar:25}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {postfix}]",
            ) as progress_bar:
                progress_bar.set_postfix_str(self._progress_text(downloaded_now, skipped_now))

                for message in progress_bar:
                    processed_ids.append(message.id)

                    if message.id in already_checked:
                        skipped_now += 1
                    elif self._has_image(message):
                        if self._save_image(message, save_dir):
                            downloaded_now += 1
                            with_images.add(message.id)
                            already_checked.add(message.id)
                    else:
                        without_images.add(message.id)
                        already_checked.add(message.id)

                    progress_bar.set_postfix_str(self._progress_text(downloaded_now, skipped_now))
        finally:
            if processed_ids:
                checked_spans.append([min(processed_ids), max(processed_ids)])
            self.storage.save_channel_history(save_dir, with_images, without_images, checked_spans)

        print(f"\nГотово! Новых картинок: {downloaded_now} | Пропущено (уже проверены): {skipped_now}")

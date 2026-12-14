from download_pictures_from_telegram_classes.TelegramImageDownloader import TelegramImageDownloader
from download_pictures_from_telegram_classes.MediaStorage import MediaStorage


class InteractiveCLI:
    """Отвечает за диалог с пользователем в консоли."""

    def __init__(self, downloader: TelegramImageDownloader, storage: MediaStorage):
        self.downloader = downloader
        self.storage = storage

    @staticmethod
    def _ask_int(prompt: str, min_val: int = 0) -> int:
        while True:
            raw = input(prompt).strip()
            if raw.isdigit():
                value = int(raw)
                if value >= min_val:
                    return value
            print(f"Ошибка: введите целое число >= {min_val}.")

    def run(self) -> None:
        print("=== Telegram Image Downloader ===")
        while True:
            recent_channels = self.storage.get_recent_channels(limit=9)

            if recent_channels:
                print("\nПоследние использованные каналы:")
                for idx, ch in enumerate(recent_channels, start=1):
                    print(f"  {idx}. {ch['title']} ({ch['identifier']})")
                prompt = "\nВведите цифру (1-9), @username или ссылку на канал (или 'exit' для выхода): "
            else:
                prompt = "\nВведите @username или ссылку на канал (или 'exit' для выхода): "

            user_input = input(prompt).strip()
            if user_input.lower() in ("exit", "quit", "выход"):
                break
            if not user_input:
                continue

            # Проверяем, выбрал ли пользователь номер из списка (1..9)
            if user_input.isdigit() and int(user_input) in range(1, len(recent_channels) + 1):
                channel_target = recent_channels[int(user_input) - 1]["identifier"]
            else:
                channel_target = user_input

            try:
                entity = self.downloader.get_channel_entity(channel_target)
            except ValueError as err:
                print(f"Ошибка: {err}")
                continue

            title = getattr(entity, "title", str(channel_target))
            # Сохраняем канал в историю последних использованных (сохраняем @username или числовой ID)
            username = getattr(entity, "username", None)
            saved_identifier = f"@{username}" if username else entity.id
            self.storage.add_recent_channel(title=title, identifier=saved_identifier)

            channel_dir = self.storage.get_channel_dir(title, create=False)

            with_images, without_images, checked_spans = self.storage.get_channel_history(channel_dir)
            total_checked = with_images | without_images

            _, max_offset = self.downloader.get_channel_bounds(entity)

            print(f"\nКанал найден: «{title}»")
            if max_offset is not None:
                print(f"Доступный диапазон постов с конца: от 0 (самый свежий) до {max_offset} (самый старый)")

            if total_checked or checked_spans:
                # Если старый лог был без checked_spans, восстанавливаем интервал из известных ID
                if not checked_spans and total_checked:
                    checked_spans = [[min(total_checked), max(total_checked)]]
                ranges_str = self.downloader.format_checked_spans_reverse(entity, checked_spans)

                print(f"\nСтатус: канал уже проверялся (проверено постов: {len(total_checked)}, с картинками: {len(with_images)})")
                print(f"Проверенные промежутки с конца (0 — самый недавний): {ranges_str}")
            else:
                print("Статус: посты по этому каналу еще не проверялись.")

            start_post = self._ask_int("\nС какого поста от конца начать? (0 — самый недавний): ", min_val=0)
            end_post = self._ask_int(f"По какой пост от конца скачать? (не меньше {start_post}): ", min_val=start_post)

            self.downloader.download_range(entity=entity, start_from_latest=start_post, end_from_latest=end_post)
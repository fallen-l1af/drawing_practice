from PyQt6.QtCore import QSize, QTimer, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication, QMessageBox, QVBoxLayout, QWidget


from pathlib import Path

from drawing_practice_classes.HudOverlay import HudOverlay
from drawing_practice_classes.ImagePool import ImagePool
from drawing_practice_classes.PixmapCache import PixmapCache
from drawing_practice_classes.ZoomableImageLabel import ZoomableImageLabel


class SlideshowWindow(QWidget):
    """Полноэкранное окно практики: владеет сессией, вводом и сборкой экрана."""

    def __init__(
        self,
        pool: ImagePool,
        target_count: int,
        seconds_per_image: int,
        prefetch_ahead: int = 3,
        zoom_factor: int = 3,
        prefetch_behind: int = 3,
    ):
        super().__init__()
        self.pool = pool
        self.target_count = target_count
        self.seconds_per_image = seconds_per_image
        # Сколько будущих (ещё не показанных) картинок подгружать в кэш заранее.
        self.prefetch_ahead = prefetch_ahead
        # Сколько предыдущих картинок из истории держать в кэше для листания назад.
        self.prefetch_behind = prefetch_behind

        # Состояние сессии.
        self.current_index = 0
        self.remaining_seconds = seconds_per_image
        self.is_paused = False
        # История показов: картинки в порядке, в котором их видел пользователь.
        # Текущая картинка тоже лежит в истории, history_pos указывает на неё.
        self.history: list[Path] = []
        self.history_pos: int = -1
        # Путь картинки, которая должна отображаться сейчас (для загрузки).
        self._current_display_path: Path | None = None

        self.setWindowTitle("Drawing Practice")
        self.setStyleSheet("background-color: black;")
        self.setCursor(Qt.CursorShape.BlankCursor)

        # Экран собирается из картинки и плавающего HUD-слоя.
        self.image_label = ZoomableImageLabel(zoom_factor, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.image_label)

        # HUD не входит в layout: он растягивается поверх картинки.
        self.hud = HudOverlay(self)
        self.hud.setGeometry(self.rect())
        self.hud.raise_()

        self.cache = PixmapCache(self)
        self.cache.ready.connect(self._on_pixmap_ready)
        self.cache.failed.connect(self._on_image_failed)

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_tick)

        # Таймер автоскрытия курсора: прячет его через секунду после движения.
        self._cursor_hide_timer = QTimer(self)
        self._cursor_hide_timer.setSingleShot(True)
        self._cursor_hide_timer.setInterval(1000)
        self._cursor_hide_timer.timeout.connect(self._hide_cursor)

        # Движение мыши над картинкой показывает курсор и перезапускает таймер.
        # HUD прозрачен для мыши, поэтому события движения доходят до картинки.
        self.image_label.mouse_moved.connect(self._reveal_cursor)

        self.pool.reset_session()

    def start(self) -> None:
        """Показывает окно на весь экран и запускает первую картинку."""
        self.showFullScreen()
        self.setCursor(Qt.CursorShape.BlankCursor)
        # Первую картинку показываем после того, как окно получит финальный
        # полноэкранный размер (иначе она отрендерится в крошечном размере).
        QTimer.singleShot(0, self.next_image)

    # --- загрузка картинок -------------------------------------------------

    def _size(self) -> QSize:
        return QSize(self.width(), self.height())

    def _prefetch(self, path: Path, priority: int = 0) -> None:
        """Ставит картинку в фоновую очередь, если её ещё нет в кэше."""
        self.cache.request(path, self._size(), priority)

    def _history_window(self) -> list[Path]:
        """Картинки истории вокруг текущей позиции: до N назад и до N вперёд."""
        if self.prefetch_behind <= 0 and self.prefetch_ahead <= 0:
            return []
        start = max(0, self.history_pos - self.prefetch_behind)
        stop = min(len(self.history), self.history_pos + 1 + self.prefetch_ahead)
        return self.history[start:stop]

    def _retained_paths(self) -> set[Path]:
        """Картинки, которые разрешено держать в кэше: текущая, будущие и история."""
        paths = set(self.pool.peek_upcoming(self.prefetch_ahead))
        paths.update(self._history_window())
        if self._current_display_path is not None:
            paths.add(self._current_display_path)
        return paths

    def _apply_retention(self) -> None:
        """Сужает кэш до окна «предыдущие + текущая + следующие»."""
        self.cache.set_retention(self._retained_paths(), self._size())

    def _prefetch_upcoming(self) -> None:
        """Подгружает несколько будущих картинок из пула.

        Ближайшей следующей картинке даём максимальный приоритет, чтобы переход
        на неё был мгновенным, а послеследующие догружаются в фоне.
        """
        for i, path in enumerate(self.pool.peek_upcoming(self.prefetch_ahead)):
            self._prefetch(path, priority=self.prefetch_ahead - i)

    def _prefetch_neighbors(self) -> None:
        """Заранее подгружает картинки истории вокруг текущей позиции."""
        for path in self._history_window():
            self._prefetch(path)

    def _on_pixmap_ready(self, path: Path, size: QSize, pixmap) -> None:
        # Показываем, только если актуальны и картинка, и размер окна.
        if path == self._current_display_path and size == self._size():
            self.image_label.show_fitted(pixmap)

    def _on_image_failed(self, path: Path) -> None:
        if path == self._current_display_path:
            self.image_label.show_error(f"Ошибка загрузки файла:\n{path.name}")

    # --- отображение и история --------------------------------------------

    def _display(self, path: Path) -> None:
        """Отображает картинку, не трогая таймер и историю."""
        self._current_display_path = path
        # Сужаем кэш до актуального окна, чтобы память не росла с числом картинок.
        self._apply_retention()
        # Текущая картинка всегда грузится с максимальным приоритетом.
        cached = self.cache.request(path, self._size(), priority=self.prefetch_ahead + 10)
        if cached is not None:
            self.image_label.show_fitted(cached)
        # Подгружаем соседей по истории и будущие картинки из пула.
        self._prefetch_neighbors()
        self._prefetch_upcoming()

    def _show_new_image(self, path: Path) -> None:
        """Показывает новую картинку: запоминает её в истории и перезапускает отсчёт."""
        # Отрезаем «хвост» вперёд, если пользователь вернулся назад и начал новую ветку.
        del self.history[self.history_pos + 1:]
        self.history.append(path)
        self.history_pos = len(self.history) - 1

        self._display(path)
        self.remaining_seconds = self.seconds_per_image
        self.is_paused = False
        self._update_hud()
        self.timer.start()

    def next_image(self) -> None:
        if self.current_index >= self.target_count:
            self._finish("Сессия завершена! Отличная практика.")
            return
        next_path = self.pool.pop_next()
        if next_path is None:
            self._finish("В выбранной папке закончились уникальные картинки.")
            return
        self.current_index += 1
        self._show_new_image(next_path)

    def skip_image(self) -> None:
        next_path = self.pool.pop_next()
        if next_path is None:
            self.timer.stop()
            QMessageBox.information(self, "Нет картинок", "Больше не осталось неиспользованных картинок.")
            self.timer.start()
            return
        self._show_new_image(next_path)

    def _step_back(self) -> None:
        """Показывает предыдущую картинку из истории. На первой — ничего не делает."""
        if self.history_pos <= 0:
            return
        self.history_pos -= 1
        self._display(self.history[self.history_pos])
        # Пока смотрим историю, отсчёт текущей картинки заморожен.
        self.timer.stop()
        self._update_hud()

    def _step_forward(self) -> None:
        """Шагает вперёд по истории; на последней возвращается к живому отсчёту."""
        if self.history_pos >= len(self.history) - 1:
            return
        self.history_pos += 1
        self._display(self.history[self.history_pos])
        if self._is_reviewing():
            self.timer.stop()
        elif not self.is_paused:
            self.timer.start()
        self._update_hud()

    def _is_reviewing(self) -> bool:
        """True, если открыта картинка из истории, а не последняя показанная."""
        return 0 <= self.history_pos < len(self.history) - 1

    # --- таймер, пауза, HUD -----------------------------------------------

    def _on_tick(self) -> None:
        if self.is_paused or self._is_reviewing():
            return
        self.remaining_seconds -= 1
        if self.remaining_seconds <= 0:
            self.next_image()
        else:
            self._update_hud()

    def toggle_pause(self) -> None:
        # В режиме просмотра истории пауза не имеет смысла.
        if self._is_reviewing():
            return
        self.is_paused = not self.is_paused
        if self.is_paused:
            self.timer.stop()
            self._reveal_cursor()
        else:
            self.timer.start()
        self._update_hud()

    def _update_hud(self) -> None:
        text, color = self._hud_state()
        self.hud.set_state(text, color)

    def _hud_state(self) -> tuple[str, str]:
        if self._is_reviewing():
            text = (
                f"ПРОСМОТР {self.history_pos + 1}/{len(self.history)}"
                f"  |  {self.current_index}/{self.target_count}"
            )
            return text, "#64B5F6"

        mins, secs = divmod(self.remaining_seconds, 60)
        time_str = f"{mins:02d}:{secs:02d}" if mins > 0 else f"{secs}s"
        pause_tag = " [ПАУЗА]" if self.is_paused else ""
        text = f"{time_str}{pause_tag}  |  {self.current_index}/{self.target_count}"
        return text, "#FFD54F" if self.is_paused else "#F0F0F0"

    # --- курсор ------------------------------------------------------------

    def _reveal_cursor(self) -> None:
        """Показывает курсор и перезапускает таймер автоскрытия."""
        self.unsetCursor()
        self._cursor_hide_timer.start()

    def _hide_cursor(self) -> None:
        """Прячет курсор (вызывается таймером через секунду после движения)."""
        self.setCursor(Qt.CursorShape.BlankCursor)

    # --- жизненный цикл окна и ввод ---------------------------------------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.hud.setGeometry(self.rect())
        self.hud.raise_()
        if self._current_display_path is not None:
            # Размер сменился — старые варианты pixmap-ов больше не нужны.
            self._apply_retention()
            cached = self.cache.request(
                self._current_display_path,
                self._size(),
                priority=self.prefetch_ahead + 10,
            )
            if cached is not None:
                self.image_label.show_fitted(cached)

    def _finish(self, message: str) -> None:
        self.timer.stop()
        self.unsetCursor()
        QMessageBox.information(self, "Готово", message)
        self.close()
        QApplication.quit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Right:
            if self._is_reviewing():
                self._step_forward()
            else:
                self.skip_image()
        elif key == Qt.Key.Key_Left:
            self._step_back()
        elif key == Qt.Key.Key_Space:
            self.toggle_pause()
        elif key == Qt.Key.Key_Escape:
            self.timer.stop()
            self.close()
        else:
            super().keyPressEvent(event)

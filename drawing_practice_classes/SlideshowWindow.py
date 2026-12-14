from drawing_practice_classes.ImagePool import ImagePool


from PyQt6.QtCore import QSize, QThreadPool, QTimer, Qt
from PyQt6.QtGui import QImage, QKeyEvent, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox, QVBoxLayout, QWidget


from pathlib import Path

from drawing_practice_classes._ImageLoadTask import _ImageLoadTask


class SlideshowWindow(QWidget):
    """Полноэкранное окно для практики рисования с черным фоном, таймером и управлением."""

    def __init__(self, pool: ImagePool, target_count: int, seconds_per_image: int, prefetch_ahead: int = 3, zoom_factor: int = 3):
        super().__init__()
        self.pool = pool
        self.target_count = target_count
        self.seconds_per_image = seconds_per_image

        # Сколько будущих (ещё не показанных) картинок подгружать в кэш заранее.
        self.prefetch_ahead = prefetch_ahead

        # Во сколько раз увеличивать картинку по клику.
        self.zoom_factor = zoom_factor

        # Нормальный (не увеличенный) pixmap текущей картинки — база для зума,
        # и признак того, что сейчас показан увеличенный фрагмент.
        self._fitted_pixmap: QPixmap | None = None
        self._is_zoomed = False

        self.current_index = 0
        self.remaining_seconds = seconds_per_image
        self.is_paused = False
        self._current_pixmap: QPixmap | None = None

        # Путь картинки, которая должна отображаться сейчас (для асинхронной загрузки).
        self._current_display_path: Path | None = None

        # Кэш уже декодированных и отмасштабированных pixmap-ов.
        # Ключ — (путь, ширина, высота), т.к. масштаб зависит от размера окна.
        self._pixmap_cache: dict[tuple, QPixmap] = {}

        # Фоновый пул потоков и ссылки на активные задачи, чтобы Qt их не удалил раньше времени.
        # Ключ — cache_key (путь + размер), чтобы запросы под разные размеры не конфликтовали.
        self._thread_pool = QThreadPool.globalInstance()
        # Несколько потоков, чтобы подгружать будущие картинки параллельно.
        self._thread_pool.setMaxThreadCount(4)
        self._loading_tasks: dict[tuple, _ImageLoadTask] = {}

        # Последний применённый цвет HUD, чтобы не переразбирать CSS на каждом тике.
        self._hud_color: str | None = None

        # История показов: картинки в том порядке, в котором их видел пользователь.
        # Текущая картинка тоже лежит в истории, history_pos указывает на неё.
        self.history: list[Path] = []
        self.history_pos: int = -1

        self.setWindowTitle("Drawing Practice")
        self.setStyleSheet("background-color: black;")
        self.setCursor(Qt.CursorShape.BlankCursor)

        # Виджет для вывода картинки на весь экран
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet("background-color: black;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.image_label)

        # Плавающий HUD-блок в правом нижнем углу (таймер и прогресс)
        self.hud_label = QLabel(self)
        self.hud_label.setStyleSheet(
            """
            QLabel {
                background-color: rgba(18, 18, 18, 210);
                color: #F0F0F0;
                border: 1px solid #3A3A3A;
                border-radius: 6px;
                padding: 8px 14px;
                font-family: monospace;
                font-size: 20px;
                font-weight: bold;
            }
            """
        )

        # Плавающая подсказка управления снизу по центру
        self.hint_label = QLabel(
            "[Пробел] Пауза   |   [←] Назад   |   [→] Пропустить / Вперёд   |   [ЛКМ] Увеличить / Сброс   |   [Esc] Выход",
            self,
        )
        self.hint_label.setStyleSheet(
            """
            QLabel {
                background-color: rgba(18, 18, 18, 175);
                color: #AAAAAA;
                border: 1px solid #2E2E2E;
                border-radius: 6px;
                padding: 8px 16px;
                font-family: sans-serif;
                font-size: 13px;
            }
            """
        )


        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._on_tick)

        # Таймер автоскрытия курсора: одиночный, прячет курсор через 1 секунду
        # после последнего движения мыши.
        self._cursor_hide_timer = QTimer(self)
        self._cursor_hide_timer.setSingleShot(True)
        self._cursor_hide_timer.setInterval(1000)
        self._cursor_hide_timer.timeout.connect(self._hide_cursor)

        # Отслеживание мыши нужно, чтобы получать движения без нажатых кнопок.
        # Включаем на окне и на всех дочерних виджетах, перекрывающих экран
        # (картинка, HUD, подсказка), иначе движение «съедается» ими.
        self.setMouseTracking(True)
        self.image_label.setMouseTracking(True)
        self.hud_label.setMouseTracking(True)
        self.hint_label.setMouseTracking(True)

        self.pool.reset_session()

    def start(self) -> None:
        """Показывает окно на весь экран и запускает первую картинку."""
        self.showFullScreen()
        self.setCursor(Qt.CursorShape.BlankCursor)
        # Показываем первую картинку только после того, как окно получит
        # финальный полноэкранный размер (иначе она отрендерится в крошечном размере).
        QTimer.singleShot(0, self.next_image)

    def _cache_key(self, path: Path) -> tuple[Path, int, int]:
        """Ключ кэша: путь + текущий размер окна (pixmap-ы закэшированы под этот размер)."""
        return (path, self.width(), self.height())

    def _apply_pixmap(self, pixmap: QPixmap) -> None:
        """Показывает нормальный (не увеличенный) pixmap и делает его базой для зума."""
        self._fitted_pixmap = pixmap
        self._is_zoomed = False
        self._set_display_pixmap(pixmap)

    def _set_display_pixmap(self, pixmap: QPixmap) -> None:
        """Низкоуровневая установка pixmap-а в метку (без изменения состояния зума)."""
        self._current_pixmap = pixmap
        self.image_label.setText("")
        self.image_label.setStyleSheet("background-color: black;")
        self.image_label.setPixmap(pixmap)

    def _make_zoomed_pixmap(self, source: QPixmap, hx: int, hy: int) -> QPixmap:
        """Строит увеличенный вид с центром в точке (hx, hy) в системе экрана.

        Картинка кладётся по центру на холст размером с экран (чёрный фон). Из
        холста вырезается окно размером «экран / zoom» с центром в клике и
        растягивается до полного экрана БЕЗ сохранения пропорций: стороны не
        ограничиваем, а всё, что вышло за края, остаётся чёрным (обрезается экраном).
        """
        vw = self.image_label.width()
        vh = self.image_label.height()
        if vw <= 0 or vh <= 0 or source.isNull():
            return source

        # Холст размером с экран: исходная (подогнанная) картинка по центру.
        canvas = QPixmap(vw, vh)
        canvas.fill(Qt.GlobalColor.black)
        off_x = (vw - source.width()) // 2
        off_y = (vh - source.height()) // 2
        painter = QPainter(canvas)
        painter.drawPixmap(off_x, off_y, source)
        painter.end()

        zoom = max(2, self.zoom_factor)
        # Окно вырезаем по пропорциям ЭКРАНА, а не картинки.
        zw = max(1, int(round(vw / zoom)))
        zh = max(1, int(round(vh / zoom)))
        wx = int(round(hx - zw / 2))
        wy = int(round(hy - zh / 2))

        # Берём пересечение окна с холстом, остальное оставляем чёрным — так
        # точка клика всегда остаётся в центре получаемого вида.
        sx0 = max(0, wx)
        sy0 = max(0, wy)
        sx1 = min(vw, wx + zw)
        sy1 = min(vh, wy + zh)
        cw = max(0, sx1 - sx0)
        ch = max(0, sy1 - sy0)

        window = QPixmap(zw, zh)
        window.fill(Qt.GlobalColor.black)
        if cw > 0 and ch > 0:
            painter = QPainter(window)
            painter.drawPixmap(sx0 - wx, sy0 - wy, canvas.copy(sx0, sy0, cw, ch))
            painter.end()

        # Растягиваем до полного экрана без сохранения пропорций.
        return window.scaled(
            vw,
            vh,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    def _toggle_zoom(self, pos) -> None:
        """Первый клик по картинке — увеличение в точке клика, второй — сброс."""
        if self._fitted_pixmap is None:
            return

        if self._is_zoomed:
            self._apply_pixmap(self._fitted_pixmap)  # возврат к нормальному виду
            return

        label = self.image_label
        # Координаты клика в системе координат метки.
        local = label.mapFrom(self, pos)
        lw, lh = label.width(), label.height()
        pw, ph = self._fitted_pixmap.width(), self._fitted_pixmap.height()

        # Метка выравнивает pixmap по центру, поэтому считаем смещение.
        off_x = (lw - pw) // 2
        off_y = (lh - ph) // 2
        px = local.x() - off_x
        py = local.y() - off_y

        # Клик вне самой картинки — ничего не делаем.
        if px < 0 or py < 0 or px >= pw or py >= ph:
            return

        # Центр зума передаём в координатах вьюпорта (метки), а не внутри картинки.
        zoomed = self._make_zoomed_pixmap(self._fitted_pixmap, local.x(), local.y())
        self._is_zoomed = True
        self._set_display_pixmap(zoomed)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_zoom(event.position().toPoint())
        super().mousePressEvent(event)

    def _reveal_cursor(self) -> None:
        """Показывает курсор и перезапускает таймер автоскрытия."""
        self.unsetCursor()
        self._cursor_hide_timer.start()

    def _hide_cursor(self) -> None:
        """Прячет курсор (вызывается таймером через секунду после движения)."""
        self.setCursor(Qt.CursorShape.BlankCursor)

    def mouseMoveEvent(self, event) -> None:
        # Пока мышь двигается — курсор виден; спустя секунду после остановки он исчезнет.
        self._reveal_cursor()
        super().mouseMoveEvent(event)

    def _prefetch(self, path: Path, priority: int = 0) -> None:
        """Ставит картинку в фоновую очередь, если её ещё нет в кэше и она не грузится.

        Чем выше priority, тем раньше задача будет запущена пулом потоков.
        """
        key = self._cache_key(path)
        if key in self._pixmap_cache:
            return
        if key in self._loading_tasks:
            return  # загрузка под этот размер уже идёт

        task = _ImageLoadTask(path, QSize(self.width(), self.height()), key)
        task.signals.finished.connect(self._on_image_loaded)
        task.signals.failed.connect(self._on_image_failed)
        self._loading_tasks[key] = task
        self._thread_pool.start(task, priority)

    def _prefetch_upcoming(self) -> None:
        """Подгружает несколько будущих (ещё не показанных) картинок из пула.

        Ближайшей следующей картинке даём максимальный приоритет, чтобы переход
        на неё был мгновенным, а послеследующие догружаются в фоне.
        """
        upcoming = self.pool.peek_upcoming(self.prefetch_ahead)
        for i, path in enumerate(upcoming):
            # Первой (следующей) — высокий приоритет, остальным — по убыванию.
            self._prefetch(path, priority=self.prefetch_ahead - i)

    def _request_image(self, path: Path, priority: int = 0) -> None:
        """Показывает картинку из кэша или запускает её фоновую загрузку."""
        cached = self._pixmap_cache.get(self._cache_key(path))
        if cached is not None:
            # Уже готово — показываем мгновенно, без обращения к диску и без подвисания.
            self._apply_pixmap(cached)
            return
        self._prefetch(path, priority=priority)

    def _prefetch_neighbors(self) -> None:
        """Заранее подгружает предыдущую и следующую картинки из истории."""
        for offset in (-1, 1):
            idx = self.history_pos + offset
            if 0 <= idx < len(self.history):
                self._prefetch(self.history[idx])

    def _on_image_loaded(self, cache_key: tuple, path: Path, image: QImage) -> None:
        self._loading_tasks.pop(cache_key, None)
        pixmap = QPixmap.fromImage(image)
        self._pixmap_cache[cache_key] = pixmap
        # Показываем, только если актуальна и картинка, и размер окна.
        if path == self._current_display_path and cache_key == self._cache_key(path):
            self._apply_pixmap(pixmap)

    def _on_image_failed(self, cache_key: tuple, path: Path) -> None:
        self._loading_tasks.pop(cache_key, None)
        if path == self._current_display_path:
            self._current_pixmap = None
            self.image_label.setPixmap(QPixmap())
            self.image_label.setText(f"Ошибка загрузки файла:\n{path.name}")
            self.image_label.setStyleSheet("color: red; font-size: 18px;")

    def _update_scaled_image(self) -> None:
        """Переприменяет текущую картинку под изменившийся размер окна."""
        if self._current_display_path is not None:
            # Сначала пробуем отдать уже готовую версию под новый размер,
            # если её нет — _request_image запустит фоновую загрузку.
            self._request_image(self._current_display_path, priority=self.prefetch_ahead + 10)

    def _is_reviewing(self) -> bool:
        """True, если открыта картинка из истории, а не последняя показанная."""
        return 0 <= self.history_pos < len(self.history) - 1

    def _update_hud(self) -> None:
        if self._is_reviewing():
            hud_text = (
                f"ПРОСМОТР {self.history_pos + 1}/{len(self.history)}"
                f"  |  {self.current_index}/{self.target_count}"
            )
            color = "#64B5F6"
        else:
            mins, secs = divmod(self.remaining_seconds, 60)
            time_str = f"{mins:02d}:{secs:02d}" if mins > 0 else f"{secs}s"
            pause_tag = " [ПАУЗА]" if self.is_paused else ""
            hud_text = f"{time_str}{pause_tag}  |  {self.current_index}/{self.target_count}"
            color = "#FFD54F" if self.is_paused else "#F0F0F0"

        self.hud_label.setText(hud_text)
        # Переразбираем CSS только при смене цвета, а не на каждом тике таймера.
        if color != self._hud_color:
            self._hud_color = color
            self.hud_label.setStyleSheet(
                f"""
                QLabel {{
                    background-color: rgba(18, 18, 18, 210);
                    color: {color};
                    border: 1px solid #3A3A3A;
                    border-radius: 6px;
                    padding: 8px 14px;
                    font-family: monospace;
                    font-size: 20px;
                    font-weight: bold;
                }}
                """
            )

        margin = 24
        gap = 8

        # 1. Подсказка управления в самом правом нижнем углу
        self.hint_label.adjustSize()
        hint_x = self.width() - self.hint_label.width() - margin
        hint_y = self.height() - self.hint_label.height() - margin
        self.hint_label.move(hint_x, hint_y)
        self.hint_label.raise_()

        # 2. Таймер и прогресс прямо над подсказкой, выровненные по правому краю
        self.hud_label.adjustSize()
        hud_x = self.width() - self.hud_label.width() - margin
        hud_y = hint_y - self.hud_label.height() - gap
        self.hud_label.move(hud_x, hud_y)
        self.hud_label.raise_()



    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_scaled_image()
        self._update_hud()

    def _on_tick(self) -> None:
        if self.is_paused or self._is_reviewing():
            return
        self.remaining_seconds -= 1
        if self.remaining_seconds <= 0:
            self.next_image()
        else:
            self._update_hud()

    def _display(self, path: Path) -> None:
        """Отображает картинку, не трогая таймер и историю."""
        self._current_display_path = path
        # Текущая картинка всегда грузится с максимальным приоритетом.
        self._request_image(path, priority=self.prefetch_ahead + 10)
        # Подгружаем соседей по истории, чтобы листание назад/вперёд было мгновенным.
        self._prefetch_neighbors()
        # Подгружаем будущие картинки из пула заранее, чтобы следующий переход
        # на новую картинку был без микроподвисания.
        self._prefetch_upcoming()

    def _show_new_image(self, path: Path) -> None:
        """Показывает новую картинку: запоминает её в истории и перезапускает отсчёт."""
        # Отрезаем возможный «хвост» вперёд, если пользователь вернулся назад и начал новую ветку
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
        # Пока смотрим историю, отсчёт текущей картинки заморожен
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

    def toggle_pause(self) -> None:
        # В режиме просмотра истории пауза не имеет смысла
        if self._is_reviewing():
            return
        self.is_paused = not self.is_paused
        if self.is_paused:
            self.timer.stop()
            # При паузе курсор ведёт себя так же: показан при движении, скрыт через секунду.
            self._reveal_cursor()
        else:
            self.timer.start()
        self._update_hud()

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
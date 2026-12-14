from drawing_practice_classes.ImagePool import ImagePool
from drawing_practice_classes.SlideshowWindow import SlideshowWindow
from drawing_practice_classes.UiStrings import HINT_TEXT


from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


from pathlib import Path


class LauncherWindow(QWidget):
    """Стартовое окно настройки сессии практики."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Практика рисования — Настройки")
        # Ширина рассчитана так, чтобы строка подсказки помещалась целиком.
        self.setFixedWidth(680)
        self.slideshow: SlideshowWindow | None = None

        default_dir = Path("~/Downloads/Telegram/Pictures").expanduser()
        if not default_dir.exists():
            default_dir = Path.home()

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(20, 20, 20, 20)
        self._layout.setSpacing(12)

        # Выбор папки
        self._layout.addWidget(QLabel("<b>Папка с референсами (включая подпапки):</b>"))
        folder_row = QHBoxLayout()
        self.folder_input = QLineEdit(str(default_dir))
        browse_btn = QPushButton("Обзор...")
        browse_btn.clicked.connect(self._choose_folder)
        folder_row.addWidget(self.folder_input)
        folder_row.addWidget(browse_btn)
        self._layout.addLayout(folder_row)

        # Основные настройки: режим, количество и время
        form = QFormLayout()
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Рандомные картинки", "Подряд идущие картинки (со случайного места)"])
        self.count_input = QLineEdit("20")
        self.seconds_input = QLineEdit("30")

        form.addRow("Режим показа:", self.mode_combo)
        form.addRow("Количество картинок:", self.count_input)
        form.addRow("Секунд на одну картинку:", self.seconds_input)
        self._layout.addLayout(form)

        # Нижняя строка управления: подсказка слева, кнопка-стрелка справа.
        # Она всегда на месте — секция доп. настроек раскрывается ПОД ней.
        hint = QLabel(HINT_TEXT)
        hint.setStyleSheet("color: #777777; font-size: 12px;")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.advanced_btn = QPushButton("▼")
        self.advanced_btn.setFixedSize(28, 24)
        self.advanced_btn.setToolTip("Показать дополнительные настройки")
        self.advanced_btn.setStyleSheet(
            "QPushButton { color: #AAAAAA; border: none; background: transparent; font-size: 14px; }"
            "QPushButton:hover { color: #FFFFFF; }"
        )
        self.advanced_btn.clicked.connect(self._toggle_advanced)

        control_row = QHBoxLayout()
        control_row.addWidget(hint)
        control_row.addStretch()
        control_row.addWidget(self.advanced_btn, 0, Qt.AlignmentFlag.AlignRight)
        self._layout.addLayout(control_row)

        # Дополнительные настройки — сворачиваемая секция, идёт сразу под строкой управления.
        self.advanced_section = QWidget()
        advanced_form = QFormLayout(self.advanced_section)
        advanced_form.setContentsMargins(0, 0, 0, 0)
        self.prefetch_input = QLineEdit("3")
        self.prefetch_behind_input = QLineEdit("3")
        self.zoom_input = QLineEdit("3")
        advanced_form.addRow("Предзагрузка вперёд (картинок):", self.prefetch_input)
        advanced_form.addRow("Кэш назад (картинок истории):", self.prefetch_behind_input)
        advanced_form.addRow("Множитель увеличения (клик по картинке):", self.zoom_input)
        self.advanced_section.setVisible(False)
        self._layout.addWidget(self.advanced_section)

        # Кнопка старта (всегда ниже секции доп. настроек)
        start_btn = QPushButton("Начать практику")
        start_btn.setStyleSheet(
            "background-color: #2E7D32; color: white; font-weight: bold; padding: 10px; font-size: 14px;"
        )
        start_btn.clicked.connect(self._start_practice)
        self._layout.addWidget(start_btn)

    def _toggle_advanced(self) -> None:
        """Разворачивает/сворачивает блок дополнительных настроек."""
        if self.advanced_section.isVisible():
            self.advanced_section.setVisible(False)
            self.advanced_btn.setText("▼")
            self.advanced_btn.setToolTip("Показать дополнительные настройки")
        else:
            self.advanced_section.setVisible(True)
            self.advanced_btn.setText("▲")
            self.advanced_btn.setToolTip("Скрыть дополнительные настройки")
        # Подгоняем окно под новое содержимое.
        self.adjustSize()

    def _choose_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Выберите папку с картинками", self.folder_input.text())
        if selected:
            self.folder_input.setText(selected)

    def _start_practice(self) -> None:
        folder = Path(self.folder_input.text()).expanduser()
        if not folder.exists() or not folder.is_dir():
            QMessageBox.critical(self, "Ошибка", "Указанная папка не существует.")
            return

        if not self.count_input.text().isdigit() or int(self.count_input.text()) < 1:
            QMessageBox.critical(self, "Ошибка", "Введите корректное количество картинок (целое число >= 1).")
            return

        if not self.seconds_input.text().isdigit() or int(self.seconds_input.text()) < 1:
            QMessageBox.critical(self, "Ошибка", "Введите корректное время в секундах (целое число >= 1).")
            return

        # 0 — предзагрузка отключена, поэтому допускаем значение >= 0.
        if not self.prefetch_input.text().isdigit():
            QMessageBox.critical(self, "Ошибка", "Введите корректное число предзагружаемых картинок (целое число >= 0).")
            return

        if not self.prefetch_behind_input.text().isdigit():
            QMessageBox.critical(self, "Ошибка", "Введите корректный размер кэша назад (целое число >= 0).")
            return

        if not self.zoom_input.text().isdigit() or int(self.zoom_input.text()) < 2:
            QMessageBox.critical(self, "Ошибка", "Введите корректный множитель увеличения (целое число >= 2).")
            return

        target_count = int(self.count_input.text())
        seconds = int(self.seconds_input.text())
        prefetch_ahead = int(self.prefetch_input.text())
        prefetch_behind = int(self.prefetch_behind_input.text())
        zoom_factor = int(self.zoom_input.text())

        is_sequential = self.mode_combo.currentIndex() == 1
        pool = ImagePool(folder, sequential=is_sequential)

        if not pool.all_images:
            QMessageBox.warning(self, "Пусто", "В выбранной папке (и её подпапках) не найдено картинок.")
            return

        if len(pool.all_images) < target_count:
            QMessageBox.warning(
                self,
                "Мало картинок",
                f"В папке найдено только {len(pool.all_images)} картинок. Сессия пройдет по всем доступным.",
            )
            target_count = len(pool.all_images)

        self.slideshow = SlideshowWindow(
            pool=pool,
            target_count=target_count,
            seconds_per_image=seconds,
            prefetch_ahead=prefetch_ahead,
            zoom_factor=zoom_factor,
            prefetch_behind=prefetch_behind,
        )
        self.slideshow.start()
        self.hide()

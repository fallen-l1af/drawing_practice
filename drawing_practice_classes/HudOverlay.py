from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QWidget


HINT_TEXT = (
    "[Пробел] Пауза   |   [←] Назад   |   [→] Пропустить / Вперёд"
    "   |   [ЛКМ] Увеличить / Сброс   |   [Esc] Выход"
)

_HUD_STYLE = """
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

_HINT_STYLE = """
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


class HudOverlay(QWidget):
    """Плавающий слой поверх картинки: таймер/прогресс и подсказка управления.

    Слой прозрачен для мыши, поэтому клики по нему доходят до картинки (зум).
    Раскладка выполняется в правом нижнем углу при каждом изменении размера.
    """

    MARGIN = 24
    GAP = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        # Клики и движения мыши не должны задерживаться этим слоем.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet("background: transparent;")

        self.hud_label = QLabel(self)
        self.hint_label = QLabel(HINT_TEXT, self)
        self.hint_label.setStyleSheet(_HINT_STYLE)

        self._color: str | None = None

    def set_state(self, text: str, color: str) -> None:
        """Обновляет текст и цвет HUD, переставляя блоки при изменении размера."""
        self.hud_label.setText(text)
        # Переразбираем CSS только при смене цвета, а не на каждом тике таймера.
        if color != self._color:
            self._color = color
            self.hud_label.setStyleSheet(_HUD_STYLE.format(color=color))
        self._reposition()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reposition()

    def _reposition(self) -> None:
        # 1. Подсказка управления в самом правом нижнем углу.
        self.hint_label.adjustSize()
        hint_x = self.width() - self.hint_label.width() - self.MARGIN
        hint_y = self.height() - self.hint_label.height() - self.MARGIN
        self.hint_label.move(hint_x, hint_y)
        self.hint_label.raise_()

        # 2. Таймер и прогресс прямо над подсказкой, по правому краю.
        self.hud_label.adjustSize()
        hud_x = self.width() - self.hud_label.width() - self.MARGIN
        hud_y = hint_y - self.hud_label.height() - self.GAP
        self.hud_label.move(hud_x, hud_y)
        self.hud_label.raise_()

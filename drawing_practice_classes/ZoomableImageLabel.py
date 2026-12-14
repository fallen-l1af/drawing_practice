from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import QLabel


def build_zoomed_pixmap(source: QPixmap, viewport: QSize, zoom_factor: int, center: QPoint) -> QPixmap:
    """Строит увеличенный вид с центром в точке center (в координатах метки).

    Картинка кладётся по центру на холст размером с экран (чёрный фон). Из
    холста вырезается окно размером «экран / zoom» с центром в клике и
    растягивается до полного экрана БЕЗ сохранения пропорций: стороны не
    ограничиваем, а всё, что вышло за края, остаётся чёрным (обрезается экраном).
    """
    vw, vh = viewport.width(), viewport.height()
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

    zoom = max(2, zoom_factor)
    # Окно вырезаем по пропорциям ЭКРАНА, а не картинки.
    zw = max(1, int(round(vw / zoom)))
    zh = max(1, int(round(vh / zoom)))
    wx = int(round(center.x() - zw / 2))
    wy = int(round(center.y() - zh / 2))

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


class ZoomableImageLabel(QLabel):
    """Метка с картинкой: показывает подогнанный pixmap и умеет зумить по клику."""

    # Пользователь двинул мышь над картинкой (для автоскрытия курсора).
    mouse_moved = pyqtSignal()

    def __init__(self, zoom_factor: int = 3, parent=None):
        super().__init__(parent)
        self.zoom_factor = max(2, zoom_factor)
        # Нормальный (не увеличенный) pixmap — база для зума.
        self._fitted_pixmap: QPixmap | None = None
        self._is_zoomed = False

        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background-color: black;")
        self.setMouseTracking(True)

    def show_fitted(self, pixmap: QPixmap) -> None:
        """Показывает нормальный (не увеличенный) pixmap и делает его базой для зума."""
        self._fitted_pixmap = pixmap
        self._is_zoomed = False
        self._set_pixmap(pixmap)

    def show_error(self, text: str) -> None:
        """Показывает сообщение об ошибке вместо картинки."""
        self._fitted_pixmap = None
        self._is_zoomed = False
        self.setPixmap(QPixmap())
        self.setText(text)
        self.setStyleSheet("color: red; font-size: 18px;")

    def toggle_zoom(self, pos: QPoint) -> None:
        """Первый клик — увеличение в точке клика, повторный — сброс."""
        if self._fitted_pixmap is None:
            return
        if self._is_zoomed:
            self.show_fitted(self._fitted_pixmap)
            return

        # Метка выравнивает pixmap по центру, поэтому считаем смещение.
        off_x = (self.width() - self._fitted_pixmap.width()) // 2
        off_y = (self.height() - self._fitted_pixmap.height()) // 2
        px = pos.x() - off_x
        py = pos.y() - off_y

        # Клик вне самой картинки — ничего не делаем.
        if px < 0 or py < 0 or px >= self._fitted_pixmap.width() or py >= self._fitted_pixmap.height():
            return

        zoomed = build_zoomed_pixmap(
            self._fitted_pixmap,
            self.size(),
            self.zoom_factor,
            pos,
        )
        self._is_zoomed = True
        self._set_pixmap(zoomed)

    def _set_pixmap(self, pixmap: QPixmap) -> None:
        """Низкоуровневая установка pixmap-а (без изменения состояния зума)."""
        self.setText("")
        self.setStyleSheet("background-color: black;")
        self.setPixmap(pixmap)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_zoom(event.position().toPoint())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        self.mouse_moved.emit()
        super().mouseMoveEvent(event)

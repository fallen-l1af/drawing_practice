import sys
from PyQt6.QtWidgets import (
    QApplication,
)

from drawing_practice_classes.LauncherWindow import LauncherWindow


def main() -> None:
    app = QApplication(sys.argv)
    window = LauncherWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

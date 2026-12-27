"""게임 위에 뜨는 엔트리 점검 창."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

STYLE = """
OverlayWindow { background: #14181f; border: 1px solid #3a4454; }
QLabel { color: #e8ecf2; font-family: "Malgun Gothic"; font-size: 14px; }
"""


class OverlayWindow(QWidget):
    opened = Signal()
    closed = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.resize(760, 560)
        self.message = QLabel(wordWrap=True)
        QVBoxLayout(self).addWidget(self.message)

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
            self.closed.emit()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.opened.emit()

    def show_message(self, text: str) -> None:
        self.message.setText(text)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.isVisible():
            self.toggle()
        else:
            super().keyPressEvent(event)

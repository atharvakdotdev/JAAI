import subprocess
import requests
import time
import sys
import os

os.environ['DESKTOP_MODE'] = '1'

from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel
)

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtWebEngineWidgets import QWebEngineView


FLASK_URL = "http://127.0.0.1:5000"

flask_process = None


def is_flask_running():
    try:
        requests.get(FLASK_URL, timeout=1)
        return True
    except:
        return False
import threading

import app as fapp
# Start Flask only if not already running
if not is_flask_running():


    flask_thread = threading.Thread(
        target=fapp.start,
        daemon=True
    )

    flask_thread.start()

    while not is_flask_running():
        time.sleep(0.5)


class BrowserWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("JAAI")
        self.resize(1200, 800)

        # Frameless window
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
        )

        # Main layout
        self.layout = QVBoxLayout()
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)

        # =========================
        # Title Bar
        # =========================

        self.titlebar = QWidget()
        self.titlebar.setFixedHeight(42)

        self.titlebar.setStyleSheet("""
            background: #0f0f0f;
            color: white;
        """)

        # Native dragging
        self.titlebar.mousePressEvent = self.titlebar_mouse_press

        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(8, 0, 8, 0)
        title_layout.setSpacing(4)

        # Navigation buttons
        self.back_btn = QPushButton("←")
        self.forward_btn = QPushButton("→")
        self.reload_btn = QPushButton("⟳")
        self.home_btn = QPushButton("⌂")

        nav_buttons = [
            self.back_btn,
            self.forward_btn,
            self.reload_btn,
            self.home_btn
        ]

        for btn in nav_buttons:

            btn.setFixedSize(32, 32)

            btn.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    color: white;
                    border: none;
                    font-size: 16px;
                    border-radius: 6px;
                }

                QPushButton:hover {
                    background: #3a3a3a;
                }
            """)

        # Title
        self.title = QLabel("JAAI")

        self.title.setStyleSheet("""
            font-size: 14px;
            margin-left: 8px;
        """)

        # Window controls
        self.min_btn = QPushButton("—")
        self.max_btn = QPushButton("□")
        self.close_btn = QPushButton("✕")

        controls = [
            self.min_btn,
            self.max_btn,
            self.close_btn
        ]

        for btn in controls:

            btn.setFixedSize(40, 32)

            btn.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    color: white;
                    border: none;
                    font-size: 14px;
                }

                QPushButton:hover {
                    background: #3a3a3a;
                }
            """)

        self.close_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: white;
                border: none;
                font-size: 14px;
            }

            QPushButton:hover {
                background: #cc0000;
            }
        """)

        # Left buttons
        title_layout.addWidget(self.back_btn)
        title_layout.addWidget(self.forward_btn)
        title_layout.addWidget(self.reload_btn)
        title_layout.addWidget(self.home_btn)

        # Title
        title_layout.addWidget(self.title)

        # Spacer
        title_layout.addStretch()

        # Right buttons
        title_layout.addWidget(self.min_btn)
        title_layout.addWidget(self.max_btn)
        title_layout.addWidget(self.close_btn)

        self.titlebar.setLayout(title_layout)

        # =========================
        # Browser
        # =========================

        self.browser = QWebEngineView()
        self.browser.setUrl(QUrl(FLASK_URL))

        # Button actions
        self.back_btn.clicked.connect(self.browser.back)
        self.forward_btn.clicked.connect(self.browser.forward)
        self.reload_btn.clicked.connect(self.browser.reload)

        self.home_btn.clicked.connect(
            lambda: self.browser.setUrl(QUrl(FLASK_URL))
        )

        self.min_btn.clicked.connect(self.showMinimized)
        self.max_btn.clicked.connect(self.toggle_maximize)
        self.close_btn.clicked.connect(self.close)

        # Add widgets
        self.layout.addWidget(self.titlebar)
        self.layout.addWidget(self.browser)

        self.setLayout(self.layout)

    # =========================
    # Native drag
    # =========================
    def toggle_maximize(self):

        if self.isMaximized():
            self.showNormal()
            self.max_btn.setText("□")

        else:
            self.showMaximized()
            self.max_btn.setText("❐")
    def titlebar_mouse_press(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            self.windowHandle().startSystemMove()


# Start app
app = QApplication(sys.argv)

window = BrowserWindow()
window.show()

app.exec()

# Close Flask only if we started it
if flask_process:
    flask_process.terminate()
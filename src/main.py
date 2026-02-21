import sys
from PyQt6.QtWidgets import QApplication

from src.ui.main_window import MainWindow


def main():
    """Application entry point."""
    app = QApplication(sys.argv)
    app.setApplicationName("Sum Data Generator")
    app.setOrganizationName("SumDeltaDataGen")

    # Set global tooltip style for readability
    app.setStyleSheet("""
        QToolTip {
            color: black;
            background-color: #ffffcc;
            border: 1px solid #808080;
            padding: 4px;
        }
    """)

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

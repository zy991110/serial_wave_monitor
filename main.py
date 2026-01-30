import sys
from PyQt5.QtWidgets import QApplication
from ui_components import WaveMonitor

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = WaveMonitor()
    window.show()
    sys.exit(app.exec_())

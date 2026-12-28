import json
import random
import sys
from functools import partial
from pathlib import Path
from urllib.request import urlopen

import pyqtgraph as pg
from PyQt5 import QtCore, QtGui, QtWidgets, uic

UI_FILE = Path(__file__).resolve().parent / "giaodien_v2.ui"
ICON_DIR = Path(__file__).resolve().parent / "icons"
DEVICE_COUNT = 4
# Tọa độ khu vực Thủ Đức, TP.HCM
WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude=10.85&longitude=106.77"
    "&current=temperature_2m,relative_humidity_2m"
    "&hourly=temperature_2m,relative_humidity_2m"
    "&past_hours=24&forecast_hours=1&timezone=Asia%2FBangkok"
)
WEATHER_PERIOD_MS = 10 * 60 * 1000
GAS_PERIOD_MS = 2000
GAS_POINTS = 60


class WeatherThread(QtCore.QThread):
    # Gọi mạng ở thread riêng để giao diện không bị đứng khi mạng chậm
    loaded = QtCore.pyqtSignal(dict)
    failed = QtCore.pyqtSignal(str)

    def run(self):
        try:
            with urlopen(WEATHER_URL, timeout=10) as response:
                self.loaded.emit(json.load(response))
        except (OSError, ValueError) as error:
            self.failed.emit(str(error))


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        uic.loadUi(str(UI_FILE), self)
        self.buttons = [getattr(self, f"btnDevice{n}") for n in range(1, DEVICE_COUNT + 1)]

        for number, button in enumerate(self.buttons, start=1):
            self.set_icon(number, False)
            button.toggled.connect(partial(self.set_device, number))
        self.btnAllOn.clicked.connect(partial(self.set_all, True))
        self.btnAllOff.clicked.connect(partial(self.set_all, False))
        self.setup_monitor()

    def setup_monitor(self):
        pg.setConfigOption("foreground", "#222222")
        temp_plot = self.make_plot("Nhiệt độ (°C) - 24 giờ qua", self.chartLayout1)
        self.temp_curve = temp_plot.plot(pen=pg.mkPen("#e74c3c", width=3))
        humi_plot = self.make_plot("Độ ẩm (%) - 24 giờ qua", self.chartLayout2)
        self.humi_curve = humi_plot.plot(pen=pg.mkPen("#2f8fe0", width=3))
        humi_plot.setYRange(0, 100)

        gas_plot = self.make_plot("CO₂ (ppm) - mô phỏng", self.chartLayout3)
        self.gas_curve = gas_plot.plot(pen=pg.mkPen("#1e7e34", width=3))
        gas_plot.setYRange(300, 1300)
        self.gas_values = []

        self.weather = WeatherThread(self)
        self.weather.loaded.connect(self.show_weather)
        self.weather.failed.connect(self.show_weather_error)

        self.weather_timer = QtCore.QTimer(self)
        self.weather_timer.timeout.connect(self.weather.start)
        self.weather_timer.start(WEATHER_PERIOD_MS)
        self.weather.start()

        self.gas_timer = QtCore.QTimer(self)
        self.gas_timer.timeout.connect(self.update_gas)
        self.gas_timer.start(GAS_PERIOD_MS)

    def make_plot(self, title, layout):
        plot = pg.PlotWidget(title=title)
        plot.setBackground("w")
        plot.showGrid(x=True, y=True)
        layout.addWidget(plot)
        return plot

    def show_weather(self, data):
        current = data["current"]
        self.lblTemp.setText(f"{current['temperature_2m']} °C")
        self.lblHumi.setText(f"{current['relative_humidity_2m']} %")

        hourly = data["hourly"]
        temps = hourly["temperature_2m"]
        hours = list(range(1 - len(temps), 1))
        self.temp_curve.setData(hours, temps)
        self.humi_curve.setData(hours, hourly["relative_humidity_2m"])
        self.statusBar().showMessage(f"Thời tiết từ Open-Meteo, lúc {current['time']}")

    def show_weather_error(self, message):
        self.statusBar().showMessage(f"Không lấy được dữ liệu thời tiết: {message}")

    def update_gas(self):
        last = self.gas_values[-1] if self.gas_values else 600
        value = min(1200, max(400, last + random.randint(-25, 25)))
        self.gas_values = (self.gas_values + [value])[-GAS_POINTS:]
        self.gas_curve.setData(self.gas_values)
        self.lblGas.setText(f"{value} ppm")

    def closeEvent(self, event):
        # Đóng app khi thread còn chạy sẽ làm Qt báo lỗi và crash
        self.weather.wait()
        super().closeEvent(event)

    def set_icon(self, number, is_on):
        state = "on" if is_on else "off"
        icon = QtGui.QPixmap(str(ICON_DIR / f"device{number}_{state}.png"))
        getattr(self, f"lblIcon{number}").setPixmap(icon)

    def add_log(self, number, is_on):
        time_text = QtCore.QTime.currentTime().toString("HH:mm:ss")
        action = "BẬT" if is_on else "TẮT"
        name = getattr(self, f"boxDevice{number}").title()
        item = QtWidgets.QListWidgetItem(f"{time_text}   {action}   {name}")
        item.setForeground(QtGui.QColor("#1e7e34" if is_on else "#c0392b"))
        # Chèn lên đầu để thao tác mới nhất luôn nhìn thấy mà không phải cuộn
        self.listLog.insertItem(0, item)

    def set_device(self, number, is_on):
        self.set_icon(number, is_on)
        self.add_log(number, is_on)
        getattr(self, f"btnDevice{number}").setText("Tắt" if is_on else "Bật")
        getattr(self, f"lblState{number}").setText("Đang bật" if is_on else "Đang tắt")

        box = getattr(self, f"boxDevice{number}")
        box.setProperty("on", is_on)
        # Qt không tự vẽ lại style khi dynamic property đổi
        box.style().unpolish(box)
        box.style().polish(box)
        # Nhãn trạng thái lấy màu theo box cha nên cũng phải vẽ lại
        label = getattr(self, f"lblState{number}")
        label.style().unpolish(label)
        label.style().polish(label)

        count = sum(button.isChecked() for button in self.buttons)
        self.lblSummary.setText(f"Đang bật: {count}/{DEVICE_COUNT}")

    def set_all(self, is_on):
        for button in self.buttons:
            button.setChecked(is_on)


def main():
    app = QtWidgets.QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()

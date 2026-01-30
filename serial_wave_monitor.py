import sys
import time
import csv
import threading
import numpy as np
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QPushButton, QTableWidget, QTableWidgetItem, QLabel, QStatusBar,
    QFileDialog, QCheckBox, QSplitter, QMessageBox, QSizePolicy, QHeaderView
)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer, QObject
import pyqtgraph as pg
import serial
from serial.tools import list_ports
import struct

class SerialThread(QObject, threading.Thread):
    """串口数据接收线程"""
    data_received = pyqtSignal(float, float, float, float, float, float, float)
    connection_status = pyqtSignal(bool, str)
    
    def __init__(self, port='COM3', baudrate=1152000):
        QObject.__init__(self)
        threading.Thread.__init__(self)
        self.port = port
        self.baudrate = baudrate
        self.ser = None
        self.running = False
        self.paused = False
        # 通道数据缓冲区
        self.channel_data = [0.0] * 7
        
    def run(self):
        try:
            self.ser = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=1
        )
            self.connection_status.emit(True, f"已连接到 {self.port}")
            self.running = True
            
            buffer = b''
            max_buffer_size = 8192  # 设置最大缓冲区大小
            
            while self.running:
                if not self.paused:
                    try:
                        # 读取所有可用数据
                        data = self.ser.read(self.ser.in_waiting or 1)
                        if data:
                            buffer += data
                            
                            # 限制缓冲区大小，避免内存溢出
                            if len(buffer) > max_buffer_size:
                                # 保留缓冲区末尾的部分数据，可能包含不完整的数据帧
                                buffer = buffer[-max_buffer_size:]
                            
                            # 查找完整的数据帧
                            while b'cap_data:' in buffer:
                                # 找到数据帧的开始位置
                                start_idx = buffer.find(b'cap_data:')
                                # 找到数据帧的结束位置（换行符）
                                end_idx = buffer.find(b'\n', start_idx)
                                
                                if end_idx != -1:
                                    # 提取完整的一行数据
                                    line = buffer[start_idx:end_idx].decode('utf-8', errors='ignore')
                                    # 更新缓冲区
                                    buffer = buffer[end_idx+1:]
                                    
                                    try:
                                        # 解析行数据
                                        parts = line.split()
                                        if len(parts) >= 2:
                                            # 提取通道号
                                            channel_part = parts[0].split(':')[1]
                                            if channel_part.isdigit():
                                                channel = int(channel_part)
                                                if 0 <= channel < 7:
                                                    # 提取最后一个数值作为通道数据
                                                    value_part = parts[-1]
                                                    try:
                                                        value = float(value_part)
                                                        self.channel_data[channel] = value
                                                        # 当收集到所有7个通道的数据后发送
                                                        if all(x != 0.0 or i == 0 for i, x in enumerate(self.channel_data)):
                                                            self.data_received.emit(*self.channel_data)
                                                    except ValueError:
                                                        pass
                                    except Exception as parse_e:
                                        pass
                                else:
                                    # 如果没有找到完整的数据帧结束符，退出循环
                                    break
                    except Exception as e:
                        self.connection_status.emit(False, f"数据解析错误: {str(e)}")
                time.sleep(0.001)  # 避免CPU占用过高
                
        except serial.SerialException as e:
            self.connection_status.emit(False, f"串口连接失败: {str(e)}")
        finally:
            if self.ser and self.ser.is_open:
                self.ser.close()
                self.connection_status.emit(False, "串口已关闭")
    
    def stop(self):
        self.running = False
        if self.ser and self.ser.is_open:
            self.ser.close()
    
    def pause(self):
        self.paused = True
    
    def resume(self):
        self.paused = False

def auto_detect_serial_port():
    """自动检测可用的串口号"""
    ports = list_ports.comports()
    if not ports:
        return None
    
    # 优先选择USB串口
    for port in ports:
        if 'USB' in port.description or 'USB' in port.device:
            return port.device
    
    # 如果没有USB串口，返回第一个可用串口
    return ports[0].device

class WaveMonitor(QMainWindow):
    """主应用程序窗口"""
    def __init__(self):
        super().__init__()
        self.setWindowTitle("实时串口波形监视器")
        self.setGeometry(100, 100, 1200, 800)
        self.setMinimumSize(800, 600)  # 设置窗口最小尺寸
        
        # 数据存储
        self.max_data_points = 1000  # 波形显示的最大数据点
        self.timestamps = []
        self.ch1_data = []
        self.ch2_data = []
        self.ch3_data = []
        self.ch4_data = []
        self.ch5_data = []
        self.ch6_data = []
        self.ch7_data = []
        self.table_data = []  # 存储最近100条记录用于表格显示
        
        # 自动检测串口号
        detected_port = auto_detect_serial_port()
        if detected_port is None:
            detected_port = 'COM3'  # 默认端口
        
        # 串口线程
        self.serial_thread = SerialThread(port=detected_port)
        self.serial_thread.data_received.connect(self.update_data)
        self.serial_thread.connection_status.connect(self.update_status)
        
        # 初始化UI
        self.init_ui()
        
        # 启动定时器用于更新波形
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self.update_plot)
        self.update_timer.start(100)  # 10Hz刷新率
        
        # 启动串口线程
        self.serial_thread.start()
    
    def init_ui(self):
        """初始化用户界面"""
        # 主布局
        central_widget = QWidget()
        main_layout = QVBoxLayout(central_widget)
        self.setCentralWidget(central_widget)
        
        # 波形显示区域
        self.plot_widget = pg.PlotWidget(title="实时波形")
        self.plot_widget.setBackground('white')  # 设置背景颜色为白色
        self.plot_widget.addLegend()
        self.plot_widget.setLabel('left', '数值')
        self.plot_widget.setLabel('bottom', '计数')
        
        # 创建七条曲线（加粗显示）
        self.curve_ch1 = self.plot_widget.plot(pen=pg.mkPen(color='r', width=2), name='通道1')
        self.curve_ch2 = self.plot_widget.plot(pen=pg.mkPen(color='g', width=2), name='通道2')
        self.curve_ch3 = self.plot_widget.plot(pen=pg.mkPen(color='b', width=2), name='通道3')
        self.curve_ch4 = self.plot_widget.plot(pen=pg.mkPen(color='y', width=2), name='通道4')
        self.curve_ch5 = self.plot_widget.plot(pen=pg.mkPen(color='c', width=2), name='通道5')
        self.curve_ch6 = self.plot_widget.plot(pen=pg.mkPen(color='m', width=2), name='通道6')
        self.curve_ch7 = self.plot_widget.plot(pen=pg.mkPen(color='k', width=2), name='通道7')
        
        # 通道显示控制
        channel_control_layout = QHBoxLayout()
        self.ch1_checkbox = QCheckBox("显示通道1")
        self.ch1_checkbox.setChecked(True)
        self.ch1_checkbox.stateChanged.connect(self.toggle_channel)
        
        self.ch2_checkbox = QCheckBox("显示通道2")
        self.ch2_checkbox.setChecked(True)
        self.ch2_checkbox.stateChanged.connect(self.toggle_channel)
        
        self.ch3_checkbox = QCheckBox("显示通道3")
        self.ch3_checkbox.setChecked(True)
        self.ch3_checkbox.stateChanged.connect(self.toggle_channel)
        
        self.ch4_checkbox = QCheckBox("显示通道4")
        self.ch4_checkbox.setChecked(True)
        self.ch4_checkbox.stateChanged.connect(self.toggle_channel)
        
        self.ch5_checkbox = QCheckBox("显示通道5")
        self.ch5_checkbox.setChecked(True)
        self.ch5_checkbox.stateChanged.connect(self.toggle_channel)
        
        self.ch6_checkbox = QCheckBox("显示通道6")
        self.ch6_checkbox.setChecked(True)
        self.ch6_checkbox.stateChanged.connect(self.toggle_channel)
        
        self.ch7_checkbox = QCheckBox("显示通道7")
        self.ch7_checkbox.setChecked(True)
        self.ch7_checkbox.stateChanged.connect(self.toggle_channel)
        
        channel_control_layout.addWidget(self.ch1_checkbox)
        channel_control_layout.addWidget(self.ch2_checkbox)
        channel_control_layout.addWidget(self.ch3_checkbox)
        channel_control_layout.addWidget(self.ch4_checkbox)
        channel_control_layout.addWidget(self.ch5_checkbox)
        channel_control_layout.addWidget(self.ch6_checkbox)
        channel_control_layout.addWidget(self.ch7_checkbox)
        channel_control_layout.addStretch()
        
        # 控制按钮
        control_layout = QHBoxLayout()
        self.pause_button = QPushButton("暂停")
        self.pause_button.clicked.connect(self.toggle_pause)
        
        self.export_button = QPushButton("导出CSV")
        self.export_button.clicked.connect(self.export_to_csv)
        
        self.serial_button = QPushButton("选择串口")
        self.serial_button.clicked.connect(self.select_serial_port)
        
        control_layout.addWidget(self.pause_button)
        control_layout.addWidget(self.export_button)
        control_layout.addWidget(self.serial_button)
        control_layout.addStretch()
        
        # 数据表格
        self.table_widget = QTableWidget()
        self.table_widget.setColumnCount(8)
        self.table_widget.setHorizontalHeaderLabels(["时间戳", "通道1", "通道2", "通道3", "通道4", "通道5", "通道6", "通道7"])
        self.table_widget.setRowCount(100)
        self.table_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)  # 设置表格大小策略
        self.table_widget.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)  # 所有列平均分配宽度
        
        # 统计信息
        stats_layout = QHBoxLayout()
        self.mean_label = QLabel("均值: 通道1=0.0, 通道2=0.0, 通道3=0.0, 通道4=0.0")
        self.peak_label = QLabel("峰值: 通道1=0.0, 通道2=0.0, 通道3=0.0, 通道4=0.0")
        
        stats_layout.addWidget(self.mean_label)
        stats_layout.addWidget(self.peak_label)
        
        # 分割窗口
        splitter = QSplitter(Qt.Vertical)
        
        # 波形和控制区域
        wave_control_widget = QWidget()
        wave_control_layout = QVBoxLayout(wave_control_widget)
        wave_control_layout.addWidget(self.plot_widget)
        wave_control_layout.addLayout(channel_control_layout)
        wave_control_layout.addLayout(control_layout)
        
        splitter.addWidget(wave_control_widget)
        splitter.addWidget(self.table_widget)
        
        main_layout.addWidget(splitter)
        main_layout.addLayout(stats_layout)
        
        # 状态栏
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("初始化中...")
    
    def update_data(self, ch1, ch2, ch3, ch4, ch5, ch6, ch7):
        """更新数据"""
        timestamp = time.time()
        
        # 更新波形数据
        self.timestamps.append(timestamp)
        self.ch1_data.append(ch1)
        self.ch2_data.append(ch2)
        self.ch3_data.append(ch3)
        self.ch4_data.append(ch4)
        self.ch5_data.append(ch5)
        self.ch6_data.append(ch6)
        self.ch7_data.append(ch7)
        
        # 限制数据点数量
        if len(self.timestamps) > self.max_data_points:
            self.timestamps.pop(0)
            self.ch1_data.pop(0)
            self.ch2_data.pop(0)
            self.ch3_data.pop(0)
            self.ch4_data.pop(0)
            self.ch5_data.pop(0)
            self.ch6_data.pop(0)
            self.ch7_data.pop(0)
        
        # 更新表格数据
        time_str = time.strftime("%H:%M:%S.%f", time.localtime(timestamp))[:-3]
        self.table_data.append((time_str, ch1, ch2, ch3, ch4, ch5, ch6, ch7))
        
        # 限制表格数据数量
        if len(self.table_data) > 100:
            self.table_data.pop(0)
        
        # 更新表格显示
        self.update_table()
        
        # 更新统计信息
        self.update_stats()
    
    def update_plot(self):
        """更新波形显示"""
        if not self.timestamps:
            return
        
        # 显示/隐藏通道
        if self.ch1_checkbox.isChecked():
            self.curve_ch1.setData(self.timestamps, self.ch1_data)
        else:
            self.curve_ch1.setData([], [])
        
        if self.ch2_checkbox.isChecked():
            self.curve_ch2.setData(self.timestamps, self.ch2_data)
        else:
            self.curve_ch2.setData([], [])
        
        if self.ch3_checkbox.isChecked():
            self.curve_ch3.setData(self.timestamps, self.ch3_data)
        else:
            self.curve_ch3.setData([], [])
        
        if self.ch4_checkbox.isChecked():
            self.curve_ch4.setData(self.timestamps, self.ch4_data)
        else:
            self.curve_ch4.setData([], [])
        
        if self.ch5_checkbox.isChecked():
            self.curve_ch5.setData(self.timestamps, self.ch5_data)
        else:
            self.curve_ch5.setData([], [])
        
        if self.ch6_checkbox.isChecked():
            self.curve_ch6.setData(self.timestamps, self.ch6_data)
        else:
            self.curve_ch6.setData([], [])
        
        if self.ch7_checkbox.isChecked():
            self.curve_ch7.setData(self.timestamps, self.ch7_data)
        else:
            self.curve_ch7.setData([], [])
        
        if self.ch5_checkbox.isChecked():
            self.curve_ch5.setData(self.timestamps, self.ch5_data)
        else:
            self.curve_ch5.setData([], [])
        
        if self.ch6_checkbox.isChecked():
            self.curve_ch6.setData(self.timestamps, self.ch6_data)
        else:
            self.curve_ch6.setData([], [])
        
        if self.ch7_checkbox.isChecked():
            self.curve_ch7.setData(self.timestamps, self.ch7_data)
        else:
            self.curve_ch7.setData([], [])
    
    def update_table(self):
        """更新表格显示"""
        self.table_widget.setRowCount(len(self.table_data))
        
        for i, (timestamp, ch1, ch2, ch3, ch4, ch5, ch6, ch7) in enumerate(self.table_data):
            self.table_widget.setItem(i, 0, QTableWidgetItem(timestamp))
            self.table_widget.setItem(i, 1, QTableWidgetItem(f"{ch1:.4f}"))
            self.table_widget.setItem(i, 2, QTableWidgetItem(f"{ch2:.4f}"))
            self.table_widget.setItem(i, 3, QTableWidgetItem(f"{ch3:.4f}"))
            self.table_widget.setItem(i, 4, QTableWidgetItem(f"{ch4:.4f}"))
            self.table_widget.setItem(i, 5, QTableWidgetItem(f"{ch5:.4f}"))
            self.table_widget.setItem(i, 6, QTableWidgetItem(f"{ch6:.4f}"))
            self.table_widget.setItem(i, 7, QTableWidgetItem(f"{ch7:.4f}"))
        
        # 自动滚动到最后一行
        if self.table_data:
            self.table_widget.scrollToBottom()
    
    def update_stats(self):
        """更新统计信息"""
        if not self.ch1_data:
            return
        
        # 计算均值
        mean_ch1 = np.mean(self.ch1_data)
        mean_ch2 = np.mean(self.ch2_data)
        mean_ch3 = np.mean(self.ch3_data)
        mean_ch4 = np.mean(self.ch4_data)
        mean_ch5 = np.mean(self.ch5_data)
        mean_ch6 = np.mean(self.ch6_data)
        mean_ch7 = np.mean(self.ch7_data)
        
        # 计算峰值
        peak_ch1 = np.max(self.ch1_data)
        peak_ch2 = np.max(self.ch2_data)
        peak_ch3 = np.max(self.ch3_data)
        peak_ch4 = np.max(self.ch4_data)
        peak_ch5 = np.max(self.ch5_data)
        peak_ch6 = np.max(self.ch6_data)
        peak_ch7 = np.max(self.ch7_data)
        
        self.mean_label.setText(
            f"均值: 通道1={mean_ch1:.4f}, 通道2={mean_ch2:.4f}, 通道3={mean_ch3:.4f}, 通道4={mean_ch4:.4f}, 通道5={mean_ch5:.4f}, 通道6={mean_ch6:.4f}, 通道7={mean_ch7:.4f}"
        )
        
        self.peak_label.setText(
            f"峰值: 通道1={peak_ch1:.4f}, 通道2={peak_ch2:.4f}, 通道3={peak_ch3:.4f}, 通道4={peak_ch4:.4f}, 通道5={peak_ch5:.4f}, 通道6={peak_ch6:.4f}, 通道7={peak_ch7:.4f}"
        )
    
    def update_status(self, connected, message):
        """更新状态栏"""
        self.status_bar.showMessage(message)
    
    def toggle_pause(self):
        """暂停/继续波形显示"""
        if self.pause_button.text() == "暂停":
            self.serial_thread.pause()
            self.pause_button.setText("继续")
            self.status_bar.showMessage("波形显示已暂停")
        else:
            self.serial_thread.resume()
            self.pause_button.setText("暂停")
            self.status_bar.showMessage("波形显示已继续")
    
    def toggle_channel(self):
        """切换通道显示"""
        self.update_plot()
    
    def export_to_csv(self):
        """导出数据为CSV文件"""
        if not self.timestamps:
            QMessageBox.warning(self, "警告", "没有数据可以导出")
            return
        
        # 选择保存路径
        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出CSV文件", "", "CSV Files (*.csv);;All Files (*)"
        )
        
        if not file_path:
            return
        
        try:
            with open(file_path, 'w', newline='') as file:
                writer = csv.writer(file)
                writer.writerow(["时间戳", "通道1", "通道2", "通道3", "通道4", "通道5", "通道6", "通道7"])
                
                for i in range(len(self.timestamps)):
                    time_str = time.strftime("%Y-%m-%d %H:%M:%S.%f", time.localtime(self.timestamps[i]))[:-3]
                    writer.writerow([
                        time_str,
                        f"{self.ch1_data[i]:.4f}",
                        f"{self.ch2_data[i]:.4f}",
                        f"{self.ch3_data[i]:.4f}",
                        f"{self.ch4_data[i]:.4f}",
                        f"{self.ch5_data[i]:.4f}",
                        f"{self.ch6_data[i]:.4f}",
                        f"{self.ch7_data[i]:.4f}"
                    ])
            
            QMessageBox.information(self, "成功", f"数据已成功导出到 {file_path}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"导出失败: {str(e)}")
    
    def select_serial_port(self):
        """手动选择串口号"""
        try:
            # 获取所有可用串口
            ports = list_ports.comports()
            if not ports:
                QMessageBox.warning(self, "警告", "未检测到可用的串口号")
                return
            
            # 提取串口设备名称列表
            port_names = [port.device for port in ports]
            
            # 使用输入对话框让用户选择串口
            from PyQt5.QtWidgets import QInputDialog
            selected_port, ok = QInputDialog.getItem(self, "选择串口", "可用串口：", port_names, 0, False)
            
            if ok and selected_port:
                # 停止当前串口线程
                self.serial_thread.stop()
                self.serial_thread.join()
                
                # 创建新的串口线程
                self.serial_thread = SerialThread(port=selected_port)
                self.serial_thread.data_received.connect(self.update_data)
                self.serial_thread.connection_status.connect(self.update_status)
                
                # 启动新的串口线程
                self.serial_thread.start()
                
                QMessageBox.information(self, "连接成功", f"已连接到串口：{selected_port}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"选择串口时发生错误：{str(e)}")
    
    def closeEvent(self, event):
        """关闭窗口事件处理"""
        self.serial_thread.stop()
        self.serial_thread.join()
        self.update_timer.stop()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = WaveMonitor()
    window.show()
    sys.exit(app.exec_())

import sys
import time
import csv
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QPushButton, QTableWidget, QTableWidgetItem, QLabel, QStatusBar,
    QFileDialog, QCheckBox, QSplitter, QMessageBox, QSizePolicy, QHeaderView, QInputDialog, QComboBox
)
from PyQt5.QtCore import Qt, QTimer
import pyqtgraph as pg
import pyqtgraph.exporters
from serial_communication import SerialThread, auto_detect_serial_port
from bluetooth_serial import BluetoothSerialThread
from data_processing import DataProcessor
from config import (
    WINDOW_TITLE, WINDOW_GEOMETRY, WINDOW_MIN_SIZE,
    MAX_DATA_POINTS, TABLE_ROWS, UPDATE_INTERVAL,
    CHANNEL_COUNT
)

# 自定义PlotWidget类，实现坐标轴单独放缩功能
class CustomPlotWidget(pg.PlotWidget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.plotItem.getAxis('bottom').setStyle(showValues=True)
        self.plotItem.getAxis('left').setStyle(showValues=True)
        
        # 添加鼠标悬停显示标签
        self.mouse_label = pg.TextItem(anchor=(0, 1), color='red')
        self.addItem(self.mouse_label)
        self.mouse_label.hide()
        
        # 存储最近的数据点信息
        self.recent_data = []
        
        # 连接鼠标移动事件
        self.scene().sigMouseMoved.connect(self.mouse_moved)
        
    def mouseDoubleClickEvent(self, event):
        # 获取鼠标位置
        pos = event.pos()
        
        # 检查是否点击在坐标轴上
        view_box = self.getViewBox()
        rect = view_box.boundingRect()
        
        # 检查是否点击在X轴
        x_axis_rect = self.plotItem.getAxis('bottom').sceneBoundingRect()
        if x_axis_rect.contains(pos):
            # 恢复X轴默认范围
            view_box.setXRange(0, MAX_DATA_POINTS)
            event.accept()
            return
        
        # 检查是否点击在Y轴
        y_axis_rect = self.plotItem.getAxis('left').sceneBoundingRect()
        if y_axis_rect.contains(pos):
            # 恢复Y轴默认范围
            view_box.setYRange(0, 1000)
            event.accept()
            return
        
        # 如果点击在绘图区域，恢复默认范围
        if rect.contains(pos):
            view_box.setRange(xRange=(0, MAX_DATA_POINTS), yRange=(0, 1000))
            event.accept()
            return
        
        super().mouseDoubleClickEvent(event)
    
    def wheelEvent(self, event):
        # 获取鼠标位置
        pos = event.pos()
        
        # 检查是否在X轴或Y轴上
        view_box = self.getViewBox()
        
        # X轴矩形
        x_axis_rect = self.plotItem.getAxis('bottom').sceneBoundingRect()
        # Y轴矩形
        y_axis_rect = self.plotItem.getAxis('left').sceneBoundingRect()
        
        # 获取当前视图范围
        x_range, y_range = view_box.viewRange()
        
        # 计算缩放因子
        scale_factor = 0.9 if event.angleDelta().y() > 0 else 1.1
        
        # 如果在X轴上，只缩放X轴
        if x_axis_rect.contains(pos):
            center = (x_range[0] + x_range[1]) / 2
            width = (x_range[1] - x_range[0]) * scale_factor
            view_box.setXRange(center - width/2, center + width/2)
            event.accept()
            return
        
        # 如果在Y轴上，只缩放Y轴
        if y_axis_rect.contains(pos):
            center = (y_range[0] + y_range[1]) / 2
            height = (y_range[1] - y_range[0]) * scale_factor
            view_box.setYRange(center - height/2, center + height/2)
            event.accept()
            return
        
        # 否则默认缩放行为
        super().wheelEvent(event)
    
    def mouse_moved(self, pos):
        # 检查鼠标是否在绘图区域内
        if self.getViewBox().sceneBoundingRect().contains(pos):
            # 将鼠标位置转换为绘图坐标
            mouse_point = self.getViewBox().mapSceneToView(pos)
            x = mouse_point.x()
            y = mouse_point.y()
            
            # 查找离鼠标最近的数据点
            min_distance = float('inf')
            closest_point = None
            closest_channel = -1
            
            for channel_idx, curve_data in enumerate(self.recent_data):
                if len(curve_data) > 0:
                    # 找到最接近的x坐标
                    for i, (data_x, data_y) in enumerate(curve_data):
                        distance = ((x - data_x) ** 2 + (y - data_y) ** 2) ** 0.5
                        if distance < min_distance:
                            min_distance = distance
                            closest_point = (data_x, data_y)
                            closest_channel = channel_idx
            
            # 如果找到接近的数据点（距离小于阈值）
            if closest_point and min_distance < 10:  # 阈值可以根据需要调整
                # 更新鼠标标签位置和内容
                self.mouse_label.setPos(closest_point[0], closest_point[1])
                self.mouse_label.setText(f"通道{closest_channel + 1}: ({closest_point[0]:.1f}, {closest_point[1]:.6f})")
                self.mouse_label.show()
            else:
                # 如果没有找到接近的数据点，隐藏标签
                self.mouse_label.hide()
        else:
            # 如果鼠标不在绘图区域内，隐藏标签
            self.mouse_label.hide()
    
    def update_data_points(self, data_points):
        # 更新最近的数据点信息
        self.recent_data = data_points

class WaveMonitor(QMainWindow):
    """主应用程序窗口"""
    def __init__(self):
        super().__init__()
        self.setWindowTitle(WINDOW_TITLE)
        self.setGeometry(*WINDOW_GEOMETRY)
        self.setMinimumSize(*WINDOW_MIN_SIZE)  # 设置窗口最小尺寸
        
        # 设置默认通道数
        self.channel_count = CHANNEL_COUNT
        
        # 设置默认串口类型
        self.serial_type = '普通串口'  # 或 '蓝牙串口'
        
        # 数据处理
        self.data_processor = DataProcessor(MAX_DATA_POINTS, self.channel_count)
        self.table_data = []  # 存储最近100条记录用于表格显示
        self.is_recording = False  # 记录状态标志
        
        # 蓝牙串口数据类型切换
        self.data_type_button = None  # 数据类型切换按钮
        self.current_data_type = 0  # 0: 原始数据(sdm_raw), 1: 处理后数据(sdm_processed)
        
        # 自动检测串口号
        detected_port = auto_detect_serial_port()
        if detected_port is None:
            detected_port = 'COM3'  # 默认端口
        
        # 初始化UI
        self.init_ui()
        
        # 串口线程
        self.serial_thread = self.create_serial_thread(self.serial_type, detected_port, self.channel_count)
        self.serial_thread.data_received.connect(self.update_data)
        self.serial_thread.connection_status.connect(self.update_status)
        
        # 启动定时器用于更新波形
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self.update_plot)
        self.update_timer.start(UPDATE_INTERVAL)  # 10Hz刷新率
        
        # 启动串口线程
        self.serial_thread.start()
    
    def init_ui(self):
        """初始化用户界面"""
        # 主布局
        central_widget = QWidget()
        main_layout = QVBoxLayout(central_widget)
        self.setCentralWidget(central_widget)
        
        # 波形显示区域
        self.plot_widget = CustomPlotWidget(title="实时波形")
        self.plot_widget.setBackground('white')  # 设置背景颜色为白色
        # 移除默认图例，使用右侧的通道控制作为组合图例和复选框
        self.plot_widget.addLegend().hide()
        self.plot_widget.setLabel('left', '数值')
        self.plot_widget.setLabel('bottom', '计数')
        
        # 动态创建通道曲线
        self.curves = []
        self.channel_checkboxes = []
        
        # 通道颜色列表，扩展到20种颜色以支持更多通道
        # 使用PyQt样式表能识别的完整颜色名称
        colors = ['red', 'green', 'blue', 'yellow', 'cyan', 'magenta', 'black', 'orange', 'purple', 'brown',
                  'pink', 'lime', 'cyan', 'magenta', 'yellow', 'darkRed', 'darkGreen', 'darkBlue',
                  'lightBlue', 'lightGreen']
        
        # 创建曲线和通道控制
        self.channel_checkboxes = []
        
        for i in range(self.channel_count):
            # 创建曲线
            color = colors[i % len(colors)]
            curve = self.plot_widget.plot(pen=pg.mkPen(color=color, width=2), name=f'通道{i+1}')
            self.curves.append(curve)
        
        # 创建垂直的通道控制布局
        self.channel_control_widget = QWidget()
        channel_control_layout = QVBoxLayout(self.channel_control_widget)
        channel_control_layout.setContentsMargins(5, 5, 5, 5)
        channel_control_layout.setSpacing(5)
        
        # 为每个通道创建带颜色标识的复选框
        for i in range(self.channel_count):
            channel_layout = QHBoxLayout()
            channel_layout.setSpacing(5)
            
            # 创建颜色标识
            color_label = QLabel()
            color_label.setFixedSize(15, 15)
            color = colors[i % len(colors)]
            color_label.setStyleSheet(f"background-color: {color};")
            
            # 创建复选框
            checkbox = QCheckBox(f"通道{i+1}")
            checkbox.setChecked(True)
            checkbox.stateChanged.connect(self.toggle_channel)
            self.channel_checkboxes.append(checkbox)
            
            channel_layout.addWidget(color_label)
            channel_layout.addWidget(checkbox)
            channel_control_layout.addLayout(channel_layout)
        
        channel_control_layout.addStretch()
        
        # 控制按钮
        control_layout = QHBoxLayout()
        
        # 添加串口类型选择下拉框
        self.serial_type_combo = QComboBox()
        self.serial_type_combo.addItems(['普通串口', '蓝牙串口'])
        self.serial_type_combo.setCurrentText(self.serial_type)
        self.serial_type_combo.currentTextChanged.connect(self.change_serial_type)
        
        self.serial_button = QPushButton("选择串口")
        self.serial_button.clicked.connect(self.select_serial_port)
        
        self.start_stop_button = QPushButton("开始记录")
        self.start_stop_button.clicked.connect(self.toggle_recording)
        
        self.pause_button = QPushButton("暂停")
        self.pause_button.clicked.connect(self.toggle_pause)
        
        self.export_button = QPushButton("导出CSV")
        self.export_button.clicked.connect(self.export_to_csv)
        
        self.snapshot_button = QPushButton("波形快照")
        self.snapshot_button.clicked.connect(self.take_waveform_snapshot)
        
        self.config_button = QPushButton("配置通道数")
        self.config_button.clicked.connect(self.configure_channel_count)
        
        # 添加数据类型切换按钮（仅用于蓝牙串口）
        self.data_type_button = QPushButton("切换到处理后数据")
        self.data_type_button.clicked.connect(self.toggle_data_type)
        
        control_layout.addWidget(self.serial_button)
        control_layout.addWidget(QLabel("串口类型:"))
        control_layout.addWidget(self.serial_type_combo)
        control_layout.addWidget(self.start_stop_button)
        control_layout.addWidget(self.pause_button)
        control_layout.addWidget(self.export_button)
        control_layout.addWidget(self.snapshot_button)
        control_layout.addWidget(self.config_button)
        control_layout.addWidget(self.data_type_button)
        control_layout.addStretch()
        
        # 根据当前串口类型显示或隐藏数据类型切换按钮
        self.data_type_button.setVisible(self.serial_type == '蓝牙串口')
        
        # 数据表格
        self.table_widget = QTableWidget()
        self.table_widget.setColumnCount(self.channel_count + 1)  # 时间戳 + 通道数
        
        # 动态设置表头
        headers = ["时间戳"]
        for i in range(self.channel_count):
            headers.append(f"通道{i+1}")
        self.table_widget.setHorizontalHeaderLabels(headers)
        
        self.table_widget.setRowCount(TABLE_ROWS)
        self.table_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)  # 设置表格大小策略
        self.table_widget.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)  # 所有列平均分配宽度
        
        # 统计信息
        stats_layout = QHBoxLayout()
        self.mean_label = QLabel("均值: 通道1=0.0, 通道2=0.0, 通道3=0.0, 通道4=0.0, 通道5=0.0, 通道6=0.0, 通道7=0.0")
        self.peak_label = QLabel("峰值: 通道1=0.0, 通道2=0.0, 通道3=0.0, 通道4=0.0, 通道5=0.0, 通道6=0.0, 通道7=0.0")
        
        stats_layout.addWidget(self.mean_label)
        stats_layout.addWidget(self.peak_label)
        
        # 波形和通道控制区域
        wave_and_channel_layout = QHBoxLayout()
        wave_and_channel_layout.addWidget(self.plot_widget, 1)  # 波形图占据主要空间
        wave_and_channel_layout.addWidget(self.channel_control_widget, 0)  # 通道控制在右侧
        
        # 分割窗口
        splitter = QSplitter(Qt.Vertical)
        
        # 波形和控制区域
        wave_control_widget = QWidget()
        wave_control_layout = QVBoxLayout(wave_control_widget)
        wave_control_layout.addLayout(wave_and_channel_layout)
        wave_control_layout.addLayout(control_layout)
        
        splitter.addWidget(wave_control_widget)
        splitter.addWidget(self.table_widget)
        
        # 设置分割比例为波形区域:表格区域 = 8:2
        splitter.setSizes([800, 200])
        
        main_layout.addWidget(splitter)
        main_layout.addLayout(stats_layout)
        
        # 状态栏
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("初始化中...")
    
    def toggle_recording(self):
        """切换记录状态"""
        self.is_recording = not self.is_recording
        if self.is_recording:
            self.start_stop_button.setText("结束记录")
            self.data_processor.clear_data()  # 开始新的记录时清空旧数据
            self.status_bar.showMessage("开始记录数据...")
        else:
            self.start_stop_button.setText("开始记录")
            self.status_bar.showMessage("记录已停止")
    
    def update_data(self, channel_values):
        """处理接收到的串口数据"""
        # 只有在记录状态下才处理数据
        if self.is_recording:
            # 获取当前时间戳
            timestamp = time.time()
            
            # 添加数据到处理器
            self.data_processor.add_data(timestamp, *channel_values)
            
            # 更新表格数据
            self.update_table(timestamp, *channel_values)
    
    def update_table(self, timestamp, *channel_values):
        """更新表格"""
        # 格式化时间戳
        time_str = time.strftime("%H:%M:%S", time.localtime(timestamp))
        
        # 确保通道数据与当前通道数匹配
        row_data = [time_str]
        for i in range(self.channel_count):
            if i < len(channel_values):
                row_data.append(channel_values[i])
            else:
                row_data.append(0.0)
        
        # 添加数据到表格数据列表
        self.table_data.append(row_data)
        
        # 限制表格数据数量
        if len(self.table_data) > TABLE_ROWS:
            self.table_data.pop(0)
        
        # 更新表格显示
        self.table_widget.setRowCount(len(self.table_data))
        for i, row_data in enumerate(self.table_data):
            for j, value in enumerate(row_data):
                if j == 0:
                    # 时间戳列
                    item = QTableWidgetItem(str(value))
                else:
                    # 数据列，保留六位小数
                    item = QTableWidgetItem(f"{value:.6f}")
                self.table_widget.setItem(i, j, item)
        
        # 滚动到最后一行
        self.table_widget.scrollToBottom()
    
    def update_plot(self):
        """更新波形显示"""
        # 获取波形数据
        timestamps, channel_data = self.data_processor.get_waveform_data()
        
        # 更新统计信息
        mean_values, peak_values = self.data_processor.get_statistics()
        
        # 动态构建统计信息字符串
        mean_str = "均值:"
        peak_str = "峰值:"
        
        for i in range(self.channel_count):
            # 确保索引不超出统计数据的范围
            if i < len(mean_values):
                mean_str += f" 通道{i+1}={mean_values[i]:.2f},"
            else:
                mean_str += f" 通道{i+1}=0.00,"
            
            if i < len(peak_values):
                peak_str += f" 通道{i+1}={peak_values[i]:.2f},"
            else:
                peak_str += f" 通道{i+1}=0.00,"
        # 移除最后一个逗号
        mean_str = mean_str.rstrip(',')
        peak_str = peak_str.rstrip(',')
        
        self.mean_label.setText(mean_str)
        self.peak_label.setText(peak_str)
        
        # 更新波形
        if timestamps:
            # 只显示最新的MAX_DATA_POINTS个数据点
            start_idx = max(0, len(timestamps) - MAX_DATA_POINTS)
            recent_timestamps = timestamps[start_idx:]
            recent_channel_data = [ch_data[start_idx:] for ch_data in channel_data]
            
            # 创建数据点数数组作为横坐标（从开始记录起的实际数据点数）
            data_points = list(range(start_idx + 1, start_idx + len(recent_timestamps) + 1))
            
            # 动态更新所有通道波形，并收集数据点信息
            all_data_points = []
            for i in range(self.channel_count):
                if self.channel_checkboxes[i].isChecked():
                    # 确保通道数据存在
                    if i < len(recent_channel_data) and len(recent_channel_data[i]) > 0:
                        self.curves[i].setData(data_points, recent_channel_data[i])
                        # 收集当前通道的数据点信息
                        channel_points = list(zip(data_points, recent_channel_data[i]))
                        all_data_points.append(channel_points)
                    else:
                        self.curves[i].clear()
                        all_data_points.append([])
                else:
                    self.curves[i].clear()
                    all_data_points.append([])
            
            # 更新CustomPlotWidget中的数据点信息，用于鼠标悬停显示
            self.plot_widget.update_data_points(all_data_points)
    
    def create_serial_thread(self, serial_type, port, channel_count):
        """创建串口线程工厂方法"""
        if serial_type == '蓝牙串口':
            return BluetoothSerialThread(port=port, channel_count=channel_count)
        else:
            return SerialThread(port=port, channel_count=channel_count)
    
    def configure_channel_count(self):
        """配置通道数"""
        # 弹出输入对话框，让用户输入通道数
        channel_count, ok = QInputDialog.getInt(self, "配置通道数", "请输入通道数量 (1-20):", 
                                               value=self.channel_count, min=1, max=20)
        
        if ok and channel_count != self.channel_count:
            # 保存当前使用的端口
            current_port = self.serial_thread.port
            
            # 停止当前串口线程
            self.serial_thread.stop()
            self.serial_thread.join()
            
            # 更新通道数
            self.channel_count = channel_count
            
            # 重新初始化数据处理器
            self.data_processor = DataProcessor(MAX_DATA_POINTS, self.channel_count)
            self.table_data = []
            
            # 清除旧的UI元素
            for widget in self.centralWidget().findChildren(QWidget):
                widget.deleteLater()
            
            # 重新初始化UI
            self.init_ui()
            
            # 重新创建串口线程，使用原来的端口
            self.serial_thread = self.create_serial_thread(self.serial_type, current_port, self.channel_count)
            self.serial_thread.data_received.connect(self.update_data)
            self.serial_thread.connection_status.connect(self.update_status)
            self.serial_thread.start()
            
            # 更新状态栏
            self.status_bar.showMessage(f"通道数已配置为: {self.channel_count}")
    
    def change_serial_type(self, new_type):
        """切换串口类型"""
        if new_type == self.serial_type:
            return  # 类型相同，无需切换
        
        # 保存当前串口类型和端口
        old_type = self.serial_type
        current_port = self.serial_thread.port
        
        # 更新串口类型
        self.serial_type = new_type
        
        try:
            # 停止当前串口线程
            self.serial_thread.stop()
            self.serial_thread.join()
            
            # 创建新的串口线程
            self.serial_thread = self.create_serial_thread(new_type, current_port, self.channel_count)
            self.serial_thread.data_received.connect(self.update_data)
            self.serial_thread.connection_status.connect(self.update_status)
            
            # 如果是蓝牙串口，设置初始数据类型
            if new_type == '蓝牙串口':
                self.serial_thread.set_data_type(self.current_data_type)
                if self.current_data_type == 0:
                    self.data_type_button.setText("切换到处理后数据")
                else:
                    self.data_type_button.setText("切换到原始数据")
            
            # 启动新的串口线程
            self.serial_thread.start()
            
            self.status_bar.showMessage(f"已切换到{new_type}")
            # 根据串口类型显示或隐藏数据类型切换按钮
            self.data_type_button.setVisible(self.serial_type == '蓝牙串口')
        except Exception as e:
            QMessageBox.critical(self, "错误", f"切换串口类型时发生错误：{str(e)}")
            # 恢复原来的串口类型
            self.serial_type = old_type
    
    def toggle_data_type(self):
        """切换显示的数据类型（原始数据/处理后数据）"""
        if self.serial_thread and hasattr(self.serial_thread, 'set_data_type'):
            if self.current_data_type == 0:
                # 切换到处理后数据
                self.serial_thread.set_data_type(self.serial_thread.DATA_TYPE_PROCESSED)
                self.data_type_button.setText("切换到原始数据")
                self.current_data_type = 1
            else:
                # 切换到原始数据
                self.serial_thread.set_data_type(self.serial_thread.DATA_TYPE_RAW)
                self.data_type_button.setText("切换到处理后数据")
                self.current_data_type = 0
    
    def toggle_channel(self):
        """切换通道显示状态"""
        self.update_plot()
    
    def toggle_pause(self):
        """切换暂停/恢复状态"""
        if self.pause_button.text() == "暂停":
            self.serial_thread.pause()
            self.pause_button.setText("恢复")
            self.status_bar.showMessage("已暂停数据接收")
        else:
            self.serial_thread.resume()
            self.pause_button.setText("暂停")
            self.status_bar.showMessage("已恢复数据接收")
    
    def export_to_csv(self):
        """导出数据到CSV文件"""
        # 从数据处理器获取所有数据
        timestamps, channel_data = self.data_processor.get_waveform_data()
        
        if not timestamps:
            QMessageBox.warning(self, "警告", "没有数据可以导出")
            return
            
        options = QFileDialog.Options()
        file_path, _ = QFileDialog.getSaveFileName(self, "导出CSV文件", "", "CSV Files (*.csv);;All Files (*)", options=options)
        if file_path:
            try:
                # 打开文件
                f = open(file_path, 'w', newline='')
                
                # 动态写入表头
                header = ["时间戳"] + [f"通道{i+1}" for i in range(self.channel_count)]
                f.write(",".join(header) + "\n")
                
                # 写入所有数据
                data_length = len(timestamps)
                for i in range(data_length):
                    # 格式化时间戳
                    time_str = time.strftime("%H:%M:%S", time.localtime(timestamps[i]))
                    
                    # 格式化每个通道数据
                    channel_values = []
                    for j in range(self.channel_count):  # 动态通道数
                        if j < len(channel_data) and i < len(channel_data[j]):
                            value = channel_data[j][i]
                            channel_values.append("%.6f" % float(value) if hasattr(value, '__float__') else "0.000000")
                        else:
                            channel_values.append("0.000000")
                    
                    # 拼接行数据
                    line = time_str + "," + ",".join(channel_values) + "\n"
                    f.write(line)
                
                # 关闭文件
                f.close()
                
                QMessageBox.information(self, "导出成功", "数据已成功导出到CSV文件")
            except Exception as e:
                QMessageBox.critical(self, "导出失败", "导出数据时发生错误：" + str(e))
    
    def take_waveform_snapshot(self):
        """保存当前波形图为图片"""
        options = QFileDialog.Options()
        file_path, _ = QFileDialog.getSaveFileName(self, "保存波形快照", "", "PNG Files (*.png);;JPEG Files (*.jpg);;All Files (*)", options=options)
        if file_path:
            try:
                # 使用PyQtGraph的exporters模块保存图像
                exporter = pg.exporters.ImageExporter(self.plot_widget.plotItem)
                # 根据文件扩展名设置格式
                if file_path.lower().endswith('.png'):
                    exporter.parameters()['width'] = 1920  # 设置宽度
                    exporter.parameters()['height'] = 1080  # 设置高度
                    exporter.export(file_path)
                elif file_path.lower().endswith('.jpg') or file_path.lower().endswith('.jpeg'):
                    exporter.parameters()['width'] = 1920  # 设置宽度
                    exporter.parameters()['height'] = 1080  # 设置高度
                    exporter.export(file_path)
                else:
                    # 默认保存为PNG格式
                    exporter.parameters()['width'] = 1920  # 设置宽度
                    exporter.parameters()['height'] = 1080  # 设置高度
                    exporter.export(file_path + '.png')
                QMessageBox.information(self, "保存成功", "波形快照已成功保存")
            except Exception as e:
                QMessageBox.critical(self, "保存失败", "保存波形快照时发生错误：" + str(e))
    
    def select_serial_port(self):
        """手动选择串口号"""
        try:
            # 获取所有可用串口
            from serial.tools import list_ports
            ports = list_ports.comports()
            if not ports:
                QMessageBox.warning(self, "警告", "未检测到可用的串口号")
                return
            
            # 提取串口设备名称列表
            port_names = [port.device for port in ports]
            
            # 使用输入对话框让用户选择串口
            selected_port, ok = QInputDialog.getItem(self, "选择串口", "可用串口：", port_names, 0, False)
            
            if ok and selected_port:
                # 停止当前串口线程
                self.serial_thread.stop()
                self.serial_thread.join()
                
                # 创建新的串口线程，使用当前的串口类型
                self.serial_thread = self.create_serial_thread(self.serial_type, selected_port, self.channel_count)
                self.serial_thread.data_received.connect(self.update_data)
                self.serial_thread.connection_status.connect(self.update_status)
                
                # 启动新的串口线程
                self.serial_thread.start()
                
                QMessageBox.information(self, "连接成功", f"已连接到串口：{selected_port}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"选择串口时发生错误：{str(e)}")
    
    def update_status(self, connected, message):
        """更新连接状态"""
        self.status_bar.showMessage(message)
    
    def closeEvent(self, event):
        """窗口关闭事件处理"""
        # 停止串口线程
        self.serial_thread.stop()
        self.serial_thread.join()
        event.accept()

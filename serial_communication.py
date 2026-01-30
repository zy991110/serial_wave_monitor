import threading
import time
import serial
from serial.tools import list_ports
from PyQt5.QtCore import QObject, pyqtSignal
from config import BAUD_RATE, MAX_BUFFER_SIZE, FRAME_START, FRAME_END, CHANNEL_COUNT
from serial_strategy import SerialStrategy

class SerialThread(SerialStrategy, QObject, threading.Thread):
    """串口数据接收线程"""
    connection_status = pyqtSignal(bool, str)
    data_received = pyqtSignal(object)  # 使用object类型信号，可以传递任意类型数据，包括列表或元组
    
    def __init__(self, port=None, channel_count=CHANNEL_COUNT):
        QObject.__init__(self)
        threading.Thread.__init__(self)
        SerialStrategy.__init__(self, port, channel_count)
        self.port = port
        self.channel_count = channel_count
        
        self.ser = None
        self.running = False
        self.paused = False
        self.buffer = b''
        self.channel_data = [0.0] * self.channel_count  # 用于存储通道数据
        self.new_data_received = [False] * self.channel_count  # 标记每个通道是否收到新数据
    
    def run(self):
        """线程运行函数"""
        try:
            self.ser = serial.Serial(
                port=self.port,
                baudrate=BAUD_RATE,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1
            )
            self.connection_status.emit(True, f"已连接到 {self.port}")
            self.running = True
            
            while self.running:
                if self.paused:
                    time.sleep(0.1)
                    continue
                
                try:
                    # 读取所有可用数据
                    data = self.ser.read(self.ser.in_waiting or 1)
                    if data:
                        self.buffer += data
                        
                        # 限制缓冲区大小，防止内存溢出
                        if len(self.buffer) > MAX_BUFFER_SIZE:
                            # 只保留缓冲区末尾的数据
                            self.buffer = self.buffer[-MAX_BUFFER_SIZE:]
                        
                        # 处理完整的数据帧
                        while b'cap_data:' in self.buffer:
                            # 找到数据帧的开始位置
                            start_idx = self.buffer.find(b'cap_data:')
                            # 找到数据帧的结束位置（换行符）
                            end_idx = self.buffer.find(b'\n', start_idx)
                            
                            if end_idx != -1:
                                # 提取完整的一行数据
                                line = self.buffer[start_idx:end_idx].decode('utf-8', errors='ignore')
                                # 更新缓冲区
                                self.buffer = self.buffer[end_idx+1:]
                                
                                import re
                                try:
                                    # 使用正则表达式解析行数据，匹配制表符分隔的数据
                                    pattern = r'cap_data:(\d+)\s+.*?([-+]?\d*\.\d+)\s*$'
                                    match = re.search(pattern, line)
                                    if match:
                                        channel = int(match.group(1))  # 提取通道号
                                        if 0 <= channel < self.channel_count:
                                            value = float(match.group(2))  # 提取通道数据
                                            self.channel_data[channel] = value
                                            self.new_data_received[channel] = True
                                            # 当收集到所有通道的新数据后发送
                                            if all(self.new_data_received):
                                                # 发送数据信号，作为元组传递
                                                self.data_received.emit(self.channel_data)
                                                # 重置新数据标记
                                                self.new_data_received = [False] * self.channel_count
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
        except Exception as e:
            self.connection_status.emit(False, f"未知错误: {str(e)}")
        finally:
            if self.ser and self.ser.is_open:
                self.ser.close()
            self.running = False
    
    def start(self):
        """启动线程"""
        threading.Thread.start(self)
    
    def stop(self):
        """停止线程"""
        self.running = False
        if self.ser and self.ser.is_open:
            self.ser.close()
    
    def pause(self):
        """暂停数据接收"""
        self.paused = True
    
    def resume(self):
        """恢复数据接收"""
        self.paused = False
    
    def is_running(self):
        """检查线程是否在运行"""
        return self.running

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

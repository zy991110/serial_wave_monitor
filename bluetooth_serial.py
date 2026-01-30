import threading
import time
import serial
from PyQt5.QtCore import QObject, pyqtSignal
from config import BAUD_RATE, MAX_BUFFER_SIZE
from serial_strategy import SerialStrategy

class BluetoothSerialThread(SerialStrategy, QObject, threading.Thread):
    """蓝牙串口数据接收线程，处理HEX格式数据"""
    connection_status = pyqtSignal(bool, str)
    data_received = pyqtSignal(object)  # 使用object类型信号，可以传递任意类型数据，包括列表或元组
    
    # SDM值到pf的转换系数
    SDM2PF = 32768.0
    
    # 数据类型枚举
    DATA_TYPE_RAW = 0
    DATA_TYPE_PROCESSED = 1
    
    def __init__(self, port=None, channel_count=18):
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
        self.current_data_type = self.DATA_TYPE_RAW  # 默认显示原始数据
    
    def set_data_type(self, data_type):
        """设置要显示的数据类型"""
        if data_type in [self.DATA_TYPE_RAW, self.DATA_TYPE_PROCESSED]:
            self.current_data_type = data_type
    
    def run(self):
        """线程运行函数"""
        try:
            self.ser = serial.Serial(self.port, BAUD_RATE, timeout=1)
            self.running = True
            self.connection_status.emit(True, f"已连接到蓝牙串口：{self.port}")
            
            while self.running:
                if self.paused:
                    time.sleep(0.1)
                    continue
                    
                # 读取串口数据
                data = self.ser.read(1024)
                if data:
                    # 将新数据添加到缓冲区
                    self.buffer += data
                    # 处理缓冲区中的数据
                    self.process_buffer()
                    
        except serial.SerialException as e:
            self.connection_status.emit(False, f"蓝牙串口连接错误：{str(e)}")
        except Exception as e:
            self.connection_status.emit(False, f"蓝牙串口错误：{str(e)}")
        finally:
            if self.ser and self.ser.is_open:
                self.ser.close()
            self.running = False
            self.connection_status.emit(False, "蓝牙串口已关闭")
    
    def process_buffer(self):
        """处理缓冲区中的数据，解析完整的数据包"""
        while len(self.buffer) >= 4:  # 至少包含消息头
            # 查找消息头（0xBE 0xF1）
            start_idx = self.buffer.find(b'\xBE\xF1')
            if start_idx == -1:
                # 没有找到完整的消息头，清空缓冲区或保留最后一个字节
                self.buffer = b''
                return
            
            # 移除消息头之前的数据
            self.buffer = self.buffer[start_idx:]
            
            # 检查缓冲区长度是否足够包含整个消息头
            if len(self.buffer) < 4:
                return  # 等待更多数据
            
            # 解析消息头
            prefix = self.buffer[0]
            msg_type = self.buffer[1]
            len_low = self.buffer[2]
            len_high = self.buffer[3]
            
            # 计算payload长度（小端序）
            payload_len = (len_high << 8) | len_low
            
            # 计算完整数据包长度
            packet_len = 4 + payload_len + 1  # 消息头(4) + payload + 校验和(1)
            
            # 检查缓冲区是否包含完整数据包
            if len(self.buffer) < packet_len:
                return  # 等待更多数据
            
            # 提取完整数据包
            packet = self.buffer[:packet_len]
            
            # 移除已处理的数据包
            self.buffer = self.buffer[packet_len:]
            
            # 验证校验和
            checksum = packet[-1]
            calculated_checksum = sum(packet[:-1]) & 0xFF
            if checksum != calculated_checksum:
                continue  # 校验和错误，跳过该数据包
            
            # 解析数据包内容
            self.parse_packet(packet)
    
    def parse_packet(self, packet):
        """解析数据包内容"""
        # 跳过消息头(4字节)
        payload = packet[4:-1]  # 去掉消息头和校验和
        
        # 解析payload内容
        offset = 0
        
        # current_ticks (4字节，小端序)
        current_ticks_low = payload[offset]
        current_ticks_midlow = payload[offset+1]
        current_ticks_midhigh = payload[offset+2]
        current_ticks_high = payload[offset+3]
        current_ticks = (current_ticks_high << 24) | (current_ticks_midhigh << 16) | (current_ticks_midlow << 8) | current_ticks_low
        offset += 4
        
        # cap_ch_num (1字节)
        cap_ch_num = payload[offset]
        offset += 1
        
        # data_type (1字节)
        data_type = payload[offset]
        offset += 1
        
        # 解析通道数据
        if data_type == 0:  # 数据类型为通道数据
            # 解析cap_spp_data数组
            channel_data_list = []
            for i in range(cap_ch_num):
                if offset + 14 > len(payload):  # 每个data_t结构14字节
                    break
                    
                # ch_number (1字节)
                ch_number = payload[offset]
                offset += 1
                
                # keydown_flag (1字节)
                keydown_flag = payload[offset]
                offset += 1
                
                # sdm_raw (4字节，小端序)
                sdm_raw = int.from_bytes(payload[offset:offset+4], byteorder='little', signed=True)
                # 除以sdm2pf转换为浮点型(pf)
                sdm_raw_float = sdm_raw / self.SDM2PF
                offset += 4
                
                # sdm_processed (4字节，小端序)
                sdm_processed = int.from_bytes(payload[offset:offset+4], byteorder='little', signed=True)
                # 除以sdm2pf转换为浮点型(pf)
                sdm_processed_float = sdm_processed / self.SDM2PF
                offset += 4
                
                # dc (4字节，小端序)
                dc = int.from_bytes(payload[offset:offset+4], byteorder='little', signed=True)
                # 除以sdm2pf转换为浮点型(pf)
                dc_float = dc / self.SDM2PF
                offset += 4
                
                # 存储解析出的通道数据
                channel_data = {
                    'channel': ch_number,
                    'keydown_flag': keydown_flag,
                    'sdm_raw': sdm_raw_float,
                    'sdm_processed': sdm_processed_float,
                    'dc': dc_float
                }
                channel_data_list.append(channel_data)
            
            # 解析阈值数据（如果有）
            if offset + 2 <= len(payload):
                # 再次出现的cap_ch_num和data_type
                cap_ch_num_thresh = payload[offset]
                offset += 1
                data_type_thresh = payload[offset]
                offset += 1
                
                if data_type_thresh == 2:  # 数据类型为阈值
                    threshold_data_list = []
                    for i in range(cap_ch_num_thresh):
                        if offset + 9 > len(payload):  # 每个threshold_t结构9字节
                            break
                            
                        # ch_number (1字节)
                        ch_number = payload[offset]
                        offset += 1
                        
                        # keydown_threshold (4字节，小端序)
                        keydown_threshold = int.from_bytes(payload[offset:offset+4], byteorder='little', signed=True)
                        # 除以sdm2pf转换为浮点型(pf)
                        keydown_threshold_float = keydown_threshold / self.SDM2PF
                        offset += 4
                        
                        # keyup_threshold (4字节，小端序)
                        keyup_threshold = int.from_bytes(payload[offset:offset+4], byteorder='little', signed=True)
                        # 除以sdm2pf转换为浮点型(pf)
                        keyup_threshold_float = keyup_threshold / self.SDM2PF
                        offset += 4
                        
                        # 存储解析出的阈值数据
                        threshold_data = {
                            'channel': ch_number,
                            'keydown_threshold': keydown_threshold_float,
                            'keyup_threshold': keyup_threshold_float
                        }
                        threshold_data_list.append(threshold_data)
            
            # 构建要发送的数据结构
            message_data = {
                'current_ticks': current_ticks,
                'channel_count': cap_ch_num,
                'channel_data': channel_data_list
            }
            
            # 如果有阈值数据，也添加进去
            if 'threshold_data_list' in locals():
                message_data['threshold_data'] = threshold_data_list
            
            # 根据当前数据类型提取相应的数据
            plot_data = [0.0] * self.channel_count
            for data in channel_data_list:
                channel_idx = data['channel']
                if channel_idx >= 0 and channel_idx < self.channel_count:
                    # channel_idx已经是0-based索引
                    if self.current_data_type == self.DATA_TYPE_RAW:
                        plot_data[channel_idx] = data['sdm_raw']
                    else:  # DATA_TYPE_PROCESSED
                        plot_data[channel_idx] = data['sdm_processed']
            
            # 发送数据信号
            self.data_received.emit(plot_data)
    
    def start(self):
        """启动线程"""
        threading.Thread.start(self)
    
    def stop(self):
        """停止线程"""
        self.running = False
    
    def pause(self):
        """暂停接收数据"""
        self.paused = True
    
    def resume(self):
        """恢复接收数据"""
        self.paused = False
    
    def is_running(self):
        """检查线程是否正在运行"""
        return self.running
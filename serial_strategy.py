import threading
from PyQt5.QtCore import QObject, pyqtSignal

class SerialStrategy:
    """串口通信策略基类，定义统一接口"""
    
    def __init__(self, port, channel_count):
        self.port = port
        self.channel_count = channel_count
    
    def start(self):
        """启动线程"""
        pass
    
    def stop(self):
        """停止线程"""
        pass
    
    def pause(self):
        """暂停数据接收"""
        pass
    
    def resume(self):
        """恢复数据接收"""
        pass
    
    def is_running(self):
        """检查线程是否在运行"""
        return False
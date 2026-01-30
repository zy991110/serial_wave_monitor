import numpy as np
from config import CHANNEL_COUNT

class DataProcessor:
    """数据处理类"""
    
    def __init__(self, max_data_points, channel_count=CHANNEL_COUNT):
        self.max_data_points = max_data_points
        self.channel_count = channel_count
        
        # 初始化数据存储
        self.timestamps = []
        self.channel_data = [[] for _ in range(self.channel_count)]
        
        # 初始化统计数据
        self.mean_values = [0.0] * self.channel_count
        self.peak_values = [0.0] * self.channel_count
    
    def add_data(self, timestamp, *channel_values):
        """添加新数据点"""
        # 添加时间戳
        self.timestamps.append(timestamp)
        
        # 添加通道数据
        for i in range(self.channel_count):
            if i < len(channel_values):
                self.channel_data[i].append(channel_values[i])
            else:
                self.channel_data[i].append(0.0)  # 提供默认值
        
        # 不再限制数据点数量，保存所有数据
        
        # 更新统计数据
        self.update_statistics()
    
    def update_statistics(self):
        """更新统计数据（均值和峰值）"""
        # 只对最近的100个数据点进行统计，减少计算量
        window_size = min(100, len(self.timestamps))
        if window_size == 0:
            return
        
        for i in range(self.channel_count):
            if self.channel_data[i]:
                recent_data = self.channel_data[i][-window_size:]
                self.mean_values[i] = np.mean(recent_data)
                self.peak_values[i] = np.max(recent_data)
    
    def get_waveform_data(self):
        """获取波形数据"""
        return self.timestamps, self.channel_data
    
    def get_statistics(self):
        """获取统计数据"""
        return self.mean_values, self.peak_values
    
    def clear_data(self):
        """清除所有数据"""
        self.timestamps.clear()
        for i in range(self.channel_count):
            self.channel_data[i].clear()
        self.mean_values = [0.0] * self.channel_count
        self.peak_values = [0.0] * self.channel_count

# 配置和常量定义

# 串口配置
BAUD_RATE = 1152000  # 波特率（与原始文件保持一致）
MAX_BUFFER_SIZE = 8192  # 串口缓冲区大小（字节）

# 数据配置
MAX_DATA_POINTS = 500  # 波形显示的最大数据点
TABLE_ROWS = 100  # 表格显示的行数
UPDATE_INTERVAL = 100  # 波形更新间隔（毫秒）

# 界面配置
WINDOW_TITLE = "实时串口波形监视器"
WINDOW_GEOMETRY = (100, 100, 1200, 800)  # x, y, width, height
WINDOW_MIN_SIZE = (800, 600)  # 最小窗口尺寸

# 数据格式配置
# 注意：在代码中直接使用了硬编码的字节串，这里保留配置但实际未使用
FRAME_START = b"cap_data:"
FRAME_END = b"\r\n"
CHANNEL_COUNT = 7  # 通道数量

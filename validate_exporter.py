from data_value_common.scenarios.enterprise.tianyancha import TianyanchaBatchExporter
import tempfile, os
with tempfile.TemporaryDirectory() as td:
    exp = TianyanchaBatchExporter(os.path.join(td, 'out'), os.path.join(td, 'bak'), batch_size=2)
    files = exp.export(['测试企业A', '测试企业B', '测试企业C'], archive_old=True)
    print(f'✓ 导出器生成 {len(files)} 个文件')
    for f in files:
        print(f'  - {f}')

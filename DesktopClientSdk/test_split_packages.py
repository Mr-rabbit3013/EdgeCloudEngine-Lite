#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试拆分包方案的安装和导入
"""

import sys

def test_bee_uiautomation():
    """测试 bee_uiautomation 独立包"""
    print("=" * 60)
    print("测试 1: bee_uiautomation 独立包")
    print("=" * 60)
    
    try:
        import bee_uiautomation
        print(f"✅ bee_uiautomation 导入成功")
        print(f"   位置: {bee_uiautomation.__file__}")
        
        # 检查关键类和函数
        from bee_uiautomation import PropertyId, Control, Keys
        print(f"✅ 关键类导入成功: PropertyId, Control, Keys")
        
        return True
    except Exception as e:
        print(f"❌ bee_uiautomation 导入失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_desktop_client():
    """测试 desktop_client 主包（已加密）"""
    print("")
    print("=" * 60)
    print("测试 2: desktop_client 主包（已加密）")
    print("=" * 60)
    
    try:
        from desktop_client import CloudEngineCore
        print(f"✅ desktop_client.CloudEngineCore 导入成功（已加密）")
        
        from desktop_client.cloud_engine_config import CloudEngineConfig
        print(f"✅ desktop_client.cloud_engine_config 导入成功（已加密）")
        
        from desktop_client.models import BaseProtoModel
        print(f"✅ desktop_client.models 导入成功（已加密）")
        
        from desktop_client.communications.mqtt_comm_adapter import MqttCommunicationAdapter
        print(f"✅ desktop_client.communications 导入成功（已加密）")
        
        return True
    except Exception as e:
        print(f"❌ desktop_client 导入失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def test_automation_impl():
    """测试 automation_impl 能否正确引用外部 bee_uiautomation"""
    print("")
    print("=" * 60)
    print("测试 3: automation_impl 引用外部 uiautomation")
    print("=" * 60)
    
    try:
        # 这会触发 drivers_context_impl 导入 bee_uiautomation
        from desktop_client.drivers.automation_impl.drivers_context_impl import DriversContext
        print(f"✅ DriversContext 导入成功")
        print(f"   automation_impl（已加密）成功引用 bee_uiautomation（未加密）")
        
        return True
    except Exception as e:
        print(f"❌ automation_impl 导入失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def check_encryption():
    """检查加密状态"""
    print("")
    print("=" * 60)
    print("测试 4: 检查加密状态")
    print("=" * 60)
    
    import os
    import desktop_client
    import bee_uiautomation
    
    dc_path = os.path.dirname(desktop_client.__file__)
    uia_path = os.path.dirname(bee_uiautomation.__file__)
    
    # 检查 desktop_client 文件（应该加密）
    test_file = os.path.join(dc_path, '__init__.py')
    with open(test_file, 'r') as f:
        content = f.read(200)
    
    if 'pyarmor' in content.lower():
        print(f"✅ desktop_client/__init__.py 已加密")
    else:
        print(f"❌ desktop_client/__init__.py 未加密")
    
    # 检查 bee_uiautomation 文件（应该未加密）
    test_file2 = os.path.join(uia_path, '__init__.py')
    with open(test_file2, 'r') as f:
        content2 = f.read(200)
    
    if 'pyarmor' in content2.lower():
        print(f"❌ bee_uiautomation/__init__.py 被加密了（不应该）")
    else:
        print(f"✅ bee_uiautomation/__init__.py 未加密（正确）")
    
    # 检查运行时
    runtime_path = os.path.join(dc_path, 'pyarmor_runtime_000000')
    if os.path.exists(runtime_path):
        platforms = os.listdir(runtime_path)
        platforms = [p for p in platforms if not p.startswith('_')]
        print(f"✅ PyArmor 运行时存在")
        print(f"   支持平台: {', '.join(platforms)}")
    else:
        print(f"❌ PyArmor 运行时不存在")

def main():
    """主测试函数"""
    print("\n")
    print("🔬 开始测试拆分包方案")
    print("\n")
    
    results = []
    
    # 测试 1
    results.append(("bee_uiautomation", test_bee_uiautomation()))
    
    # 测试 2
    results.append(("desktop_client", test_desktop_client()))
    
    # 测试 3
    results.append(("automation_impl", test_automation_impl()))
    
    # 测试 4
    check_encryption()
    
    # 汇总
    print("")
    print("=" * 60)
    print("测试结果汇总")
    print("=" * 60)
    
    all_passed = True
    for name, passed in results:
        status = "✅ 通过" if passed else "❌ 失败"
        print(f"{status} - {name}")
        if not passed:
            all_passed = False
    
    print("=" * 60)
    
    if all_passed:
        print("🎉 所有测试通过！拆分包方案完美运行！")
        print("=" * 60)
        return 0
    else:
        print("❌ 部分测试失败，请检查错误信息")
        print("=" * 60)
        return 1

if __name__ == "__main__":
    sys.exit(main())


# -*- coding:utf-8 -*-
"""
跨平台打包脚本
支持在Linux和Windows上执行，对Python文件进行加密处理
使用PyArmor进行加密
"""
import os
import sys
import platform
import shutil
import subprocess
import argparse
from pathlib import Path


class PackageBuilder:
    """打包构建器"""
    
    def __init__(self):
        self.script_dir = Path(__file__).parent.absolute()
        self.output_base = self.script_dir / "output"
        self.os_name = platform.system().lower()
        
    def check_pyarmor(self):
        """检查并安装PyArmor"""
        try:
            result = subprocess.run(
                [sys.executable, "-m", "pyarmor", "--version"],
                capture_output=True,
                text=True
            )
            if result.returncode == 0:
                version = result.stdout.strip().split('\n')[0]
                print(f"✓ 已安装 PyArmor: {version}")
                return True
        except Exception:
            pass
        
        print("⚠️  未安装 PyArmor，正在安装...")
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "pyarmor"],
                check=True
            )
            print("✓ PyArmor 安装成功")
            return True
        except subprocess.CalledProcessError as e:
            print(f"❌ PyArmor 安装失败: {e}")
            return False
    
    def clean_output(self):
        """清理输出目录"""
        if self.output_base.exists():
            print(f"清理输出目录: {self.output_base}")
            shutil.rmtree(self.output_base)
        self.output_base.mkdir(parents=True, exist_ok=True)
    
    def encrypt_python_file(self, source_file, output_dir):
        """使用PyArmor加密Python文件"""
        source_path = self.script_dir / source_file
        if not source_path.exists():
            print(f"  ❌ 未找到源文件: {source_file}")
            return False
        
        print(f"  正在加密 {source_file}...")
        
        # 创建临时加密目录
        temp_dir = self.script_dir / "encrypted_temp"
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        temp_dir.mkdir(exist_ok=True)
        
        try:
            # 使用PyArmor加密
            result = subprocess.run(
                [sys.executable, "-m", "pyarmor", "gen", "--output", str(temp_dir), str(source_path)],
                capture_output=True,
                text=True
            )
            
            if result.returncode != 0:
                print(f"  ❌ 加密失败: {result.stderr}")
                return False
            
            # 复制加密后的文件
            encrypted_file = temp_dir / source_file
            if encrypted_file.exists():
                output_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(encrypted_file, output_dir / source_file)
                print(f"  ✓ 已加密并复制到 {output_dir / source_file}")
                
                # 复制PyArmor运行时
                runtime_dir = temp_dir / "pyarmor_runtime_000000"
                if runtime_dir.exists():
                    dest_runtime = output_dir / "pyarmor_runtime_000000"
                    if dest_runtime.exists():
                        shutil.rmtree(dest_runtime)
                    shutil.copytree(runtime_dir, dest_runtime)
                    print(f"  ✓ 已复制PyArmor运行时到 {dest_runtime}")
                
                return True
            else:
                print(f"  ❌ 加密失败：未找到加密后的文件")
                return False
                
        except Exception as e:
            print(f"  ❌ 加密过程出错: {e}")
            return False
        finally:
            # 清理临时目录
            if temp_dir.exists():
                shutil.rmtree(temp_dir)
    
    def copy_shell_script(self, source_file, output_dir):
        """复制Shell脚本（Linux/Mac）"""
        source_path = self.script_dir / source_file
        if source_path.exists():
            output_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, output_dir / source_file)
            # 添加执行权限（Linux/Mac）
            if self.os_name != 'windows':
                os.chmod(output_dir / source_file, 0o755)
            print(f"  ✓ 已复制 {source_file} 到 {output_dir}")
            return True
        else:
            print(f"  ⚠️  未找到 {source_file}")
            return False
    
    def copy_bat_script(self, source_file, output_dir):
        """复制批处理脚本（Windows）"""
        source_path = self.script_dir / source_file
        if source_path.exists():
            output_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, output_dir / source_file)
            print(f"  ✓ 已复制 {source_file} 到 {output_dir}")
            return True
        else:
            print(f"  ⚠️  未找到 {source_file}")
            return False
    
    def build_linux(self):
        """构建Linux平台输出"""
        print("\n" + "="*50)
        print("构建 Linux 平台输出")
        print("="*50)
        
        linux_output = self.output_base / "linux"
        linux_output.mkdir(parents=True, exist_ok=True)
        
        # 加密 start_linux.py
        if not self.encrypt_python_file("start_linux.py", linux_output):
            return False
        
        # 复制 start_linux.sh
        self.copy_shell_script("start_linux.sh", linux_output)
        
        print(f"\n✓ Linux 平台构建完成: {linux_output}")
        return True
    
    def build_windows(self):
        """构建Windows平台输出"""
        print("\n" + "="*50)
        print("构建 Windows 平台输出")
        print("="*50)
        
        windows_output = self.output_base / "windows"
        windows_output.mkdir(parents=True, exist_ok=True)
        
        # 加密 start_win.py
        if not self.encrypt_python_file("start_win.py", windows_output):
            return False
        
        # 复制 start_win.bat
        self.copy_bat_script("start_win.bat", windows_output)
        
        print(f"\n✓ Windows 平台构建完成: {windows_output}")
        return True
    
    def build_mac(self):
        """构建Mac平台输出"""
        print("\n" + "="*50)
        print("构建 Mac 平台输出")
        print("="*50)
        
        mac_output = self.output_base / "mac"
        mac_output.mkdir(parents=True, exist_ok=True)
        
        # Mac平台不需要加密，直接复制脚本
        self.copy_shell_script("start_mac.sh", mac_output)
        
        print(f"\n✓ Mac 平台构建完成: {mac_output}")
        return True
    
    def build(self, target_platform=None):
        """执行构建
        
        Args:
            target_platform: 目标平台 ('all', 'linux', 'windows', 'mac', None)
                            None表示根据当前操作系统自动选择
        """
        print("="*60)
        print("开始打包启动脚本")
        print("="*60)
        print(f"操作系统: {platform.system()} {platform.release()}")
        print(f"Python版本: {sys.version}")
        print(f"脚本目录: {self.script_dir}")
        print(f"输出目录: {self.output_base}")
        
        # 检查PyArmor
        if not self.check_pyarmor():
            print("\n❌ PyArmor 检查失败，无法继续")
            return False
        
        # 清理输出目录
        self.clean_output()
        
        # 确定要构建的平台
        if target_platform is None:
            # 根据操作系统自动选择
            if self.os_name == 'linux':
                target_platform = 'linux'
            elif self.os_name == 'windows':
                target_platform = 'windows'
            elif self.os_name == 'darwin':  # Mac
                target_platform = 'mac'
            else:
                print(f"\n⚠️  未知操作系统: {self.os_name}")
                print("将构建所有平台...")
                target_platform = 'all'
        
        # 执行构建
        success = True
        if target_platform == 'all':
            print("\n构建所有平台...")
            success = (
                self.build_linux() and
                self.build_windows() and
                self.build_mac()
            )
        elif target_platform == 'linux':
            success = self.build_linux()
        elif target_platform == 'windows':
            success = self.build_windows()
        elif target_platform == 'mac':
            success = self.build_mac()
        else:
            print(f"\n❌ 未知的目标平台: {target_platform}")
            print("支持的平台: all, linux, windows, mac")
            return False
        
        if success:
            print("\n" + "="*60)
            print("✅ 打包完成！")
            print("="*60)
            print(f"输出目录: {self.output_base}")
            print("\n输出结构:")
            for root, dirs, files in os.walk(self.output_base):
                level = root.replace(str(self.output_base), '').count(os.sep)
                indent = ' ' * 2 * level
                print(f"{indent}{os.path.basename(root)}/")
                subindent = ' ' * 2 * (level + 1)
                for file in files:
                    print(f"{subindent}{file}")
        else:
            print("\n" + "="*60)
            print("❌ 打包失败！")
            print("="*60)
        
        return success


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='跨平台打包脚本 - 对Python启动脚本进行加密处理',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 根据当前操作系统自动构建
  python build_package.py
  
  # 构建Linux平台
  python build_package.py --platform linux
  
  # 构建Windows平台
  python build_package.py --platform windows
  
  # 构建所有平台
  python build_package.py --platform all
        """
    )
    parser.add_argument(
        '--platform', '-p',
        choices=['all', 'linux', 'windows', 'mac'],
        default=None,
        help='目标平台 (默认: 根据当前操作系统自动选择)'
    )
    
    args = parser.parse_args()
    
    builder = PackageBuilder()
    success = builder.build(target_platform=args.platform)
    sys.exit(0 if success else 1)


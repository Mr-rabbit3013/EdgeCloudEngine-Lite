# -*- coding: utf-8 -*-

from typing import (
    Dict,
)

import yaml
from glom import (
    glom,
    Coalesce,
)

from peewee import *


# db_proxy = DatabaseProxy()
#
# class Performance(Model):
#     """压测使用"""
#
#     order_id = BigIntegerField(null=True, verbose_name="订单号")
#     out_trade_no = CharField(null=True, verbose_name="交易号")
#     status = IntegerField(null=True, verbose_name="状态")
#     create_time = DateTimeField(null=True, verbose_name="创建时间")
#     update_time = DateTimeField(null=True, verbose_name="修改时间")
#
#     class Meta:
#         table_name = 'performance'
#         database = db_proxy


class ConfigProxy(object):
    """配置代理类"""

    def __init__(self, config_dict: Dict):
        self._config_dict = config_dict

    def update(self, new_config_dict: Dict) -> None:
        self._config_dict = new_config_dict
        return None

    def __getitem__(self, key):
        return self._config_dict[key]

    def __contains__(self, key):
        return key in self._config_dict

    def __iter__(self):
        return iter(self._config_dict)

    def __len__(self):
        return len(self._config_dict)

    def keys(self):
        return self._config_dict.keys()

    def values(self):
        return self._config_dict.values()

    def items(self):
        return self._config_dict.items()

    def get(self, key, default=None):
        return self._config_dict.get(key, default)

    def pick(self, key_path: str, default=None):
        if default:
            value = glom(self._config_dict, Coalesce(key_path, default=default))
        else:
            value = glom(self._config_dict, key_path)

        return value


class ConfigManager(object):
    """配置管理器"""

    def __init__(self, file_path: str):
        self.file_path = file_path

        self._config_proxy = None

    # todo 动态配置更新，是否考虑并发控制的完备性??
    def reload_config(self) -> None:
        """重加载配置"""

        if self._config_proxy is None:
            _ = self.get_config()
            return None
        else:
            new_config_dict = self.load_from_all()
            self._config_proxy.update(new_config_dict)
            return None

    def get_config(self) -> ConfigProxy:
        """获取配置"""

        if self._config_proxy is None:
            config_dict = self.load_from_all()
            config_proxy = ConfigProxy(config_dict)
            self._config_proxy = config_proxy
            return config_proxy
        else:
            return self._config_proxy

    def load_from_all(self) -> Dict:
        """从所有来源加载配置dict"""

        config_dict = dict()

        db_config_dict = self.load_from_db()
        config_dict.update(db_config_dict)

        file_config_dict = self.load_from_file()
        config_dict.update(file_config_dict)

        return config_dict

    def load_from_file(self) -> Dict:
        """从文件加载配置dict"""

        with open(self.file_path, 'r', encoding='utf-8') as f:
            config_dict = yaml.safe_load(f)
            return config_dict

    def load_from_db(self) -> Dict:
        """从数据库加载配置dict"""

        # db_config = {
        #     'host': "192.168.102.131",
        #     'port': 3306,
        #     'user': 'root',
        #     'password': 'Root@123',
        #     'database': 'test3',
        # }
        # database = ReconnectMySQLDatabase(**db_config)
        # Performance._meta.database = database
        # # db_proxy.initialize(database)  # 延迟绑定
        #
        #
        # p = Performance.get(Performance.id == 1)
        #
        # # todo 后续接入数据库
        # config_dict = {
        #     'out_trade_no': p.out_trade_no,
        # }
        config_dict = dict()
        return config_dict


config_manager = ConfigManager(file_path='settings/config.yml')

# todo 想一个最终的方案，还要能兼容现阶段flask和未来的django，?????
# todo 1. 部分配置做成文件读取，直接变量获取
# todo 2. 部分配置做成数据库读取，当前暂时文件读取，通过pick动态获取
# todo 3. 有两个配置对象，一个固定的，一个动态的
config = config_manager.get_config()


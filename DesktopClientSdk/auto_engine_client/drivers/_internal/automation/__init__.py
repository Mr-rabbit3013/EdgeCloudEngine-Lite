# -*- coding:utf-8 -*-
from auto_engine_client.drivers._internal.automation.automator_client_impl import (
    EngineAutomatorClient,
    engine_automator,
    find_selector,
)
from auto_engine_client.drivers._internal.automation.drivers_context_impl import (
    UiAutoDumpService,
    automator_context_service,
)
from auto_engine_client.drivers._internal.automation.automator_ext_impl import (
    find_dict_by_key_impl,
    search_dict_by_child_has_key_impl,
)
from auto_engine_client.drivers._internal.automation.ms_app_manager import (
    get_all_installed_apps,
)
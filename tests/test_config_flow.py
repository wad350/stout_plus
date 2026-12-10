"""The setup and options forms must be renderable by the Home Assistant frontend."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.helpers.data_entry_flow import FlowManagerIndexView

from custom_components.stout_plus.config_flow import (
    StoutPlusConfigFlow,
    StoutPlusOptionsFlowHandler,
)


@pytest.mark.parametrize("options", [False, True], ids=["setup", "options"])
async def test_host_form(options):
    """Render the real host field and keep malformed input in the form."""
    if options:
        entry = SimpleNamespace(data={CONF_HOST: "boiler.example"})
        step = StoutPlusOptionsFlowHandler(entry).async_step_init
    else:
        step = StoutPlusConfigFlow().async_step_user

    view = FlowManagerIndexView(None)
    form = view._prepare_result_json(await step())
    (field,) = form["data_schema"]
    assert field["name"] == CONF_HOST
    assert field["type"] == "string"
    if options:
        assert field["default"] == "boiler.example"

    with patch("custom_components.stout_plus.config_flow.StoutPlusApi") as api:
        result = await step({CONF_HOST: "http://boiler.example/path"})
        assert result["type"] == "form"
        assert result["errors"].get(CONF_HOST)
        api.assert_not_called()

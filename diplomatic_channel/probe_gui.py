"""Native HOI4 panel composed from country-picker and API settings fragments."""
from . import probe_countries as countries
from . import probe_settings as settings

_SELECTED = countries.GUI_SELECTED.replace('position = { x = 0 y = 0 }',
    'position = { x = 64 y = 324 }', 1).replace('position = { x = 0 y = 0 }',
    'position = { x = 80 y = 172 }', 1)
_PICKER = countries.GUI_PICKER.replace('position = { x = 0 y = 0 }',
    'position = { x = 276 y = 120 }', 1).replace('width = 780 height = 290',
    'width = 760 height = 288')

GUI = r'''guiTypes = {
 __COUNTRY_ENTRIES__
 containerWindowType = {
  name = "dc_local_window"
  position = { x = 560 y = 150 }
  size = { width = 1060 height = 700 }
  moveable = yes
  clipping = yes
  background = {
   name = "dc_window_background"
   quadTextureSprite = "GFX_tiled_window_1b_border"
  }

  containerWindowType = {
   name = "dc_recipient_panel"
   position = { x = 24 y = 120 }
   size = { width = 232 height = 272 }
   background = {
    name = "dc_recipient_background"
    quadTextureSprite = "GFX_tiled_window_thin_border"
    alwaystransparent = yes
   }
  }
  containerWindowType = {
   name = "dc_conversation_panel"
   position = { x = 276 y = 120 }
   size = { width = 760 height = 288 }
   background = {
    name = "dc_conversation_background"
    quadTextureSprite = "GFX_tiled_window_thin_border"
    alwaystransparent = yes
   }
  }
  containerWindowType = {
   name = "dc_composer_panel"
   position = { x = 276 y = 424 }
   size = { width = 760 height = 116 }
   background = {
    name = "dc_composer_background"
    quadTextureSprite = "GFX_tiled_window2_1b_border"
    alwaystransparent = yes
   }
  }
  containerWindowType = {
   name = "dc_offer_panel"
   position = { x = 276 y = 556 }
   size = { width = 760 height = 120 }
   background = {
    name = "dc_offer_background"
    quadTextureSprite = "GFX_tiled_window2_1b_border"
    alwaystransparent = yes
   }
  }

  instantTextBoxType = {
   name = "dc_title"
   position = { x = 24 y = 18 }
   font = "hoi_24header"
   text = "[DC_LOCAL_TITLE]"
   maxWidth = 840 maxHeight = 34
   format = left
   fixedsize = yes
   truncate = yes
  }
  buttonType = {
   name = "dc_close"
   position = { x = 888 y = 20 }
   quadTextureSprite = "GFX_button_148x34"
   font = "hoi_18mbs"
   text = "dc_local_close"
  }
  instantTextBoxType = {
   name = "dc_status_label"
   position = { x = 24 y = 66 }
   font = "hoi_16mbs"
   text = "dc_local_status"
   maxWidth = 108 maxHeight = 24
   format = left
   fixedsize = yes
  }
  instantTextBoxType = {
   name = "dc_hint"
   position = { x = 144 y = 62 }
   font = "hoi_16mbs"
   text = "[DC_LOCAL_HINT]"
   maxWidth = 892 maxHeight = 40
   format = left
   fixedsize = yes
  }

  instantTextBoxType = {
   name = "dc_recipient_label"
   position = { x = 40 y = 132 }
   font = "hoi_18mbs"
   text = "dc_local_recipient"
   maxWidth = 200 maxHeight = 24
   format = left
   fixedsize = yes
  }
  __COUNTRY_SELECTED__

  __SETTINGS__

  instantTextBoxType = {
   name = "dc_conversation_label"
   position = { x = 292 y = 132 }
   font = "hoi_18mbs"
   text = "dc_local_conversation"
   maxWidth = 728 maxHeight = 24
   format = left
   fixedsize = yes
  }
  instantTextBoxType = {
   name = "dc_reply"
   position = { x = 292 y = 168 }
   font = "hoi_18mbs"
   text = "[DC_LOCAL_REPLY]"
   maxWidth = 728 maxHeight = 216
   format = left
   fixedsize = yes
  }

  instantTextBoxType = {
   name = "dc_message_label"
   position = { x = 292 y = 436 }
   font = "hoi_18mbs"
   text = "dc_local_message"
   maxWidth = 728 maxHeight = 24
   format = left
   fixedsize = yes
  }
  containerWindowType = {
   name = "dc_input_frame"
   position = { x = 292 y = 468 }
   size = { width = 568 height = 44 }
   background = {
    name = "dc_input_field_background"
    spriteType = "console_background"
    alwaystransparent = yes
   }
  }
  editBoxType = {
   name = "dc_local_input"
   position = { x = 292 y = 468 }
   size = { x = 568 y = 44 }
   font = "hoi_18mbs"
   borderSize = { x = 8 y = 8 }
   text = ""
   instantTextBoxType = yes
   cursor = { x = 0 y = 0 }
  }
  buttonType = {
   name = "dc_send"
   position = { x = 872 y = 474 }
   quadTextureSprite = "GFX_button_148x34"
   font = "hoi_18mbs"
   text = "dc_local_send"
  }

  instantTextBoxType = {
   name = "dc_offer_label"
   position = { x = 292 y = 568 }
   font = "hoi_18mbs"
   text = "dc_local_offer"
   maxWidth = 728 maxHeight = 24
   format = left
   fixedsize = yes
  }
  instantTextBoxType = {
   name = "dc_offer_details"
   position = { x = 292 y = 602 }
   font = "hoi_16mbs"
   text = "[DC_LOCAL_OFFER]"
   pdx_tooltip = "dc_local_offer_details"
   maxWidth = 548 maxHeight = 56
   format = left
   fixedsize = yes
  }
  buttonType = {
   name = "dc_confirm"
   position = { x = 872 y = 618 }
   quadTextureSprite = "GFX_button_148x34"
   font = "hoi_18mbs"
   text = "dc_local_confirm"
  }
 }
 __COUNTRY_PICKER__
 __SETTINGS_WINDOW__
}
'''.replace('__COUNTRY_ENTRIES__', countries.GUI_ENTRIES).replace(
    '__COUNTRY_SELECTED__', _SELECTED).replace('__COUNTRY_PICKER__', _PICKER).replace(
    '__SETTINGS__', settings.MAIN_GUI).replace('__SETTINGS_WINDOW__', settings.GUI)
